# Czyta pozycje bibliografii, łączy je z odsyłaczami w tekście i z plikami źródeł oraz sprawdza formę zapisu. Szuka też zdań, które mogą potrzebować źródła. Rozpoznaje odsyłacze [3], [3–7], [Kow20], (Kowalski, 2019) i przypisy dolne. Nie ocenia jakości źródeł i nie zagląda do internetu, bo tym zajmuje się library.py.

import re
import unicodedata
from dataclasses import dataclass, field
from statistics import median

from jsa.similarity import has_citation

LABEL = r"\d{1,3}|[A-ZĄĆĘŁŃÓŚŹŻ][\w+]{0,10}\d{2}[a-z]?|[A-Z]{2,6}"
MARK = re.compile(rf"^\s*(?:\[({LABEL})\]|(\d{{1,3}})[.)])\s*(?=\S)")
URL = re.compile(r"(?:https?://|www\.)[^\s\[\]()<>„”\"]+", re.I)
DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>„”]+", re.I)
ARXIV = re.compile(r"arxiv\s*:?\s*(?:abs/|preprint\s*)?(\d{4}\.\d{4,5})", re.I)
YEAR = re.compile(r"\b(19\d\d|20[0-3]\d)\b")
ACCESS_DATE = re.compile(r"dost[eę]p|accessed|retrieved|visited|odczyt|odwiedz|pobran|stan na|\d{1,2}[.\-/]\d{1,2}[.\-/]\d{2,4}|\d{4}-\d\d-\d\d", re.I)
ACCESS_NOTE = re.compile(r"[\[(][^\])]*(?:dost[eę]p|accessed|retrieved|odczyt)[^\])]*[\])]", re.I)
VENUE = re.compile(r"proceedings|conference|konferencj|journal|transactions|symposium|workshop|universit|uniwersytet|politechni|press\b|wydawnictwo|oficyna|publish|springer|elsevier|\bieee\b|\bacm\b|lecture notes|vol\.|\bpp?\.|\bs\.\s*\d|preprint", re.I)
BRACKET = re.compile(r"\[([^\[\]]{1,80})\]")
BRACKET_RANGE = re.compile(r"\[(\d{1,3})\]\s*[–—-]\s*\[(\d{1,3})\]")
AUTHOR_YEAR = re.compile(r"\(([^()]*?\b(?:19|20)\d\d[a-z]?\b[^()]*)\)")
NAME = r"[A-ZĄĆĘŁŃÓŚŹŻ][^\W\d_]{2,}"
LONG_RUN = 45
TITLE_AREA = 550


@dataclass
class Entry:
    label: str
    text: str
    page: int
    cited: int = 0
    source: str = ""
    remarks: list = field(default_factory=list)

    @property
    def url(self):
        found = URL.search(self.text)
        return found.group().rstrip(".,;") if found else ""

    @property
    def doi(self):
        found = DOI.search(self.text)
        return found.group().rstrip(".,;)").lower() if found else ""


# Usuwa z tekstu wszystko poza literami bez ogonków. Dzięki temu dzielenie wyrazów, spacje i zepsute akcenty nie przeszkadzają w porównaniu tytułów.
def squeeze(text):
    text = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    return re.sub(r"[^a-z]", "", text)


# Dokleja wiersz do pozycji. Adres i numer DOI przełamany między wierszami składa bez spacji.
def join_lines(text, line):
    address = re.search(r"(https?://|www\.)\S*$", text) and not re.match(r"[\[(]|dost|data|accessed|retrieved", line, re.I) and not (text[-1] in ".,;" and line[0].isupper())
    number = re.search(r"\b10\.\d{4,9}/\S*$", text) and (text[-1] in "-/_" or line[0].isdigit() or line[0].islower())
    if address or number:
        return text + line
    if re.search(r"[^\W\d_][-\u00ad]$", text) and line[0].islower():
        return text[:-1] + line
    return f"{text} {line}"


