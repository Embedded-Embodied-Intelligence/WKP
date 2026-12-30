# Czyta PDF i EPUB i rozdziela tekst na akapity, drobny druk, nagłówki, podpisy i bibliografię według położenia oraz kroju pisma. Pomija spisy, strony formalne, kod, tabele i wzory. Nie robi OCR, więc skan bez warstwy tekstowej daje pusty wynik.

import re
from collections import Counter
from dataclasses import dataclass

import pymupdf

from jsa.layout import BIBLIOGRAPHY, BIBLIOGRAPHY_PART, BIBLIOGRAPHY_START, BULLET, CAPTION, END_SKIP, LABEL, NOTE, SENTENCE_END, SKIP_SECTION, Layout, Paragraph

# MuPDF sam pisze do okna uwagi o profilach kolorów, które nie zmieniają tekstu. Uszkodzony plik nadal zgłasza błąd.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

MIN_SIZE = 6
TITLE_PAGE_WORDS = 150
DOT_LEADERS = re.compile(r"(\.\s?){5,}")
MONO_FONT = re.compile(r"mono|nimbusmon|courier|cmtt|lmtt|consol|typewriter|menlo|sftt|ectt", re.I)
BOLD_FONT = re.compile(r"bold|black|heavy|cmbx|sfbx|ecbx|lmbx|-bd", re.I)
DECLARATION = re.compile(r"\boświadcza(m|my)\b", re.I)
FORM_PAGE = re.compile(r"^(oświadczenie\b[^.]{0,60}|(wykaz|deklaracja|informacja|zakres|karta)\b.*(gen\s?ai|sztuczn\w+ inteligencj\w+|\bai\b).*)$", re.I)
# Znaki, które pojawiają się w PDF z LaTeXa bez poprawnej mapy fontu: kody T1 odczytane jako Latin-1, sklejone litery „fi” zapisane jako znak sterujący oraz litera rozbita na znak diakrytyczny i literę.
T1_AS_LATIN1 = str.maketrans({"¡": "ą", "¢": "ć", "¦": "ę", "ª": "ł", "«": "ń", "±": "ś", "¹": "ź", "»": "ż", "\x81": "Ą", "\x82": "Ć", "\x86": "Ę", "\x8a": "Ł", "\x8b": "Ń", "\x91": "Ś", "\x99": "Ź", "\x9b": "Ż", "\x10": "“", "\x11": "”", "\x12": "„", "\x13": "«", "\x14": "»", "\x15": "–", "\x16": "—", "\x88": "•"})
# Word zapisuje punktory fontem Symbol albo Wingdings, więc PDF podaje je jako znaki bez opisu.
SYMBOL_BULLET = re.compile(r"^[\uf020-\uf0ff](?=\s|$)")
LIGATURES = {"\x0b": "ff", "\x0c": "fi", "\r": "fl", "\x0e": "ffi", "\x0f": "ffl", "\x1b": "ff", "\x1c": "fi", "\x1d": "fl", "\x1e": "ffi", "\x1f": "ffl"}
SPLIT_ACCENTS = [(re.compile(r"\s?˛\s?([aeAE])"), dict(zip("aeAE", "ąęĄĘ"))), (re.compile(r"˙\s?([zZ])"), dict(zip("zZ", "żŻ"))), (re.compile(r"´\s?([scnozSCNOZ])"), dict(zip("scnozSCNOZ", "śćńóźŚĆŃÓŹ")))]


# Klasa opisuje jeden wiersz strony z położeniem i krojem pisma. Pole gaps liczy szerokie odstępy, więc wiersz tabeli ma ich co najmniej dwa.
@dataclass
class Line:
    page: int
    block: int
    text: str
    size: float
    bold: bool
    mono: bool
    x0: float
    x1: float
    y: float
    edge: bool
    gaps: int = 0


