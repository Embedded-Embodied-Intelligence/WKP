# Sprawdza pozycje bibliografii w katalogach Crossref i DataCite i pobiera do źródeł wolno dostępne teksty z OpenAlex, z arXiv i spod adresów w pozycjach. Szuka też otwartych prac po polsku na ten sam temat. Wysyła tylko dane z bibliografii i terminy. Zdań z pracy nie wysyła i nie obchodzi płatnego dostępu.

import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from jsa.bibliography import ARXIV, URL, name_of, squeeze, title_of
from jsa.extract import html_layout
from jsa.similarity import lemma

AGENT = "home-jsa/3.0 (private thesis self-check)"
STATUS_FILE = Path(__file__).resolve().parent.parent / "cache" / "bibliography.json"
MAX_BYTES = 40_000_000
MIN_PAGE_WORDS = 150
SEARCHES = 8
WORKS = 3
PUBLISHERS = ("dl.acm.org", "springer.com", "ieee.org", "sciencedirect.com", "wiley.com", "tandfonline.com")


# Pole missing oznacza, że adresu nie ma, a silent, że serwer w ogóle nie odpowiedział, na przykład z braku internetu.
class Unavailable(Exception):
    """Adres nie istnieje, odmawia dostępu albo nie odpowiada."""

    def __init__(self, reason, missing=False, silent=False):
        super().__init__(reason)
        self.missing = missing
        self.silent = silent


def fetch(address):
    address = urllib.parse.quote(address, safe="%/:=&?~#+!$,;'@()*[]")
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": AGENT}), timeout=40) as response:
            return response.read(MAX_BYTES), response.headers.get_content_type()
    except urllib.error.HTTPError as error:
        raise Unavailable(f"kod {error.code}", error.code in (404, 410)) from error
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise Unavailable("brak odpowiedzi", silent=True) from error


def fetch_json(address):
    data, _ = fetch(address)
    try:
        return json.loads(data)
    except ValueError as error:
        raise Unavailable("odpowiedź nie jest w formacie JSON") from error


def from_crossref(item):
    issued = (item.get("issued", {}).get("date-parts") or [[None]])[0]
    return {"title": " ".join((item.get("title") or [])[:1] + (item.get("subtitle") or [])[:1]), "authors": [author.get("family", "") for author in item.get("author", [])], "doi": item["DOI"].lower(), "year": issued[0] if issued else None}


def from_datacite(item):
    attributes = item["attributes"]
    return {"title": attributes["titles"][0]["title"], "authors": [creator.get("familyName") or creator["name"] for creator in attributes["creators"]], "doi": attributes["doi"].lower(), "year": attributes.get("publicationYear")}


# Sprawdza, czy rekord z katalogu i pozycja opisują tę samą publikację. W pozycji musi być 70% tytułu, a przy krótkim tytule także nazwisko autora.
def same_work(record, entry):
    title, text = squeeze(record["title"]), squeeze(entry.text)
    pieces = [title[start:start + 8] for start in range(max(1, len(title) - 7))]
    covered = sum(piece in text for piece in pieces) / len(pieces)
    author = any(len(squeeze(name)) > 2 and squeeze(name) in text for name in record["authors"])
    return bool(title) and covered >= 0.7 and (len(title) >= 25 or author)


# Zwraca wynik sprawdzenia pozycji. Stan found to zgodny rekord, mismatch to DOI innej publikacji, missing to DOI, którego nie ma, a unknown to pozycja spoza Crossref, na przykład polska książka albo strona WWW.
def look_up(entry):
    if entry.doi:
        for address, read in ((f"https://api.crossref.org/works/{entry.doi}", lambda data: from_crossref(data["message"])), (f"https://api.datacite.org/dois/{entry.doi}", lambda data: from_datacite(data["data"]))):
            try:
                record = read(fetch_json(address))
            except Unavailable as error:
                if error.missing:
                    continue
                return {"status": "error", "note": f"katalog jest niedostępny ({error})"}
            if same_work(record, entry):
                return {"status": "found", "note": "zgodna z katalogiem", **record}
            return {"status": "mismatch", "note": f"DOI prowadzi do innej publikacji: {record['title']}", **record}
        return {"status": "missing", "note": "tego numeru DOI nie ma w Crossref ani DataCite"}
    if entry.url:
        return {"status": "unknown", "note": "strona WWW"}
    query = urllib.parse.urlencode({"query.bibliographic": URL.sub(" ", entry.text)[:400], "rows": 3, "select": "DOI,title,subtitle,author,issued"})
    try:
        records = [from_crossref(item) for item in fetch_json(f"https://api.crossref.org/works?{query}")["message"]["items"]]
    except Unavailable as error:
        return {"status": "error", "note": f"katalog jest niedostępny ({error})"}
    for record in records:
        if same_work(record, entry):
            return {"status": "found", "note": f"jest w Crossref, DOI {record['doi']}", **record}
    return {"status": "unknown", "note": "nie ma jej w Crossref"}


# Podaje adresy, spod których warto pobrać tekst, oraz abstrakt. Repozytoria stoją przed wydawcami, bo wydawcy często blokują programy.
def find_copies(entry, record):
    addresses, abstract = [], ""
    preprint = ARXIV.search(entry.text)
    if preprint:
        addresses.append(f"https://arxiv.org/pdf/{preprint[1]}")
    doi = entry.doi or record.get("doi")
    if doi:
        try:
            work = fetch_json(f"https://api.openalex.org/works/doi:{doi}?select=title,locations,abstract_inverted_index")
        except Unavailable as error:
            print(f"  OpenAlex nie podał kopii ({error})")
            work = {}
        links = [place["pdf_url"] for place in work.get("locations") or [] if place.get("pdf_url")]
        addresses += sorted(links, key=lambda link: any(name in link for name in PUBLISHERS))
        places = {position: word for word, positions in (work.get("abstract_inverted_index") or {}).items() for position in positions}
        abstract = " ".join(places[position] for position in sorted(places))
    if entry.url and "doi.org/" not in entry.url:
        addresses.append(entry.url if entry.url.startswith("http") else f"https://{entry.url}")
    return list(dict.fromkeys(addresses)), abstract


