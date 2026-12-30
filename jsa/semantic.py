# Porównuje znaczenie zdań pracy i zdań źródeł, także między polskim a angielskim. Wskazuje zdania bliskie źródłu, akapity, które idą za źródłem zdanie po zdaniu, oraz miejsce w źródle, które najlepiej pasuje do każdego odsyłacza. Nie ocenia, czy zapożyczenie jest dozwolone, i nie wysyła tekstu poza komputer.

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from jsa import progress

MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "minilm-multilingual"
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"
CLOSE = 0.8
MIN_WORDS = 8
# Ciąg to co najmniej trzy pary zdań w tej samej kolejności co w źródle. Para w ciągu może być dużo mniej podobna niż pojedyncze zdanie, bo o ciągu decyduje kolejność i przewaga nad tłem.
RUN_LENGTH = 3
RUN_CLOSE = 0.55
RUN_MARGIN = 0.11
# Zdania o układzie tekstu, na przykład „Rozdział 2 opisuje” i „Section 3 describes”, brzmią podobnie w każdej pracy, więc nie są zapożyczeniem.
OUTLINE = re.compile(r"\b(?:pod)?rozdzia[łl]\w*|\bdalszej części pracy\b|\b(?:sections?|sec\.|chapters?)\s+(?:\d|[ivx]+\b)|\b(?:remainder|rest) of (?:this|the) (?:paper|article|work|thesis)|\b(?:paper|article|thesis) is (?:organi[sz]ed|structured)", re.I)


# Match to zdanie bliskie źródłu. Support to zdanie z odsyłaczem i najbliższe mu miejsce w cytowanym pliku.
@dataclass
class Match:
    score: float
    sentence: int
    source: str
    source_text: str
    source_page: int


@dataclass
class Support(Match):
    label: str


# Run to ciąg zdań pracy, które odpowiadają kolejnym zdaniom jednego źródła.
@dataclass
class Run:
    margin: float
    sentences: list
    source: str
    source_text: str
    source_page: int


class Encoder:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokenizer.enable_truncation(128)
        self.session = onnxruntime.InferenceSession(MODEL_DIR / "model_quantized.onnx", providers=["CPUExecutionProvider"])

    # Liczy każde zdanie osobno. Model zaokrągla liczby do ośmiu bitów i dobiera zakres do całej paczki, więc w paczce to samo zdanie dostałoby inny wektor po każdej zmianie w innym miejscu pracy.
    def encode(self, texts):
        vectors = np.zeros((len(texts), 384), dtype=np.float32)
        for index, text in enumerate(texts):
            ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
            hidden = self.session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)})[0][0]
            pooled = hidden.mean(axis=0)
            vectors[index] = pooled / np.linalg.norm(pooled)
        return vectors

    # Wektory źródeł zostają w cache, dlatego kolejne sprawdzenie pracy liczy tylko nowe pliki. Końcówka nazwy oddziela je od wektorów ze starszej wersji, które powstały w paczkach.
    def encode_source(self, texts):
        CACHE_DIR.mkdir(exist_ok=True)
        target = CACHE_DIR / (hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest() + "_1.npy")
        if not target.exists():
            np.save(target, self.encode(texts))
        return np.load(target)


def length(sentence):
    return len(sentence.text.split())


# Wskazuje zdania, które warto porównać ze źródłem: dość długie i inne niż opis układu tekstu.
def is_content(sentence):
    return length(sentence) >= MIN_WORDS and not OUTLINE.search(sentence.text)


# Odrzuca zdania ze wzorami, bo model uznaje je za podobne do każdego innego wzoru.
def is_plain(sentence):
    return sum(map(len, re.findall(r"[^\W\d_]{3,}", sentence.text))) >= 0.8 * len(re.sub(r"\s", "", sentence.text))