# Wskazuje wiersze, od których zaczyna się nowa pozycja: po numerze albo po wysuniętym początku wiersza.
def entry_starts(lines):
    brackets = [index for index, line in enumerate(lines) if re.match(rf"\[({LABEL})\]", line.text)]
    if len(brackets) >= 2:
        return set(brackets)
    numbers, expected = [], 1
    for index, line in enumerate(lines):
        found = re.match(r"(\d{1,3})[.)]\s", line.text)
        if found and int(found[1]) == expected:
            numbers.append(index)
            expected += 1
    if len(numbers) >= 2:
        return set(numbers)
    left, right = {}, {}
    for line in lines:
        left[line.page] = min(left.get(line.page, line.x0), line.x0)
        right[line.page] = max(right.get(line.page, line.x1), line.x1)
    if sum(line.x0 > left[line.page] + 6 for line in lines) >= len(lines) / 5:
        return {index for index, line in enumerate(lines) if line.x0 <= left[line.page] + 2}
    gaps = [line.y - before.y for before, line in zip(lines, lines[1:]) if line.page == before.page and line.y > before.y]
    usual = median(gaps) if gaps else 0
    starts = {0}
    for index, (before, line) in enumerate(zip(lines, lines[1:]), start=1):
        apart = line.page == before.page and line.y - before.y > 1.25 * min(usual, 1.9 * line.size)
        if apart or (before.x1 < right[before.page] - 40 and line.text[0].isupper()):
            starts.add(index)
    return starts


def read_entries(layout):
    texts = []
    if layout.bibliography and isinstance(layout.bibliography[0], str):
        texts = [(text, 0) for text in layout.bibliography]
    elif layout.bibliography:
        starts = entry_starts(layout.bibliography)
        for index, line in enumerate(layout.bibliography):
            if index in starts or not texts:
                texts.append((line.text, line.page))
            else:
                texts[-1] = (join_lines(texts[-1][0], line.text), texts[-1][1])
    entries = []
    for text, page in texts:
        mark = MARK.match(text)
        text = text[mark.end():] if mark else text
        if len(squeeze(text)) >= 8:
            text = re.sub(r"(https?:)\s+(?=//)", r"\1", re.sub(r"\s+", " ", text)).strip()
            entries.append(Entry((mark[1] or mark[2]) if mark else "", text, page))
    return entries


# Podaje numery i skróty z nawiasów kwadratowych. Przedział liczb ze wzoru, na przykład [0, 1], nie jest odsyłaczem.
def bracket_labels(text, labels):
    found = []
    for first, last in BRACKET_RANGE.findall(text):
        found += [str(number) for number in range(int(first), min(int(last), int(first) + 30) + 1)]
    for match in BRACKET.finditer(text):
        if re.search(r"[∈=<>≤≥]\s*$", text[:match.start()]):
            continue
        parts = [part.strip() for part in re.split(r"[,;]", match[1])]
        if parts[0] in labels:
            found += [part for part in parts if part in labels]
        for part in parts:
            span = re.fullmatch(r"(\d{1,3})\s*[–—-]\s*(\d{1,3})", part)
            if span and int(span[1]) < int(span[2]) <= int(span[1]) + 30:
                found += [str(number) for number in range(int(span[1]), int(span[2]) + 1)]
            elif re.fullmatch(r"[1-9]\d{0,2}", part) and "0" not in parts and part == parts[0]:
                found.append(part)
    return list(dict.fromkeys(found))


# Porównuje nazwiska bez końcówek, bo w zdaniu stoją odmienione: „według Zielińskiej (2020)”.
def same_name(first, second):
    first, second = squeeze(first), squeeze(second)
    size = max(4, min(len(first), len(second)) - 3)
    return first[:size] == second[:size]


def author_year_entries(text, entries):
    found = []
    for match in AUTHOR_YEAR.finditer(text):
        for part in match[1].split(";"):
            years = YEAR.findall(part)
            names = re.findall(NAME, part) or re.findall(NAME, text[max(0, match.start() - 60):match.start()])[-2:]
            for entry in entries:
                if years and years[0] in entry.text and any(same_name(name, author) for name in names for author in re.findall(NAME, entry.text[:120])[:6]):
                    found.append(entry)
    return found


# Zwraca listę pozycji cytowanych w każdym zdaniu oraz numery, których nie ma w bibliografii.
def link_citations(document, entries):
    labels = {entry.label: entry for entry in entries if entry.label}
    cited, missing = [], {}
    numeric = sum(label.isdigit() for label in labels) >= 2
    for sentence in document.sentences:
        found = []
        for label in bracket_labels(sentence.text, labels):
            if label in labels:
                found.append(labels[label])
            elif numeric:
                missing.setdefault(label, set()).add(sentence.page)
        if not labels:
            found = author_year_entries(sentence.text, entries)
        found = list({id(entry): entry for entry in found}.values())
        for entry in found:
            entry.cited += 1
        cited.append(found)
    # Odsyłacz może stać też w podpisie, tabeli albo krótkim punkcie listy, dlatego na końcu liczy się cały tekst poza spisem pozycji.
    everywhere = "\n".join(line for page in document.layout.pages.values() for line in page.splitlines() if not MARK.match(line))
    for label in bracket_labels(everywhere, labels):
        if label in labels:
            labels[label].cited = labels[label].cited or 1
    if not labels:
        notes = squeeze(" ".join(note.text for note in document.layout.notes))
        for entry in entries:
            names = re.findall(NAME, entry.text)
            entry.cited += bool(names and not entry.cited and len(names[0]) > 3 and squeeze(names[0]) in notes)
    return cited, missing


