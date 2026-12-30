# Szuka w pracy miejsc do poprawy przed oddaniem: pustych odsyłaczy, notatek roboczych, powtórzonych słów, rysunków bez odwołania albo źródła i sierotek. Nie ocenia stylu ani treści i nie poprawia pliku.

import re
from dataclasses import dataclass

from jsa.layout import CAPTION, SENTENCE_END

# Każdy wzorzec szuka śladu po niedokończonej pracy: w LaTeXu, w Wordzie albo w notatkach autora.
UNFINISHED = [
    ("Odsyłacz bez celu", re.compile(r"\[\s*\?+\s*\]|(?<!\?)\?\?(?!\?)|Błąd! Nie (?:można odnaleźć|zdefiniowano)[^.]{0,40}|Error! (?:Reference|Bookmark)[^.]{0,40}")),
    ("Notatka robocza", re.compile(r"\b(?:TODO|FIXME|TBD|XXX+)\b|lorem ipsum|\bdo uzupełnienia\b|\buzupełnić\b(?=\s*[!\])])|\[(?:cytat|źródło|przypis|uzupełnić|sprawdzić)[^\]]{0,30}\]", re.I)),
]
WIDTH = 60
REPEATED = re.compile(r"(?<![\w-])([^\W\d_]{1,})\s+\1(?![\w-])", re.I)
ALLOWED_REPEATS = {"bardzo", "coraz", "nie", "tak", "ha"}
ORPHAN = re.compile(r"(?:^|[\s(„])[aiouwzAIOUWZ]$")
SYNONYMS = {"rysunek": "rys|ryc|fig|grafi|ilustr|obraz|wykres|schemat|diagram", "listing": "listing|kod|fragment|skrypt"}
KINDS = {"rys": "rysunek", "ryc": "rysunek", "fig": "rysunek", "tab": "tabela", "wyk": "wykres", "sch": "schemat", "fot": "zdjęcie", "zdj": "zdjęcie", "lis": "listing", "kod": "listing", "alg": "algorytm", "dia": "diagram"}
SOURCE_GIVEN = re.compile(r"źródło|opracowanie własne|oprac\.|na podstawie|source|adapted|\[[^\[\]]{1,40}\]|\([^()]*\b(?:19|20)\d\d[^()]*\)", re.I)


# Miejsce do poprawy razem z tekstem przed nim i po nim. Pole hint mówi, co zmienić.
@dataclass
class Place:
    name: str
    page: int
    before: str
    text: str
    after: str
    hint: str = ""


@dataclass
class Figure:
    label: str
    text: str
    page: int
    mentioned: bool
    source: bool


# Wycina z tekstu miejsce od start do end razem z otoczeniem, żeby dało się je znaleźć w pliku. Nie przecina słów.
def cut_place(name, page, text, start, end, hint=""):
    left = text.find(" ", start - WIDTH, start) + 1 or start if start > WIDTH else 0
    right = max(end, text.rfind(" ", end, end + WIDTH)) if end + WIDTH < len(text) else len(text)
    return Place(name, page, ("…" if left else "") + text[left:start], text[start:end], text[end:right] + ("…" if right < len(text) else ""), hint)


def find_unfinished(document):
    pages = {page: re.sub(r"\s+", " ", text) for page, text in document.layout.pages.items()}
    return [cut_place(name, page, text, match.start(), match.end()) for page, text in pages.items() for name, pattern in UNFINISHED for match in pattern.finditer(text)]


# Szuka w zdaniu powtórzonego słowa i zwraca najwyżej jedno trafienie. Pomija zdania bez kropki na końcu, bo to zwykle wiersze tabel, w których powtórzenie jest poprawne. Pomija też nazwy z kodu, na przykład „LPARAM lParam”, bo różnią się nie tylko pierwszą literą.
def repeated_words(text):
    matches = [match for match in REPEATED.finditer(text) if match[1].lower() not in ALLOWED_REPEATS and (len(match[1]) > 1 or match[1] in "aiouwz") and match[1][1:] == match.group().split()[-1][1:]]
    return matches if len(matches) == 1 and SENTENCE_END.search(text) else []


# Zwraca w zdaniu powtórzone słowa i niedokończone miejsca jako czwórki: początek, koniec, nazwa i podpowiedź.
def find_slips(text):
    found = [(match.start(), match.end(), "Powtórzone słowo", "usuń jedno") for match in repeated_words(text)]
    return found + [(match.start(), match.end(), name, "uzupełnij") for name, pattern in UNFINISHED for match in pattern.finditer(text)]


def find_repeated_words(document):
    return [cut_place("Powtórzone słowo", sentence.page, sentence.text, match.start(), match.end()) for sentence in document.sentences for match in repeated_words(sentence.text)]


# Szuka cudzysłowu, po którym otwiera się następny, zanim pierwszy się zamknie. Cytat na kilka akapitów jest poprawny.
def find_open_quotes(document):
    marks = [(match.group(), paragraph, match.start()) for paragraph in document.layout.paragraphs for match in re.finditer("[„”“]", paragraph.text)]
    found = []
    for (mark, paragraph, place), (following, _, _) in zip(marks, marks[1:]):
        if mark == following == "„":
            found.append(cut_place("Cudzysłów bez zamknięcia", [page for start, page in paragraph.pages if start <= place][-1], paragraph.text, place, place + 1))
    return found


# Zestawia podpisy z odwołaniami w tekście. Odwołanie to rodzaj i numer, na przykład „rys. 3.1” albo „na rysunku (3.1)”, a źródło to cytowanie albo dopisek przy podpisie.
def check_figures(document):
    prose = " ".join(paragraph.text for paragraph in document.layout.paragraphs + document.layout.notes)
    figures = []
    for page, text in document.layout.captions:
        head = CAPTION.match(text)
        number = re.search(r"\d+(?:\.\d+)*", head.group())
        kind = KINDS.get(text[:3].lower(), "")
        if not number or not kind:
            continue
        stems = SYNONYMS.get(kind) or "|".join(stem for stem, name in KINDS.items() if name == kind)
        mentioned = re.search(rf"\b(?:{stems})\w*\.?\s*(?:nr\s*)?(?:\(?\d+(?:\.\d+)*[a-z]?\)?\s*(?:,|i|oraz|do|–|-)\s*)*\(?{re.escape(number.group())}(?![\d]|\.\d)", prose, re.I)
        after = document.layout.pages.get(page, "").partition(text[:30])[2][:260 + len(text)] if page else ""
        figures.append(Figure(f"{kind.capitalize()} {number.group()}", text, page, bool(mentioned), bool(SOURCE_GIVEN.search(text) or SOURCE_GIVEN.search(after[:len(text) + 80]))))
    return figures


# Liczy wiersze, które kończą się jednoliterowym słowem. Polskie zasady składu każą przenieść takie słowo do następnego wiersza.
def find_orphans(document):
    pages = {}
    for page, text in document.layout.pages.items():
        if not page:
            continue
        count = sum(bool(ORPHAN.search(line)) and len(line) > 50 and not SENTENCE_END.search(line) for line in text.splitlines())
        if count:
            pages[page] = count
    return pages
