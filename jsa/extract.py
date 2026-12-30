# Czyta pracę i źródła w kilku formatach i dzieli tekst na zdania oraz fragmenty około 1000 znaków. Nie ocenia tekstu. Pliki DOC i RTF odrzuca, bo trzeba je najpierw zapisać jako DOCX.

import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from jsa.layout import BIBLIOGRAPHY, BIBLIOGRAPHY_PART, CAPTION, END_SKIP, NOTE, SENTENCE_END, SKIP_SECTION, Layout, Paragraph
from jsa.pdf import MONO_FONT, read_pdf

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FRAGMENT_CHARS = 1000
MIN_FRAGMENT_CHARS = 400
SUPPORTED = {".pdf", ".epub", ".docx", ".odt", ".html", ".htm", ".txt", ".md"}

FORM_FIELD = re.compile(r"^((tytuł|temat)( pracy)?|autor(ka)?|imię i nazwisko|promotor|opiekun( pracy)?|recenzent|(nr|numer) (albumu|indeksu)|kierunek( studiów)?|specjalność|specjalizacja|(forma|poziom|profil) \w+|wydział|katedra|słowa klucz(e|owe)|title|author|supervisor|key ?words|field of study)\s*:", re.I)
BIBLIOGRAPHY_ENTRY = re.compile(r"^\[\d+\]\s+[A-ZĄĆĘŁŃÓŚŹŻ]")
LIST_NUMBER = re.compile(r"\(?(?:\d{1,2}|[a-z])[.)]", re.I)
BOUNDARY = re.compile(rf"[.!?…]+[\"”»)\]{NOTE}]*(?:\s*\[[^\[\]]{{1,60}}\]\.?)*{NOTE}*\s+(?=[\"„«(\[]?[A-ZĄĆĘŁŃÓŚŹŻ0-9])")
ABBREVIATION = re.compile(r"(?:^|[\s(\[„\"])(?:np|tj|tzn|tzw|m\.in|in|ok|dr|prof|hab|mgr|inż|rys|ryc|tab|str|s|r|w|nr|poz|por|zob|ang|pol|łac|al|art|ust|pkt|lit|vol|no|pp|fig|eq|sec|e\.g|i\.e|cf|vs|ww|św|ul|godz|min|sek|tys|mln|mld|wg|jw|cd)\.$", re.I)
YEAR_END = re.compile(r"\d{4} r\.$")
CHAPTER = re.compile(r"(rozdział|chapter)\s+(\d+|[ivx]+)\.?\s*(.*)$", re.I)
NUMBERED = re.compile(r"\d{1,2}\.?\s+[^\W\d_]{2}")
UNNUMBERED = re.compile(r"(wstęp|wprowadzenie|zakończenie|podsumowanie|wnioski|streszczenie|abstract|introduction|summary|conclusions?|dodatek|załącznik|appendix)\b", re.I)
ENGLISH = {"the", "of", "and", "to", "in", "is", "that", "for", "with", "are", "this", "we", "on", "by", "an", "from", "which"}
POLISH = {"i", "w", "z", "na", "się", "do", "jest", "oraz", "że", "nie", "to", "dla", "przez", "jako", "który", "które", "są", "od", "po", "a"}


# Zdanie pamięta, czy stoi przy nim odsyłacz do przypisu dolnego.
@dataclass
class Sentence:
    text: str
    page: int
    note: bool = False
    chapter: str = ""


# Fragment z drobnego druku to zwykle przypisy. Podobieństwo sprawdzamy w nim tak samo, ale AI i stylu już nie.
@dataclass
class Fragment:
    number: int
    sentences: list
    language: str
    small: bool = False

    @property
    def text(self):
        return " ".join(sentence.text for sentence in self.sentences)

    @property
    def page(self):
        return self.sentences[0].page

    @property
    def chapter(self):
        return self.sentences[0].chapter


@dataclass
class Document:
    name: str
    fragments: list
    layout: Layout

    @property
    def sentences(self):
        return [sentence for fragment in self.fragments for sentence in fragment.sentences]


class UnreadableDocument(Exception):
    """Plik nie ma tekstu, z którym program może pracować."""


