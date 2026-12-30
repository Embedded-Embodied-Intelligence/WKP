# Sprawdza pisownię polskich słów i podpowiada poprawną formę. Używa słownika sjp.pl z LibreOffice i jego reguł odmiany. Nie zna fachowych terminów, dlatego słowo spoza słownika to jeszcze nie błąd.

import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path

from simplemma import is_known

DICTIONARY = Path(__file__).resolve().parent / "pl_PL.zip"
LETTERS = "aąbcćdeęfghijklłmnńoóprsśtuwyzźż"
MARKS = {"a": "ą", "c": "ć", "e": "ę", "l": "ł", "n": "ń", "o": "ó", "s": "ś", "z": "żź", "ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n", "ó": "o", "ś": "s", "ż": "zź", "ź": "zż"}

SHORT = 5
# Wielka litera w środku słowa, na przykład „formId”, oznacza nazwę z kodu. Dwa słowa od wielkiej litery na początku zdania to zwykle imię i nazwisko.
CODE_NAME = re.compile(r"[a-ząćęłńóśźż][A-ZĄĆĘŁŃÓŚŹŻ]")
SURNAME = re.compile(r"\s+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]")
CONFUSED = [("u", "ó"), ("ó", "u"), ("rz", "ż"), ("ż", "rz"), ("ch", "h"), ("h", "ch")]


@dataclass
class Typo:
    word: str
    suggestion: str
    pages: list


# Wczytuje słowa z ich znacznikami oraz reguły odmiany, pogrupowane według końcówki.
@lru_cache(maxsize=1)
def load_dictionary():
    with zipfile.ZipFile(DICTIONARY) as archive:
        words = archive.read("pl_PL.dic").decode("iso-8859-2").splitlines()[1:]
        rules = archive.read("pl_PL.aff").decode("iso-8859-2").splitlines()
    stems = {}
    for line in words:
        word, _, flags = line.partition("/")
        stems[word] = stems.get(word, "") + flags
    suffixes, prefixes = {}, {}
    for line in rules:
        parts = line.split()
        if len(parts) == 5 and parts[0] in ("SFX", "PFX"):
            kind, flag, strip, added, condition = parts
            strip, added = strip.replace("0", ""), added.split("/")[0].replace("0", "")
            if kind == "SFX":
                suffixes.setdefault(added, []).append((flag, strip, re.compile(condition + "$")))
            else:
                prefixes.setdefault(added, []).append(flag)
    return stems, suffixes, prefixes


# Zwraca częste polskie słowa z ich miejscem na liście. Lista powstała z tekstów zbioru ŚMIGIEL i 21 prac.
@lru_cache(maxsize=1)
def load_common():
    with zipfile.ZipFile(DICTIONARY) as archive:
        return {word: place for place, word in enumerate(archive.read("common.txt").decode("utf-8").splitlines())}


# Sprawdza, czy słowo jest w słowniku albo powstaje z niego przez dodanie końcówki. Wymagany znacznik needed oznacza, że słowo stoi po przedrostku „nie”.
def has_form(word, needed=""):
    stems, suffixes, _ = load_dictionary()
    if word in stems and needed in stems[word]:
        return True
    for size in range(min(len(word), 12) + 1):
        ending = word[len(word) - size:]
        for flag, strip, condition in suffixes.get(ending, ()):
            stem = word[:len(word) - size] + strip
            flags = stems.get(stem, "")
            if flag in flags and needed in flags and condition.search(stem):
                return True
    return False


@lru_cache(maxsize=None)
def is_polish(word):
    if has_form(word) or has_form(word.capitalize()) or word.upper() in load_dictionary()[0]:
        return True
    return any(word.startswith(prefix) and has_form(word[len(prefix):], flag) for prefix, flags in load_dictionary()[2].items() for flag in flags)


# Podpowiada poprawną formę. Najpierw próbuje błędów typowych dla polskiego: braku ogonka oraz pomylonych „ó” i „u”, „rz” i „ż”, „ch” i „h”. Potem szuka jednego błędu w pisaniu. Podpowiedź musi być częstym słowem albo słowem z pracy, bo inaczej termin „sigmoidalna” dostałby podpowiedź „pigmoidalna”. Rzadkie słowo przyjmuje tylko przy błędzie typowym, a na końcu szuka w pracy słowa bardzo podobnego. Pomija słowa z literami spoza polskiego alfabetu, a przy krótkich słowach szuka tylko błędów typowych i zamienionych liter, bo reszta to zwykle nazwy z kodu.
def suggest(word, counts, vocabulary):
    if set(word) - set(LETTERS):
        return ""
    common = load_common()
    splits = [(word[:index], word[index:]) for index in range(len(word) + 1)]
    typical = [left + other + right[1:] for left, right in splits if right for other in MARKS.get(right[0], "")]
    typical += [left + new + right[len(old):] for left, right in splits for old, new in CONFUSED if right.startswith(old)]
    attempts = (
        typical,
        [left + right[1] + right[0] + right[2:] for left, right in splits if len(right) > 1],
        [left + letter + right for left, right in splits for letter in LETTERS],
        [left + right[1:] for left, right in splits if right],
        [left + letter + right[1:] for left, right in splits if right for letter in LETTERS],
    )
    for attempt in attempts if len(word) > SHORT else attempts[:2]:
        known = [other for other in dict.fromkeys(attempt) if other != word and (other in common or (counts[other] and is_polish(other)))]
        if known:
            return min(known, key=lambda other: (-counts[other], common.get(other, len(common))))
    rare = next((other for other in typical if other != word and is_polish(other)), "")
    return rare or (get_close_matches(word, vocabulary, 1, 0.88) or [""])[0] if len(word) >= 7 else rare


# Zwraca możliwe literówki oraz słowa spoza słownika z liczbą użyć. Literówka to słowo z podpowiedzią, które jest rzadkie albo rzadsze od podpowiedzi. Słowo pisane tylko wielką literą może być nazwą, więc jego podpowiedź musi stać w pracy.
def check_spelling(document):
    counts, pages, lowercase, names = Counter(), {}, set(), set()
    for fragment in document.fragments:
        if fragment.language != "pl":
            continue
        for sentence in fragment.sentences:
            for match in re.finditer(r"(?<![\w/@.\\-])[^\W\d_]{4,}(?![\w/@\\]|[.–-]\w)", sentence.text):
                word = match.group().lower()
                counts[word] += 1
                pages.setdefault(word, []).append(sentence.page)
                if CODE_NAME.search(match.group()):
                    names.add(word)
                elif match.group().islower() or (match.start() == 0 and match.group()[1:].islower() and not SURNAME.match(sentence.text, match.end())):
                    lowercase.add(word)
    unknown = [word for word in counts if not is_polish(word) and not is_known(word, lang="en")]
    vocabulary = [word for word, count in counts.items() if count >= 2 and len(word) >= 7 and is_polish(word)]
    typos = []
    for word in unknown:
        suggestion = suggest(word, counts, vocabulary)
        rare = counts[word] <= 2 or counts[suggestion] > counts[word]
        if suggestion and rare and word not in names and (word in lowercase or counts[suggestion]):
            typos.append(Typo(word, suggestion, sorted(set(pages[word]))))
    found = {typo.word for typo in typos}
    return sorted(typos, key=lambda typo: typo.pages), [(word, counts[word]) for word in sorted(unknown, key=lambda item: -counts[item]) if word not in found]