# Podaje tytuł z pozycji: tekst w cudzysłowie albo kawałek z największą liczbą małych słów. Pomija nazwy czasopism, konferencji i wydawnictw.
def title_of(entry):
    for quoted in re.finditer(r"[„“\"«]([^„“”\"»]{8,300})[”“\"»]", entry.text):
        if not VENUE.search(quoted[1]) and not re.search(r"(\[?w:\]?|\bin:)\s*$", entry.text[:quoted.start()], re.I):
            return quoted[1].strip(" ,.")
    text = DOI.sub(" ", URL.sub(" ", ACCESS_NOTE.sub(" ", entry.text)))
    pieces = [piece.strip() for piece in re.split(r"(?<=[^\W\d_]{3})[.?!]\s+|(?<=[\w.])[,;]\s+|\)\s*[.,]\s*", text) if piece and len(piece.strip()) > 5]
    if not pieces:
        return ""

    def weight(piece):
        words = re.findall(r"[^\W\d_]{2,}", piece)
        return len(words) + 2 * sum(word[0].islower() for word in words) - 12 * bool(VENUE.search(piece)) - 12 * bool(ACCESS_DATE.search(piece))

    return max(pieces, key=weight)


# Zwraca długość najdłuższego wspólnego ciągu liter. Krótszych niż size nie szuka.
def common_run(text, other, size):
    places = {other[start:start + size] for start in range(len(other) - size + 1)}
    best = run = 0
    for start in range(len(text) - size + 1):
        run = run + 1 if text[start:start + size] in places else 0
        best = max(best, run + size - 1 if run else 0)
    return best


# Podaje siłę dopasowania pozycji do pliku jako parę: liczba wspólnych liter i pokryta część tytułu. Musi się zgadzać co najmniej 75% tytułu na górze pierwszej strony, w nazwie pliku albo w jego metadanych.
def match_strength(title, core, first, names):
    run = max(common_run(title, text, 8) for text in (first[:TITLE_AREA], *names))
    if run >= max(12, 0.75 * len(title)):
        return run, run / len(title)
    inside = max((len(name) for name in names if len(name) >= 14 and name in core), default=0)
    long = common_run(core, first, 12)
    run = max(inside, long if long >= LONG_RUN else 0)
    return run, run / max(1, len(title))


# Przypisuje plikom źródeł pozycje bibliografii.
def link_sources(entries, sources):
    prepared = []
    for entry in entries:
        pieces = re.split(r"(?<=[^\W\d_]{3})\.\s+|,\s+", URL.sub(" ", entry.text))
        prepared.append((entry, squeeze(title_of(entry)), squeeze(" ".join(piece for piece in pieces if not VENUE.search(piece)))))
    links = {}
    for source in sources:
        pages = source.layout.pages
        first = squeeze(pages[min(pages)][:2500]) if pages else ""
        names = (squeeze(source.layout.title), squeeze(re.sub(r"\.\w{2,5}$", "", source.name)))
        strength, entry = max(((match_strength(title, core, first, names), entry) for entry, title, core in prepared), key=lambda item: item[0], default=((0, 0), None))
        if strength[0]:
            links[source.name] = entry
            entry.source = entry.source or source.name
    return links


# Dopisuje uwagi o formie pozycji. Data dostępu jest potrzebna tylko przy stronach WWW, a nie przy artykułach z numerem DOI albo arXiv.
def check_form(entries):
    seen = {}
    for entry in entries:
        address = entry.url
        if not entry.cited:
            entry.remarks.append("brak odsyłacza w tekście")
        if address and len(squeeze(URL.sub(" ", entry.text))) < 12:
            entry.remarks.append("sam adres, bez autora i tytułu")
        elif not address and not re.search(r"(19\d\d|20[0-3]\d)|\bb\.?\s?[dr]\.", entry.text):
            entry.remarks.append("brak roku")
        if address and not entry.doi and not ARXIV.search(entry.text) and not ACCESS_DATE.search(URL.sub(" ", entry.text)):
            entry.remarks.append("strona WWW bez daty dostępu")
        for key in (entry.doi, address.lower().rstrip("/"), squeeze(title_of(entry))):
            if len(key) < 12:
                continue
            if key in seen and seen[key] is not entry:
                entry.remarks.append(f"powtarza pozycję {seen[key].label or seen[key].text[:40]}")
                break
            seen[key] = entry