# Układa akapity bez numerów stron. Każdy akapit to para: tekst i poziom nagłówka, a zero oznacza zwykły tekst. Wyższy poziom nagłówka dostaje większą wielkość, tak jak w PDF.
def flowing_layout(items):
    layout, section = Layout(), None
    for text, level in items:
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        layout.pages[0] = layout.pages.get(0, "") + text.replace(NOTE, "") + "\n"
        if BIBLIOGRAPHY.match(text) or SKIP_SECTION.match(text):
            section = "bibliography" if BIBLIOGRAPHY.match(text) else "skip"
        elif section == "bibliography" and BIBLIOGRAPHY_PART.match(text):
            continue
        elif level or (len(text) < 60 and END_SKIP.match(text) and not SENTENCE_END.search(text)):
            section = None
            layout.headings.append((0, text, 10 - level))
        elif section == "bibliography":
            layout.bibliography.append(text)
        elif CAPTION.match(text):
            layout.captions.append((0, text))
        elif not section:
            layout.paragraphs.append(Paragraph(text, [(0, 0)], len(layout.headings)))
    return layout


def heading_level(name):
    found = re.match(r"(?:heading|nagwek|nagłówek|h)\s*(\d)", name, re.I)
    return int(found[1]) if found else 0


# Sprawdza, czy styl albo kawałek tekstu w Wordzie ma krój o stałej szerokości. Tak wygląda kod.
def is_mono(node):
    fonts = [font.get(WORD + "ascii") or "" for font in node.iter(WORD + "rFonts")]
    return bool(fonts) and all(MONO_FONT.search(font) for font in fonts)


# Uznaje akapit za kod, gdy cały jego tekst ma taki krój. Sama nazwa funkcji w zdaniu nie wystarcza.
def is_code(paragraph):
    runs = [run for run in paragraph.iter(WORD + "r") if any((node.text or "").strip() for node in run.iter(WORD + "t"))]
    return bool(runs) and all(map(is_mono, runs))


# Zwraca style kodu razem ze stylami, które po nich dziedziczą.
def code_styles(root):
    parents = {style.get(WORD + "styleId"): style.find(WORD + "basedOn") for style in root.iter(WORD + "style")}
    code = {style.get(WORD + "styleId") for style in root.iter(WORD + "style") if is_mono(style)}
    for _ in parents:
        code |= {name for name, parent in parents.items() if parent is not None and parent.get(WORD + "val") in code}
    return code


def read_docx(path):
    pieces = {WORD + "tab": " ", WORD + "br": " ", WORD + "footnoteReference": NOTE, WORD + "endnoteReference": NOTE, WORD + "noBreakHyphen": "-"}
    items = []
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
        notes = ElementTree.fromstring(archive.read("word/footnotes.xml")) if "word/footnotes.xml" in archive.namelist() else None
        code = code_styles(ElementTree.fromstring(archive.read("word/styles.xml"))) if "word/styles.xml" in archive.namelist() else set()
    for paragraph in root.iter(WORD + "p"):
        style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
        style = style.get(WORD + "val") if style is not None else ""
        if style in code or is_code(paragraph) or re.match(r"(toc|spis|title|subtitle|tytu|podtytu|author|date)", style, re.I):
            continue
        text = "".join(node.text or "" if node.tag == WORD + "t" else pieces.get(node.tag, "") for node in paragraph.iter())
        items.append((text, heading_level(style)))
    layout = flowing_layout(items)
    if notes is not None:
        texts = ("".join(node.text or "" for node in note.iter(WORD + "t")).strip() for note in notes.iter(WORD + "footnote"))
        layout.notes = [Paragraph(text, [(0, 0)]) for text in texts if text]
    return layout


def odt_text(node):
    kind = node.tag.split("}")[1]
    inside = NOTE if kind == "note" else " " if kind in ("s", "tab", "line-break") else (node.text or "") + "".join(odt_text(child) for child in node)
    return inside + (node.tail or "")