def file_name(entry, suffix):
    title = re.sub(r"[^\w -]", "", title_of(entry))[:90].strip()
    return re.sub(r"\s+", " ", f"{entry.label} {title}".strip()) + suffix


# Pobiera pierwszy adres, który daje PDF albo stronę z tekstem. Gdy żaden nie działa, zapisuje abstrakt. Zwraca nazwę pliku, uwagę o nieistniejącym adresie z pozycji oraz informację, czy serwery odpowiedziały. Odmowa dostępu nie jest błędem pozycji, bo wydawcy często blokują programy.
def save_copy(entry, record, folder):
    addresses, abstract = find_copies(entry, record)
    problem, answered = "", True
    for address in addresses:
        try:
            data, kind = fetch(address)
        except Unavailable as error:
            answered = answered and not error.silent
            if error.missing and entry.url and address.endswith(entry.url):
                problem = f"adres nie działa ({error})"
            continue
        if data.startswith(b"%PDF"):
            target = folder / file_name(entry, ".pdf")
            target.write_bytes(data)
            return target.name, problem, True
        if "html" in kind:
            layout = html_layout(data.decode("utf-8", errors="replace"))
            paragraphs = [paragraph.text for paragraph in layout.paragraphs]
            if len(" ".join(paragraphs).split()) >= MIN_PAGE_WORDS:
                target = folder / file_name(entry, ".txt")
                target.write_text("\n\n".join([layout.title, *paragraphs]), encoding="utf-8")
                return target.name, problem, True
    if abstract:
        target = folder / file_name(entry, " abstrakt.txt")
        target.write_text(f"{record.get('title') or title_of(entry)}\n\n{abstract}", encoding="utf-8")
        return target.name, problem, True
    return "", problem, answered


def key_of(entry):
    return hashlib.sha256(squeeze(entry.text).encode("utf-8")).hexdigest()


def load_status():
    return json.loads(STATUS_FILE.read_text(encoding="utf-8")) if STATUS_FILE.exists() else {}


# Sprawdza każdą nową pozycję i pobiera teksty tych, które nie mają jeszcze pliku w źródłach. Stan zapisuje po każdej pozycji, więc przerwane zbieranie można powtórzyć. Ponownie pyta tylko o pozycje, przy których serwer nie odpowiedział. Zwraca False, gdy trzy pozycje z rzędu nie dostały odpowiedzi.
def collect(entries, folder):
    folder.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.parent.mkdir(exist_ok=True)
    status, failures = load_status(), 0
    for number, entry in enumerate(entries, start=1):
        key = key_of(entry)
        if status.get(key, {}).get("status", "error") != "error":
            continue
        print(f"{number} z {len(entries)}: {name_of(entry)} {title_of(entry)[:70]}")
        result = look_up(entry)
        saved, problem, answered = ("", "", True) if entry.source or result["status"] == "mismatch" else save_copy(entry, result, folder)
        if not answered:
            result = {"status": "error", "note": "serwer nie odpowiedział, program spróbuje przy następnym uruchomieniu"}
        status[key] = {**result, "file": saved, "address": problem}
        STATUS_FILE.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
        outcome = f"zapisano {'tylko abstrakt' if saved.endswith('abstrakt.txt') else 'plik'}: {saved}" if saved else f"plik już jest: {entry.source}" if entry.source else "brak wolno dostępnego tekstu"
        print(f"  {result['note']}, {outcome}{', ' + problem if problem else ''}")
        failures = failures + 1 if result["status"] == "error" else 0
        if failures == 3:
            return False
        time.sleep(0.3)
    return True


# Szuka w OpenAlex otwartych prac po polsku na temat pracy i pobiera ich PDF-y, bo podobne teksty JSA ma w swoich bazach. Przyjmuje tylko tytuł, który ma z terminem wspólne słowo, bo dla rzadkiego terminu katalog zwraca przypadkowe prace.
def collect_topic(terms, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for term, group in [(term, group) for language, term, group in terms if language == "pl"][:SEARCHES]:
        query = urllib.parse.urlencode({"filter": f"title_and_abstract.search:{term},is_oa:true,language:pl", "per_page": WORKS, "select": "title,best_oa_location"})
        try:
            works = fetch_json(f"https://api.openalex.org/works?{query}")["results"]
        except Unavailable as error:
            print(f"OpenAlex nie odpowiedział na termin {term}: {error}")
            return
        for work in works:
            title = work["title"] or ""
            address = (work.get("best_oa_location") or {}).get("pdf_url")
            target = folder / (re.sub(r"\s+", " ", re.sub(r"[^\w -]", "", title))[:100].strip() + ".pdf")
            if not address or target.exists() or not {lemma(word) for word in re.findall(r"[^\W\d_]{3,}", title.lower())} & set(group):
                continue
            try:
                data, _ = fetch(address)
            except Unavailable as error:
                print(f"Nie pobrano: {title[:80]} ({error})")
                continue
            if data.startswith(b"%PDF"):
                target.write_bytes(data)
                print(f"Zapisano: {target.name}")