# Podaje krótką nazwę pozycji: numer z nawiasu albo nazwisko i rok.
def name_of(entry):
    if entry.label:
        return f"[{entry.label}]"
    name, year = re.search(NAME, entry.text), YEAR.search(entry.text)
    return f"{name.group() if name else entry.text[:20]}{f' ({year.group()})' if year else ''}"


# Ocenia odsyłacz przy zapożyczeniu z pliku source i opisuje go słowami. Liczą się też zdania sąsiednie. Stan ok oznacza właściwy odsyłacz, other prowadzi do innej pozycji, unlisted dotyczy pliku spoza bibliografii, a missing to brak odsyłacza.
def citation_state(document, cited, links, first, last, source):
    around = range(max(0, first - 1), min(len(cited), last + 2))
    nearby = list({id(entry): entry for index in around for entry in cited[index]}.values())
    names, entry = ", ".join(name_of(item) for item in nearby), links.get(source)
    if entry and any(item is entry for item in nearby):
        return "ok", f"jest odsyłacz {name_of(entry)}"
    if entry and nearby:
        return "other", f"odsyłacz prowadzi do {names}, a to źródło to {name_of(entry)}"
    if nearby or has_citation(document.sentences, first, last):
        return "unlisted", f"jest odsyłacz{' ' + names if names else ''}, ale program nie znalazł tego pliku w bibliografii"
    return "missing", f"brak odsyłacza, a to źródło to {name_of(entry)}" if entry else "brak odsyłacza, a pliku nie ma w bibliografii"


# Zwroty, po których czytelnik oczekuje źródła. Każdy ma nazwę, którą pokazuje raport.
CLAIMS = [
    ("powołanie na badania", re.compile(r"\b(?:badania|badacze|naukowcy|eksperci|autorzy|literatura|statystyki|raporty?|sondaże?)\s+(?:\w+\s+){0,2}(?:pokazuj|wskazuj|dowodz|potwierdz|wykaz|podaj|twierdz|sugeruj|podkreśl|zauważ|określa)\w*|\bwiele badań\b|\b(?:udowodniono|szacuje się|uważa się|jak wiadomo|powszechnie (?:znan|uznawan|uważan)\w+)", re.I)),
    ("ogólne twierdzenie", re.compile(r"\b(?:najpopularniejsz|najczęściej (?:używan|stosowan|wybieran|spotykan)|najpowszechniejsz|najbardziej (?:popularn|znan|rozpowszechnion))\w*|\b(?:większość|wiele|coraz więcej) (?:firm|osób|ludzi|organizacji|autorów|krajów|użytkowników|przedsiębiorstw|instytucji)\b|\bw ostatnich (?:latach|dekadach)\b|\bod (?:wielu )?lat\b", re.I)),
    ("dane z zewnątrz", re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:%|proc\.|procent|mln|mld|milion|miliard)\w*\s+(?:\w+\s+){0,3}(?:firm|osób|ludzi|ludności|polaków|użytkowników|ankietowanych|przypadków|kosztów|rynku|gospodarstw|mieszkańców|pacjentów|uczniów|studentów)\b|\bw (?:19|20)\d\d r(?:\.|oku)[^.]{0,80}\b(?:wprowadz|powsta|wyda|opracowa|zaproponowa|uchwalon|wynalaz|opublikowa)\w+", re.I)),
    ("definicja", re.compile(r"\((?:z )?ang\.[^)]{4,60}\)\s*(?:to|jest to|oznacza)\s+[^\W\d_]{3,}|\bdefiniuje się jako\b", re.I)),
]
OWN_WORK = re.compile(r"\b(?:niniejsz\w+|w tej pracy|mojej pracy|w pracy (?:przedstaw|opis|zastos|wykorzyst)\w*|przeprowadzon\w+ (?:badan|test|eksperyment)\w*|zaimplementowa\w*|na rysunku|w tabeli|rysunek \d|tabela \d|rozdzia\w+)\b", re.I)


# Szuka zdań z takim zwrotem, przy których nie ma żadnego odsyłacza, także w sąsiednich zdaniach. Pomija zdania o własnej pracy autora.
def find_claims(document, cited):
    sentences, found = document.sentences, []
    for number, sentence in enumerate(sentences):
        if OWN_WORK.search(sentence.text) or len(sentence.text.split()) < 6:
            continue
        around = range(max(0, number - 1), min(len(sentences), number + 2))
        if any(cited[index] or sentences[index].note or has_citation(sentences, index, index) for index in around):
            continue
        for name, pattern in CLAIMS:
            if pattern.search(sentence.text):
                found.append((name, sentence))
                break
    return found