def read_odt(path):
    text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("content.xml"))
    skipped = {id(node) for group in (*root.iter(text + "note"), *root.iter(text + "table-of-content")) for node in group.iter()}
    items = []
    for node in root.iter():
        if node.tag in (text + "p", text + "h") and id(node) not in skipped and node.get(text + "style-name") not in ("Title", "Subtitle", "Author", "Date"):
            tail, node.tail = node.tail, None
            items.append((odt_text(node), int(node.get(text + "outline-level", 1)) if node.tag == text + "h" else 0))
            node.tail = tail
    layout = flowing_layout(items)
    layout.notes = [Paragraph("".join(body.itertext()).strip(), [(0, 0)]) for body in root.iter(text + "note-body")]
    return layout


# Zbiera akapity ze strony WWW zapisanej na dysku. Pomija menu, stopkę, skrypty i kod.
class PageText(HTMLParser):
    SKIPPED = {"script", "style", "nav", "header", "footer", "aside", "form", "pre", "noscript", "svg", "sup"}
    BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "div", "section", "article", "blockquote", "br", "title", "dd", "dt", "figcaption"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.current, self.depth, self.title, self.tag = [], "", 0, "", ""

    def flush(self):
        if self.tag == "title":
            self.title = self.current.strip()
        else:
            self.items.append((self.current, heading_level(self.tag)))
        self.current = ""

    def handle_starttag(self, tag, attributes):
        self.depth += tag in self.SKIPPED
        if tag in self.BLOCKS:
            self.flush()
            self.tag = tag

    def handle_endtag(self, tag):
        self.depth -= tag in self.SKIPPED and self.depth > 0
        if tag in self.BLOCKS:
            self.flush()
            self.tag = ""

    def handle_data(self, data):
        if not self.depth:
            self.current += data


def html_layout(html):
    page = PageText()
    page.feed(html)
    page.flush()
    layout = flowing_layout(page.items)
    layout.title = page.title
    return layout


def read_text(path):
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1250", errors="replace")


# Zostawia akapity, które są prozą: co najmniej 6 słów i przewaga liter nad cyframi i symbolami. Odrzuca pola formularzy uczelni i nagłówki pisane wielkimi literami.
def is_prose(text):
    if BIBLIOGRAPHY_ENTRY.match(text) or FORM_FIELD.match(text) or text.isupper():
        return False
    words = re.findall(r"[^\W\d_]{2,}", text)
    visible = re.sub(r"\s", "", text)
    return len(words) >= 6 and sum(map(len, words)) >= 0.7 * len(visible)


# Dzieli akapit na zdania. Numer punktu listy zostaje przy swoim zdaniu, a samotny odsyłacz przy zdaniu poprzednim.
def split_sentences(text):
    pieces, start = [], 0
    for match in BOUNDARY.finditer(text):
        candidate = text[start:match.end()].strip()
        following = text[match.end():match.end() + 1]
        if LIST_NUMBER.fullmatch(candidate) or re.search(r"(?:^|\s)[A-ZĄĆĘŁŃÓŚŹŻ]\.$", candidate):
            continue
        if ABBREVIATION.search(candidate) and not (YEAR_END.search(candidate) and not following.isdigit()):
            continue
        pieces.append(candidate)
        start = match.end()
    pieces.append(text[start:].strip())
    sentences = []
    for piece in pieces:
        if sentences and not re.search(r"[^\W\d_]{2}", piece):
            sentences[-1] = f"{sentences[-1]} {piece}".strip()
        elif piece:
            sentences.append(piece)
    return sentences


def guess_language(text):
    words = re.findall(r"[^\W\d_]+", text.lower())
    english = sum(word in ENGLISH for word in words)
    polish = sum(word in POLISH for word in words) + sum(bool(re.search(r"[ąćęłńóśźż]", word)) for word in words)
    return "en" if english > polish else "pl"


def group_language(sentences):
    return guess_language(" ".join(sentence.text for sentence in sentences))