# Składa kawałki tekstu w wiersz. Liczbę w indeksie górnym po słowie albo znaku przestankowym zamienia na znacznik przypisu, żeby nie psuła słowa.
def read_line(line, page, block, height):
    text, sizes, bold, mono = "", Counter(), 0, 0
    for span in line["spans"]:
        piece = span["text"]
        if span["flags"] & 1 and re.fullmatch(r"\s*\d{1,3}\)?\s*", piece) and re.search(r"([^\W\d_]{3}|[.,;:”\"»)])\s*$", text):
            piece = NOTE
        for code in LIGATURES.keys() & set(piece):
            piece = piece.replace(code, LIGATURES[code])
        text += piece
        length = len(piece.strip())
        sizes[round(span["size"] * 2) / 2] += length
        bold += length * bool(span["flags"] & 16 or BOLD_FONT.search(span["font"]))
        mono += length * bool(span["flags"] & 8 or MONO_FONT.search(span["font"]))
    text = SYMBOL_BULLET.sub("•", re.sub(r"\s+", " ", text).strip())
    if not text.strip(NOTE):
        return None
    left, top, right, bottom = line["bbox"]
    middle = (top + bottom) / 2
    return Line(page, block, text, sizes.most_common(1)[0][0], bold > 0.9 * len(text.replace(" ", "")), mono > len(text) / 2, left, right, middle, middle < height * 0.1 or middle > height * 0.9)


# PDF dzieli wiersz przy każdym większym odstępie. Ta funkcja łączy kawałki, które leżą obok siebie na tej samej wysokości.
def read_lines(pdf):
    lines = []
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    for number, page in enumerate(pdf, start=1):
        for index, block in enumerate(page.get_text("dict", flags=flags)["blocks"]):
            for raw in block.get("lines", []):
                line = read_line(raw, number, index, page.rect.height) if abs(raw["dir"][1]) < 0.1 else None
                if line is None:
                    continue
                last = lines[-1] if lines else None
                if last and (last.page, last.block) == (number, index) and abs(last.y - line.y) < 0.4 * line.size and line.x0 >= last.x1 - 1:
                    gap = line.x0 - last.x1
                    last.gaps += gap > 2 * line.size
                    last.size = max(last, line, key=lambda item: len(item.text)).size
                    last.text += (" " if gap > 0.15 * line.size else "") + line.text
                    last.x1, last.bold, last.mono = line.x1, last.bold and line.bold, last.mono and line.mono
                else:
                    lines.append(line)
    return lines


# Odtwarza polskie litery w PDF z zepsutą mapą fontu i podaje, ile znaków naprawił. Zepsuty PDF tak samo źle czyta każdy inny program.
def repair_polish(lines):
    text = "".join(line.text for line in lines)
    wrong = len(re.findall(r"(?<=[a-z])[¡¢¦ª«±¹»]|[¡¢¦ª±¹](?=[a-z])", text))
    if wrong > 3 * len(re.findall(r"[ąęł]", text)):
        for line in lines:
            line.text = line.text.translate(T1_AS_LATIN1)
        return wrong
    repaired = 0
    for line in lines:
        for pattern, letters in SPLIT_ACCENTS:
            line.text, count = pattern.subn(lambda match: letters[match.group(1)], line.text)
            repaired += count
    return repaired


# Usuwa numery stron oraz teksty tej samej wielkości, które powtarzają się na górze albo na dole co najmniej trzech stron. Tytuł rozdziału o większej wielkości zostaje, nawet gdy ma ten sam tekst co nagłówek strony.
def drop_page_furniture(lines):
    pages, outer = {}, {}

    def key(line):
        return re.sub(r"\d+", "#", line.text.lower()), line.size

    for line in lines:
        if line.edge:
            pages.setdefault(key(line), set()).add(line.page)
        top, bottom = outer.get(line.page, (line, line))
        outer[line.page] = (min(top, line, key=lambda item: item.y), max(bottom, line, key=lambda item: item.y))
    repeated = {text for text, where in pages.items() if len(where) >= 3}

    def is_furniture(line):
        number = re.fullmatch(r"\W*(\d+|[ivxlc]+)\W*", line.text, re.I)
        return (line.edge and key(line) in repeated) or (number and (line.edge or line in outer[line.page]))

    return [line for line in lines if not is_furniture(line)]


