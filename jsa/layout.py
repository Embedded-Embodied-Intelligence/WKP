# Opisuje wspólny układ dokumentu, do którego trafia każdy format: akapity, drobny druk, nagłówki, podpisy i bibliografia. Trzyma też wzorce, po których program poznaje rolę wiersza. Wzorce są polskie i angielskie, więc praca w innym języku straci spisy i bibliografię.

import re
from dataclasses import dataclass, field

# Znak z obszaru prywatnego Unicode oznacza miejsce przypisu dolnego. Nie występuje w zwykłym tekście i znika przy podziale na zdania.
NOTE = "\ue000"

BIBLIOGRAPHY = re.compile(r"^((rozdział\s+)?\d+\.?\s+)?(spis literatury|wykaz (literatury|źródeł|cytowań)|bibliografia( i netografia)?|netografia|literatura( przedmiotu| źródłowa| i źródła)?|piśmiennictwo|źródła( internetowe)?|references|bibliography|works cited|spis źródeł)\s*:?$", re.I)
# Tak nazywają się części bibliografii w pracy, która dzieli ją według rodzaju źródeł. Od nazw z BIBLIOGRAPHY_START spis może się zacząć bez nagłówka „Bibliografia”.
BIBLIOGRAPHY_START = re.compile(r"^((\d+|[ivx]+)\.?\s+)?(książki|artykuły( naukowe| prasowe)?|książki i artykuły|czasopisma|publikacje( \w+)?|akty prawne|strony (internetowe|www)|źródła (elektroniczne|drukowane|prawne))\s*:?$", re.I)
BIBLIOGRAPHY_PART = re.compile(r"^((\d+|[ivx]+)\.?\s+)?(książki|artykuły( naukowe| prasowe)?|książki i artykuły|czasopisma|publikacje( \w+)?|opracowania|(pozycje|wydawnictwa) (książkowe|zwarte|ciągłe)|akty prawne|ustawy( i rozporządzenia)?|orzecznictwo|dokumenty|dokumentacja|raporty|normy|strony (internetowe|www)|(pozostałe |inne )?źródła( elektroniczne| drukowane| prawne)?|materiały (konferencyjne|internetowe)|prace dyplomowe|inne)\s*:?$", re.I)
SKIP_SECTION = re.compile(r"^((rozdział\s+)?\d+\.?\s+)?(spis (treści|rysunków|tabel|tablic|ilustracji|listingów|rzeczy|wykresów|algorytmów|załączników|fotografii|schematów)|wykaz (skrótów|akronimów|oznaczeń|symboli|rysunków|tabel|listingów|załączników|ilustracji|pojęć)|(table of )?contents|list of (figures|tables|listings|abbreviations|symbols))( i \w+)?\s*:?$", re.I)
END_SKIP = re.compile(r"^(rozdział|dodatek|załącznik|appendix|chapter|streszczenie|abstract|summary|wstęp|wprowadzenie|introduction)\b", re.I)
CAPTION = re.compile(r"^(?=[A-ZŹ])(?i:rysunek|rys\.|rycina|ryc\.|tabela|tab\.|tablica|wykres|schemat|diagram|fotografia|fot\.|zdjęcie|listing|kod źródłowy|figure|fig\.|table|algorytm|algorithm)\s*\d++(?>(\.\d+)*)[a-z]?\s*[.:–—-]?\s*(?=[^a-ząćęłńóśźż\s]|$)")
BULLET = re.compile(r"[•▪◦‣∙●○■□➢✓]")
LABEL = re.compile(r"([–—-]|\(?(\d{1,2}|[a-zA-Z])[.)])\s")
SENTENCE_END = re.compile(r"[.!?:;][^\w\s]*$")


# Akapit pamięta strony jako pary: numer znaku i numer strony, oraz liczbę nagłówków, które stoją przed nim.
@dataclass
class Paragraph:
    text: str
    pages: list
    headings: int = 0


@dataclass
class Layout:
    title: str = ""
    repaired: int = 0
    paragraphs: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    headings: list = field(default_factory=list)
    captions: list = field(default_factory=list)
    bibliography: list = field(default_factory=list)
    pages: dict = field(default_factory=dict)
