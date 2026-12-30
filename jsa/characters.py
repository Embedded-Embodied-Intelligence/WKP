# Szuka w pliku tego, co JSA pokazuje jako manipulacje: ukrytego tekstu, niewidocznych znaków, liter z obcych alfabetów i rozstrzelonych słów. Sprawdza też, czy polskie litery da się poprawnie odczytać z PDF. Biały tekst na ciemnym tle też trafia na listę, dlatego każde wskazanie sprawdź w pliku.

import re
import unicodedata
from dataclasses import dataclass

import pymupdf
from simplemma import is_known

INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]")
ODD_SPACES = re.compile("[\u00a0\u2000-\u200a\u202f\u205f\u3000]")
GREEK_LOOKALIKES = "οΑΒΕΖΗΙΚΜΝΟΡΤΥΧ"
SPACED_WORD = re.compile(r"\b(?:[^\W\d_] ){3,}[^\W\d_]\b")


# Wskazanie z minor to sama informacja: takie znaki powstają zwykle przy składzie wzorów i numerów.
@dataclass
class Finding:
    name: str
    count: int
    pages: list
    sample: str
    minor: bool = False


# Wskazuje słowa, w których litera łacińska ma podmieniony odpowiednik z cyrylicy albo greki. Zwykłe greckie symbole ze wzorów nie liczą się jako podmiana.
def mixed_alphabet(word):
    scripts = [unicodedata.name(character, "").split(" ")[0] for character in word]
    return "LATIN" in scripts and ("CYRILLIC" in scripts or any(character in GREEK_LOOKALIKES for character in word))


def hidden_text(page):
    pieces = []
    for span in page.get_texttrace():
        color = span["color"] or (0,)
        white = min(color) > 0.95 if len(color) == 3 else len(color) == 1 and color[0] > 0.95
        if span["type"] == 3 or span["opacity"] < 0.1 or white or span["size"] < 2:
            pieces.append("".join(chr(character[0]) for character in span["chars"] if character[0] > 31))
    return "".join(pieces).strip()


# Strona, na której obraz zajmuje ponad pół powierzchni i prawie nie ma tekstu, to zwykle skan. JSA nie przeczyta z niej słów.
def is_picture(page):
    area = sum(abs(pymupdf.Rect(image["bbox"]) & page.rect) for image in page.get_image_info())
    return area > abs(page.rect) / 2 and len(page.get_text().split()) < 20


def picture_pages(path):
    if path.suffix.lower() != ".pdf":
        return []
    with pymupdf.open(path) as pdf:
        return [(number, "strona jest obrazem") for number, page in enumerate(pdf, start=1) if is_picture(page)]


def page_texts(path, document):
    if path.suffix.lower() != ".pdf":
        return [(page, text, "") for page, text in document.layout.pages.items()]
    with pymupdf.open(path) as pdf:
        return [(number, page.get_text(), hidden_text(page)) for number, page in enumerate(pdf, start=1)]


def collect(name, found, minor=False):
    found = [(page, text) for page, text in found if text]
    return Finding(name, len(found), sorted({page for page, _ in found}), ", ".join(dict.fromkeys(text for _, text in found))[:120], minor)


def inspect(path, document):
    pages = page_texts(path, document)
    findings = [
        collect("Ukryty tekst: biały, przezroczysty albo mniejszy niż 2 pt", [(number, hidden) for number, _, hidden in pages]),
        collect("Niewidoczne znaki", [(number, f"U+{ord(match.group()):04X}") for number, text, _ in pages for match in INVISIBLE.finditer(text)]),
        collect("Nietypowe spacje", [(number, f"U+{ord(match.group()):04X}") for number, text, _ in pages for match in ODD_SPACES.finditer(text)], minor=True),
        collect("Słowa z literami z dwóch alfabetów", [(number, word) for number, text, _ in pages for word in re.findall(r"[^\W\d_]+", text) if mixed_alphabet(word)]),
        collect("Symbole, których PDF nie podaje jako tekst, zwykle ze wzorów", [(number, "znak bez opisu") for number, text, _ in pages for _ in re.finditer("[\ufffd\ue000-\uf8ff]", text)], minor=True),
        collect("Rozstrzelone słowa", [(number, match.group()) for number, text, _ in pages for match in SPACED_WORD.finditer(text) if is_known(match.group().replace(" ", "").lower(), lang=("pl", "en"))]),
        collect("Strony, które są obrazem", picture_pages(path)),
    ]
    return findings