# Wskazuje strony spisu, czyli takie, na których co najmniej jedna trzecia wierszy kończy się liczbą.
def index_pages(lines):
    total, numbered = Counter(), Counter()
    for line in lines:
        total[line.page] += 1
        numbered[line.page] += line.text[-1].isdigit()
    return {page for page, count in total.items() if numbered[page] >= count / 3}


# Wskazuje strony ze zwykłym tekstem: poza spisem mają co najmniej pięć wierszy, które sięgają od marginesu do marginesu.
def prose_pages(lines, indexes, pages):
    full = Counter()
    for line in lines:
        left, right = pages.get(line.page, (0, 0))
        slack = (right - left) / 8
        full[line.page] += line.page not in indexes and right > 0 and line.x0 <= left + slack and line.x1 >= right - slack and not DOT_LEADERS.search(line.text)
    return {page for page, count in full.items() if count >= 5}


# Wskazuje strony formalne: krótką stronę tytułową, oświadczenia autora i formularze o użyciu AI.
def formal_pages(lines):
    pages = {}
    for line in lines:
        pages.setdefault(line.page, []).append(line.text)
    formal = {page for page, texts in pages.items() if DECLARATION.search(" ".join(texts)) or any(text[0].isupper() and FORM_PAGE.match(text) for text in texts[:6])}
    if 1 in pages and len(" ".join(pages[1]).split()) < TITLE_PAGE_WORDS:
        formal.add(1)
    return formal


# Podaje lewy i prawy margines tekstu głównego na każdej stronie oraz w każdym bloku, który ma co najmniej trzy wiersze. Blok jest potrzebny w artykułach z dwiema kolumnami.
def text_edges(lines, body):
    pages, blocks, sizes = {}, {}, Counter((line.page, line.block) for line in lines)
    for line in lines:
        for edges, key, wanted in ((pages, line.page, abs(line.size - body) <= 0.6 and len(line.text) > 40), (blocks, (line.page, line.block), sizes[line.page, line.block] >= 3)):
            if wanted:
                left, right = edges.get(key, (line.x0, line.x1))
                edges[key] = (min(left, line.x0), max(right, line.x1))
    return pages, blocks


# Sprawdza, czy wiersz należy do tego samego akapitu co poprzedni. Przy dużej interlinii PDF trzyma każdy wiersz w osobnym bloku, dlatego liczy się też to, czy poprzedni wiersz sięga do prawego marginesu.
def same_paragraph(previous, line, pages, blocks):
    if previous is None or BULLET.match(line.text):
        return False
    ended = SENTENCE_END.search(previous.text)
    if not ended and line.text[0].islower() and not LABEL.match(line.text):
        return True
    same_block = (previous.page, previous.block) == (line.page, line.block)
    left, right = blocks.get((previous.page, previous.block)) if same_block and (previous.page, previous.block) in blocks else pages.get(previous.page, (0, 0))
    slack = (right - left) / 8
    full = right and previous.x1 >= right - slack
    if LABEL.match(line.text) and (not full or re.search(r"[.:;,]\W*$", previous.text)):
        return False
    if same_block:
        return bool(ended or full)
    if not full or previous.x0 > left + slack or line.page not in pages:
        return False
    start = line.x0 - pages[line.page][0]
    title = not SENTENCE_END.search(line.text) and line.x1 < pages[line.page][1] - slack
    return start <= slack and not (ended and (title or start > previous.x0 - left + 8))


# Łączy dwa wiersze i usuwa dzielenie wyrazu.
def join_text(first, second):
    hyphenated = re.search(r"[^\W\d_][-\u00ad]$", first) and second[0].islower()
    return (first[:-1] if hyphenated else first + " ") + second