# Podaje tytuł rozdziału po każdym nagłówku: „Rozdział 2”, „2 Metody” albo „Wstęp”. Pogrubiony punkt listy też ma numer, dlatego numer liczy się tylko przy wielkości pisma, którą mają rozdziały. Gdy praca nie numeruje rozdziałów, rozdziałem jest nagłówek o największej wielkości, która występuje co najmniej trzy razy.
def chapter_titles(headings):
    numbered = Counter(size for _, text, size in headings if CHAPTER.match(text) or NUMBERED.match(text))
    smallest = max((size for size, count in numbered.items() if count >= 2), default=0) - 0.6
    sizes = Counter(size for _, _, size in headings if size)
    largest = max((size for size, count in sizes.items() if count >= 3), default=0) if numbered.total() < 2 else 0
    titles, current, waiting = [""], "", False
    for _, text, size in headings:
        named = CHAPTER.match(text)
        if waiting:
            current, waiting = f"{current}. {text}", False
        elif named:
            current, waiting = f"Rozdział {named[2]}" + (f". {named[3]}" if named[3] else ""), not named[3]
        elif re.fullmatch(r"\d{1,2}\.?", text):
            current, waiting = f"Rozdział {text.strip('.')}", True
        elif (NUMBERED.match(text) and size >= smallest) or UNNUMBERED.match(text) or (largest and size >= largest):
            current = text
        titles.append(current)
    return titles


# Zamyka grupę zdań. Krótką końcówkę dokleja do poprzedniej grupy z tego samego rozdziału i w tym samym języku.
def close_group(groups, current):
    last = groups[-1] if groups else current
    short = sum(len(sentence.text) + 1 for sentence in current) < MIN_FRAGMENT_CHARS
    if short and last is not current and last[0].chapter == current[0].chapter and group_language(last) == group_language(current):
        last.extend(current)
    else:
        groups.append(current)


# Dzieli tekst na fragmenty, każdy rozdział osobno. Dzięki temu dopisany akapit zmienia podział tylko w swoim rozdziale.
def build_fragments(paragraphs, titles, small, first_number):
    groups, current, length = [], [], 0
    for paragraph in paragraphs:
        text = re.sub(r"\s+", " ", paragraph.text).strip()
        if not is_prose(text):
            continue
        cursor, chapter = 0, titles[paragraph.headings]
        if current and chapter != current[0].chapter:
            close_group(groups, current)
            current, length = [], 0
        for sentence in split_sentences(text):
            found = text.find(sentence[:40], cursor)
            cursor = found if found >= 0 else cursor
            page = [number for start, number in paragraph.pages if start <= cursor][-1]
            clean = re.sub(r"\s+", " ", sentence.replace(NOTE, "")).strip()
            language = guess_language(clean) if len(clean) > 60 else None
            if current and (length >= FRAGMENT_CHARS or (length >= MIN_FRAGMENT_CHARS and language and language != group_language(current))):
                groups.append(current)
                current, length = [], 0
            current.append(Sentence(clean, page, NOTE in sentence, chapter))
            length += len(clean) + 1
    if current:
        close_group(groups, current)
    return [Fragment(number, group, group_language(group), small) for number, group in enumerate(groups, start=first_number)]


def read_layout(path, suffix):
    if suffix in (".pdf", ".epub"):
        return read_pdf(path)
    if suffix == ".docx":
        return read_docx(path)
    if suffix == ".odt":
        return read_odt(path)
    if suffix in (".html", ".htm"):
        return html_layout(read_text(path))
    return flowing_layout((block.lstrip("# "), len(block) - len(block.lstrip("#"))) for block in re.split(r"\n\s*\n", read_text(path)))


def read_document(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED:
        raise UnreadableDocument("Nieobsługiwany format. Zapisz plik jako PDF, DOCX, ODT albo TXT.")
    try:
        layout = read_layout(path, suffix)
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, RuntimeError, ValueError) as error:
        raise UnreadableDocument(f"Plik jest uszkodzony albo ma hasło ({error}).") from error
    titles = chapter_titles(layout.headings)
    fragments = build_fragments(layout.paragraphs, titles, False, 1)
    fragments += build_fragments(layout.notes, titles, True, len(fragments) + 1)
    if not fragments:
        raise UnreadableDocument("Plik nie ma tekstu. Jeśli to skan, program go nie przeczyta.")
    return Document(path.name, fragments, layout)
