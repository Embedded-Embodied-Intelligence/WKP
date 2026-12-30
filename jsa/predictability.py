# Ocenia, jak bardzo polski fragment przypomina tekst z AI. Łączy cztery wskaźniki: Fast-DetectGPT, rytm zdań, dobór słów i różnorodność słownictwa, a perplexity liczy osobno, bo tej miary używa JSA. Każdy wynik to miejsce fragmentu wśród prac napisanych przed ChatGPT. Wynik nie ustala autora i nie wskazuje pojedynczych zdań, bo w teście takie wskazania były prawie losowe.

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import torch
from tokenizers import Tokenizer
from transformers import GPT2LMHeadModel
from transformers.utils import logging

from jsa import progress
from jsa.model import END_OF_TEXT, MODEL_DIR
from jsa.similarity import FUNCTION_WORDS, lemma

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "cache" / "language_model.json"
BASELINE = json.loads((HERE / "baseline.json").read_text(encoding="utf-8"))
WORDING = json.loads((HERE / "wording.json").read_text(encoding="utf-8"))
MIN_CHARS = 700
MIN_SENTENCES = 4
DIVERSITY_WORDS = 80
MAX_TOKENS = 1023
BATCH = 4
LIMIT = 95
# Próg rygorystyczny. Łapie też większość akapitów, które AI tylko przepisała, ale razem z nimi co piąty fragment człowieka.
STRICT_LIMIT = 80
# Różnorodność słownictwa ma połowę wagi, bo rośnie też u ludzi, którzy starannie piszą.
WEIGHTS = {"discrepancy": 1, "rhythm": 1, "wording": 1, "diversity": 0.5}
AI_IS_LOW = {"perplexity", "rhythm"}


# Miejsce (rank) to procent fragmentów z prac ludzi, które mniej przypominają tekst z AI. Fragment ze wspólnym miejscem od 95 dostaje oznaczenie.
@dataclass
class Score:
    perplexity: float
    discrepancy: float
    rhythm: float | None
    wording: float
    diversity: float | None
    ranks: dict = field(default_factory=dict)
    rank: float = 0
    lengths: list = field(default_factory=list)
    words: list = field(default_factory=list)

    @property
    def flagged(self):
        return self.rank >= LIMIT

    @property
    def suspected(self):
        return self.rank >= STRICT_LIMIT

    @property
    def low_perplexity(self):
        return self.ranks["perplexity"] >= LIMIT


# Zwraca odchylenie standardowe długości zdań podzielone przez średnią. Mała wartość oznacza zdania o prawie równej długości.
def rhythm(lengths):
    if len(lengths) < MIN_SENTENCES:
        return None
    mean = sum(lengths) / len(lengths)
    return math.sqrt(sum((length - mean) ** 2 for length in lengths) / len(lengths)) / mean


# Liczy wynik klasyfikatora słów i par słów oraz podaje słowa, które najmocniej go podniosły. Klasyfikator powstał na 22 tysiącach polskich tekstów ze zbioru ŚMIGIEL i zna tylko słowa, które występują też w pracach dyplomowych.
def wording(text):
    words = re.findall(r"\b\w\w+\b", text.lower())
    counts = Counter(words + [f"{first} {second}" for first, second in zip(words, words[1:])])
    parts, squares = {}, 0.0
    for term, count in counts.items():
        if term in WORDING["terms"]:
            idf, weight = WORDING["terms"][term]
            value = (1 + math.log(count)) * idf
            parts[term] = value * weight
            squares += value * value
    raised = sorted((term for term, value in parts.items() if value > 0), key=lambda term: -parts[term])
    return WORDING["bias"] + (sum(parts.values()) / math.sqrt(squares) if squares else 0.0), raised[:6]


# Podaje udział różnych słów wśród pierwszych 80 słów znaczących. Praca techniczna powtarza swoje terminy, a nowe modele częściej szukają synonimów.
def diversity(text):
    lemmas = [item for item in (lemma(word) for word in re.findall(r"[^\W\d_]+", text.lower())) if item not in FUNCTION_WORDS and len(item) > 2][:DIVERSITY_WORDS]
    return len(set(lemmas)) / len(lemmas) if len(lemmas) >= DIVERSITY_WORDS / 2 else None