# Szuka ciągów par, w których kolejne zdania pracy odpowiadają kolejnym zdaniom źródła. W pracy wolno pominąć jedno zdanie, a w źródle dwa. Od podobieństwa pary odejmuje tło, czyli średnią z 10 najlepszych dopasowań obu zdań, bo zdania na ten sam temat są do siebie zbliżone w każdej pracy. Zwraca pary: margines i lista miejsc w tabeli.
def find_runs(scores):
    background = np.sort(scores, axis=1)[:, -10:].mean(axis=1)[:, None] + np.sort(scores, axis=0)[-10:].mean(axis=0)[None, :]
    margins = scores - background / 2
    best = {}
    for row, column in np.argwhere(scores >= RUN_CLOSE).tolist():
        earlier = [(row - up, column - left) for up in (1, 2) for left in (1, 2, 3) if (row - up, column - left) in best]
        previous = max(earlier, key=lambda place: best[place][:2], default=None)
        count, total = best[previous][:2] if previous else (0, 0.0)
        best[row, column] = (count + 1, total + float(scores[row, column]), previous)
    runs, used = [], set()
    for end in sorted(best, key=lambda place: best[place][:2], reverse=True):
        if best[end][0] < RUN_LENGTH:
            break
        places, place = [], end
        while place:
            places.insert(0, place)
            place = best[place][2]
        if used.isdisjoint(row for row, _ in places):
            used.update(row for row, _ in places)
            margin = float(np.mean([margins[place] for place in places]))
            if margin >= RUN_MARGIN:
                runs.append((margin, places))
    return runs


# Zostawia po jednym ciągu na miejsce w pracy: ten z największym marginesem. Pomija ciąg, którego większość jest już na liście fraz.
def best_runs(runs, copied):
    kept = []
    for run in sorted(runs, key=lambda item: -item.margin):
        numbers = set(run.sentences)
        if len(numbers & copied) <= len(numbers) / 2 and not any(numbers & set(other.sentences) for other in kept):
            kept.append(run)
    return sorted(kept, key=lambda run: run.sentences)


# Zwraca zdania pracy podobne do źródeł, najbliższe miejsca dla odsyłaczy i ciągi zdań ułożone jak w źródle. Na liście zdań pomija te z copied, bo są już na liście fraz, oraz pary, w których jedno zdanie jest ponad dwa razy dłuższe. Słownik cited podaje dla numeru zdania cytowane pliki i ich oznaczenia.
def compare(thesis, sources, copied, cited):
    sentences = thesis.sentences
    chosen = [number for number, sentence in enumerate(sentences) if length(sentence) >= MIN_WORDS or number in cited]
    if not chosen or not sources:
        return [], [], []
    progress.bar("Porównanie ze źródłami", 0, 1, "zdania pracy")
    encoder = Encoder()
    vectors = encoder.encode([sentences[number].text for number in chosen])
    lengths = np.array([length(sentences[number]) for number in chosen])
    comparable = np.array([is_content(sentences[number]) and number not in copied for number in chosen])
    plain = np.array([row for row, number in enumerate(chosen) if is_content(sentences[number]) and is_plain(sentences[number])], dtype=int)
    best, origin, supports, runs = np.full(len(chosen), -1.0), [None] * len(chosen), [], []
    for source in progress.track(sources, "Porównanie ze źródłami"):
        candidates = [sentence for sentence in source.sentences if is_content(sentence)]
        if not candidates:
            continue
        scores = vectors @ encoder.encode_source([sentence.text for sentence in candidates]).T
        for row, number in enumerate(chosen):
            if source.name in cited.get(number, {}):
                column = int(scores[row].argmax())
                supports.append(Support(float(scores[row, column]), number, source.name, candidates[column].text, candidates[column].page, cited[number][source.name]))
        columns = np.array([column for column, sentence in enumerate(candidates) if is_plain(sentence)], dtype=int)
        if len(plain) and len(columns):
            for margin, places in find_runs(scores[np.ix_(plain, columns)]):
                found = [candidates[columns[column]] for _, column in places]
                runs.append(Run(margin, [chosen[plain[row]] for row, _ in places], source.name, " ".join(sentence.text for sentence in found), found[0].page))
        ratio = lengths[:, None] / np.array([length(sentence) for sentence in candidates])[None, :]
        scores[(ratio < 0.5) | (ratio > 2) | ~comparable[:, None]] = -1
        for row, column in enumerate(scores.argmax(axis=1)):
            if scores[row, column] > best[row]:
                best[row], origin[row] = scores[row, column], (source.name, candidates[column])
    matches = [Match(float(best[row]), number, origin[row][0], origin[row][1].text, origin[row][1].page) for row, number in enumerate(chosen) if best[row] >= CLOSE]
    return sorted(matches, key=lambda match: -match.score), sorted(supports, key=lambda support: support.score), best_runs(runs, copied)
