# Szuka w pracy fraz, które są też w źródłach, i liczy PRP dla fraz od 5, 10, 20 i 40 słów, tak jak raport JSA. Porównuje formy podstawowe słów i pomija ich kolejność w oknie 5 słów, więc widzi odmianę i przestawiony szyk. Nie widzi synonimów ani tłumaczeń, bo tym zajmuje się semantic.py.

import re
from dataclasses import dataclass, field
from functools import lru_cache

from simplemma import lemmatize

WINDOW = 5
PHRASE_LENGTHS = (5, 10, 20, 40)
MAX_GAP = 6
MAX_SHIFT = 12
MIN_REPEAT = 12
FUNCTION_WORDS = set("a aby albo ale ani bo by być co czy dla do gdy go i ich ile im inny iż ja jak jako jej jeśli jest już każdy kiedy kto który lub ma mieć mieć między może można móc na nad nie niż no o od on ona one oni oraz pod po ponieważ przed przez przy są się tak także tam ten to tu ty tylko u w we więc wszystko z za ze zostać że the of and to in is that for with are this we on by an a from which be as it or at was were can not has have".split())
# Odsyłacz w nawiasie kwadratowym albo nazwisko i rok w nawiasie okrągłym. Służy pracom, w których program nie znalazł bibliografii.
CITATION = re.compile(r"\[\s*\d+[^\]]{0,40}\]|\((?:[^()]{2,80},\s*)?(?:19|20)\d\d[a-z]?(?:,[^()]{0,30})?\)")


# Słowo pracy albo źródła: forma podstawowa i miejsce w tekście zdania.
@dataclass
class Word:
    lemma: str
    sentence: int
    start: int
    end: int


@dataclass
class Passage:
    source: str
    page: int
    positions: set
    first: int = 0
    last: int = 0
    thesis_text: str = ""
    source_text: str = ""
    thesis_page: int = 0
    quoted: bool = False
    also_in: list = field(default_factory=list)

    @property
    def length(self):
        return len(self.positions)


@lru_cache(maxsize=None)
def lemma(word):
    return lemmatize(word, lang=("pl", "en"))


def words_of(sentences):
    return [Word(lemma(match.group().lower()), number, match.start(), match.end()) for number, sentence in enumerate(sentences) for match in re.finditer(r"[^\W_]+", sentence.text)]


# Klucz okna to posortowane formy podstawowe. Okno z samych słów funkcyjnych nie dostaje klucza, bo pasuje do każdego tekstu.
def window_keys(words):
    for start in range(len(words) - WINDOW + 1):
        lemmas = [word.lemma for word in words[start:start + WINDOW]]
        if sum(item not in FUNCTION_WORDS and len(item) > 2 for item in lemmas) >= 2:
            yield start, tuple(sorted(lemmas))


# Łączy sąsiednie okna z jednego źródła w dłuższe frazy.
def chain(matches):
    chains = []
    for thesis_start, source_start in sorted(matches):
        for item in reversed(chains[-40:]):
            if thesis_start - item["thesis"] <= MAX_GAP and abs(source_start - item["source"]) <= MAX_SHIFT:
                break
        else:
            item = {"positions": set(), "found": []}
            chains.append(item)
        item["thesis"], item["source"] = thesis_start, source_start
        item["positions"].update(range(thesis_start, thesis_start + WINDOW))
        item["found"].append(source_start)
    return chains


def text_between(sentences, words, first, last):
    start, end = words[first], words[last]
    if start.sentence == end.sentence:
        return sentences[start.sentence].text[start.start:end.end]
    middle = [sentence.text for sentence in sentences[start.sentence + 1:end.sentence]]
    return " ".join([sentences[start.sentence].text[start.start:], *middle, sentences[end.sentence].text[:end.end]])


def has_citation(sentences, first, last):
    return any(sentence.note or CITATION.search(sentence.text) for sentence in sentences[max(0, first - 1):last + 2])


# Sprawdza, czy fraza stoi w cudzysłowie: przed nią jest otwarcie bez zamknięcia, a po niej zamknięcie.
def is_quoted(sentences, words, first, last):
    start, end = words[first], words[last]
    before = " ".join(sentence.text for sentence in sentences[max(0, start.sentence - 3):start.sentence]) + " " + sentences[start.sentence].text[:start.start]
    after = sentences[end.sentence].text[end.end:] + " " + " ".join(sentence.text for sentence in sentences[end.sentence + 1:end.sentence + 4])
    opened = max(before.rfind(mark) for mark in "„«“")
    closed = max(before.rfind(mark) for mark in "”»")
    if opened > closed and re.search("[”“»]", after):
        return True
    return before.count('"') % 2 == 1 and '"' in after


def index_windows(words):
    places = {}
    for start, key in window_keys(words):
        places.setdefault(key, []).append(start)
    return places


def find_passages(thesis, sources):
    sentences = thesis.sentences
    words = words_of(sentences)
    wanted = index_windows(words)
    passages = []
    for source in sources:
        source_words = words_of(source.sentences)
        matches = [(place, start) for start, key in window_keys(source_words) for place in wanted.get(key, ())]
        for item in chain(matches):
            first, last = min(item["positions"]), max(item["positions"])
            source_first, source_last = min(item["found"]), max(item["found"]) + WINDOW - 1
            passages.append(Passage(
                source=source.name, page=source.sentences[source_words[source_first].sentence].page, positions=item["positions"],
                first=words[first].sentence, last=words[last].sentence, thesis_page=sentences[words[first].sentence].page,
                thesis_text=text_between(sentences, words, first, last), source_text=text_between(source.sentences, source_words, source_first, source_last),
                quoted=is_quoted(sentences, words, first, last)))
    return words, passages


# Szuka fraz od 12 słów, które praca powtarza sama po sobie. Zwraca pary: strona i tekst pierwszego miejsca oraz strona drugiego.
def find_repeats(thesis, words):
    sentences = thesis.sentences
    matches = [(first, second) for starts in index_windows(words).values() if 2 <= len(starts) <= 4 for index, first in enumerate(starts) for second in starts[index + 1:] if second - first >= MIN_REPEAT]
    repeats = []
    for item in chain(matches):
        first, last, second = min(item["positions"]), max(item["positions"]), min(item["found"])
        if len(item["positions"]) >= MIN_REPEAT:
            repeats.append((sentences[words[first].sentence].page, sentences[words[second].sentence].page, text_between(sentences, words, first, last)))
    return repeats


def prp(words, passages):
    result = {}
    for length in PHRASE_LENGTHS:
        covered = set().union(*(passage.positions for passage in passages if passage.length >= length)) if passages else set()
        result[length] = {"percent": 100 * len(covered) / max(1, len(words)), "count": sum(passage.length >= length for passage in passages)}
    return result


# Zostawia po jednej frazie na miejsce w pracy. Pozostałe źródła tej samej frazy trafiają na listę also_in.
def merge_sources(passages):
    kept = []
    for passage in sorted(passages, key=lambda item: -item.length):
        for other in kept:
            if len(passage.positions & other.positions) >= passage.length / 2:
                if passage.source != other.source and passage.source not in other.also_in:
                    other.also_in.append(passage.source)
                break
        else:
            kept.append(passage)
    return kept