# Odczytuje z tabeli, jaki procent fragmentów z prac ludzi ma mniejszą wartość.
def percentile(name, value):
    points, table = BASELINE["percentiles"], BASELINE["tables"][name]
    if value <= table[0]:
        return points[0]
    for left, right, low, high in zip(table, table[1:], points, points[1:]):
        if value <= right:
            return low + (high - low) * (value - left) / (right - left) if right > left else high
    return points[-1]


# Łączy miejsca czterech wskaźników w jedno. Brakujący wskaźnik nie zmienia wyniku w żadną stronę.
def combine(ranks):
    total = sum(weight * (math.log(1 - ranks[name] / 100) if ranks.get(name) is not None else -1) for name, weight in WEIGHTS.items())
    return -total


def measure(fragment, perplexity, discrepancy):
    lengths = [len(re.findall(r"\w+", sentence.text)) for sentence in fragment.sentences]
    value, words = wording(fragment.text)
    return Score(perplexity, discrepancy, rhythm(lengths), value, diversity(fragment.text), lengths=lengths, words=words)


def rate(score):
    for name in ("perplexity", *WEIGHTS):
        value = getattr(score, name)
        if value is not None:
            place = percentile(name, value)
            score.ranks[name] = 100 - place if name in AI_IS_LOW else place
    score.rank = percentile("combined", combine(score.ranks))
    return score


class LanguageModel:
    def __init__(self, dtype=torch.float32):
        logging.disable_progress_bar()
        self.model = GPT2LMHeadModel.from_pretrained(MODEL_DIR, dtype=dtype).eval()
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))

    # Zwraca dla każdego tekstu perplexity i rozbieżność. Perplexity to średnie zaskoczenie modelu. Rozbieżność odejmuje od niego zaskoczenie, którego model sam się spodziewał, więc trudny temat nie zmienia wyniku.
    @torch.inference_mode()
    def score(self, texts):
        rows = [[END_OF_TEXT] + self.tokenizer.encode(text).ids[:MAX_TOKENS] for text in texts]
        width = max(map(len, rows))
        ids = torch.tensor([row + [END_OF_TEXT] * (width - len(row)) for row in rows])
        mask = torch.tensor([[1] * len(row) + [0] * (width - len(row)) for row in rows])
        logits = self.model(ids, attention_mask=mask).logits
        results = []
        for index, row in enumerate(rows):
            table = logits[index, :len(row) - 1].float().log_softmax(dim=-1)
            probability = table.exp()
            chosen = table.gather(1, ids[index, 1:len(row), None])[:, 0]
            expected = (probability * table).sum(dim=-1)
            variance = (probability * table ** 2).sum(dim=-1) - expected ** 2
            results.append([math.exp(-chosen.mean()), float((chosen - expected).sum() / variance.sum().sqrt())])
        return results


def key_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Wybiera polskie fragmenty tekstu głównego, które są dość długie do oceny.
def scorable(document):
    return [fragment for fragment in document.fragments if fragment.language == "pl" and not fragment.small and len(fragment.text) >= MIN_CHARS]


# Zwraca słownik: numer fragmentu i jego wynik. Wyniki modelu zapisuje w cache, więc niezmieniony fragment liczy tylko raz. Pasek postępu dostaje nazwę stage.
def score_document(document, stage):
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    fragments = scorable(document)
    missing = sorted((fragment for fragment in fragments if key_of(fragment.text) not in cache), key=lambda fragment: len(fragment.text))
    if missing:
        progress.bar(stage, 0, 1, "wczytywanie modelu")
        model = LanguageModel()
        for start in progress.track(range(0, len(missing), BATCH), stage):
            batch = missing[start:start + BATCH]
            for fragment, values in zip(batch, model.score([fragment.text for fragment in batch])):
                cache[key_of(fragment.text)] = values
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return {fragment.number: rate(measure(fragment, *cache[key_of(fragment.text)])) for fragment in fragments}


def share_flagged(scores):
    return sum(score.flagged for score in scores.values()) / max(1, len(scores))


def share_suspected(scores):
    return sum(score.suspected for score in scores.values()) / max(1, len(scores))


def share_low_perplexity(scores):
    return sum(score.low_perplexity for score in scores.values()) / max(1, len(scores))


# Podaje przedział ufności 95% dla udziału, metodą Wilsona. Mało fragmentów daje szeroki przedział.
def share_interval(share, total):
    if not total:
        return 0.0, 1.0
    z = 1.96
    center = (share + z * z / (2 * total)) / (1 + z * z / total)
    margin = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, center - margin), min(1.0, center + margin)