# Dokleja wiersz do akapitu. Akapit pamięta, od którego znaku zaczyna się każda strona.
def append_line(paragraph, line):
    paragraph.text = join_text(paragraph.text, line.text)
    paragraph.pages.append((len(paragraph.text) - len(line.text), line.page))


def read_pdf(path):
    with pymupdf.open(path) as pdf:
        title = (pdf.metadata or {}).get("title") or ""
        lines = read_lines(pdf)
    repaired = repair_polish(lines)
    layout = Layout(title=title, repaired=repaired)
    for line in lines:
        layout.pages[line.page] = layout.pages.get(line.page, "") + line.text.replace(NOTE, "") + "\n"
    lines = drop_page_furniture(lines)
    sizes = Counter()
    for line in lines:
        if not line.mono:
            sizes[line.size] += len(line.text)
    if not sizes:
        return layout
    body = sizes.most_common(1)[0][0]

    indexes, formal = index_pages(lines), formal_pages(lines)
    pages, blocks = text_edges(lines, body)
    prose = prose_pages(lines, indexes, pages)
    section, opened, caption, title, previous = None, 0, None, None, {}
    for line in lines:
        if line.page in formal:
            continue
        large = line.size > body + 0.6
        heading = len(line.text) < 120 and not line.mono and line.gaps < 2 and (large or (line.bold and abs(line.size - body) <= 0.6 and not SENTENCE_END.search(line.text)))
        # Poza bibliografią część spisu to tylko duży nagłówek pod koniec pracy, bo „Artykuły” to także tytuł zwykłego podrozdziału.
        part = BIBLIOGRAPHY_PART.match(line.text) if section == "bibliography" else large and line.page > 0.7 * lines[-1].page and BIBLIOGRAPHY_START.match(line.text)
        if part or (not line.text[0].islower() and (BIBLIOGRAPHY.match(line.text) or SKIP_SECTION.match(line.text))):
            section, opened = "skip" if SKIP_SECTION.match(line.text) else "bibliography", line.page
            previous, title = {}, None
            continue
        if section == "skip" and line.page > opened and line.page in prose:
            section = None
        if section and line.page not in indexes and ((heading and line.text[0].isalnum() and (section == "skip" or line.size > body + 1.4)) or (len(line.text) < 60 and END_SKIP.match(line.text))):
            section = None
        if section == "bibliography" and layout.bibliography and line.page > layout.bibliography[-1].page + 1:
            section = None
        if section == "bibliography" and line.size >= MIN_SIZE:
            layout.bibliography.append(line)
            continue
        if section:
            continue
        if CAPTION.match(line.text):
            caption = line
            layout.captions.append((line.page, line.text))
            continue
        if caption and caption.page == line.page and 0 <= line.y - caption.y < 1.45 * line.size and not SENTENCE_END.search(caption.text) and abs(line.size - caption.size) <= 0.6 and not heading:
            layout.captions[-1] = (caption.page, join_text(layout.captions[-1][1], line.text))
            caption = line
            continue
        caption = None
        if heading:
            if title and title.page == line.page and title.size == line.size and line.y - title.y < 2 * line.size and not LABEL.match(line.text):
                layout.headings[-1] = (line.page, join_text(layout.headings[-1][1], line.text), line.size)
            else:
                layout.headings.append((line.page, line.text, line.size))
            previous, title = {}, line
            continue
        if line.mono or line.gaps >= 2 or DOT_LEADERS.search(line.text) or line.size < MIN_SIZE:
            continue
        small = line.size < body - 0.6
        group = layout.notes if small else layout.paragraphs
        if group and same_paragraph(previous.get(small), line, pages, blocks):
            append_line(group[-1], line)
        else:
            group.append(Paragraph(line.text, [(0, line.page)], len(layout.headings)))
        previous[small] = line
    entries = Counter()
    for line in layout.bibliography:
        entries[line.size] += len(line.text)
    layout.bibliography = [line for line in layout.bibliography if line.size > entries.most_common(1)[0][0] - 1]
    return layout
