# Składa wyniki w jeden plik HTML, który otwiera się bez internetu na komputerze i telefonie. Nie liczy wskaźników: zestawia je z punktem odniesienia, układa listę zadań, mapę pracy z legendą i uwagi na marginesie oraz zapisuje wynik w historii.

import base64
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import Path
from statistics import mean, median, quantiles

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import seaborn as sns
from jinja2 import Environment, FileSystemLoader

from jsa.bibliography import citation_state, name_of
from jsa.extract import Document
from jsa.history import remember
from jsa.language import find_mistakes
from jsa.library import key_of
from jsa.predictability import BASELINE, STRICT_LIMIT, share_flagged, share_interval, share_low_perplexity, share_suspected
from jsa.printout import describe_printout
from jsa.proofread import find_slips
from jsa.similarity import PHRASE_LENGTHS, merge_sources, prp
from jsa.volume import NAMES, text_numbers, volume
from jsa.watermark import scenarios

HERE = Path(__file__).resolve().parent
LONG = 10
MIN_FOR_SHARE = 20
MOST_PREDICTABLE = 5
MOST_UNUSUAL = 5
MAP_LINES = 26
LOOSE_PAGE = 1800
MAX_FILE_MB = 60
JSA_FORMATS = {".txt", ".pdf", ".doc", ".docx", ".odt", ".rtf"}
STATES = {"none": "bez oceny", "ok": "bez uwag", "look": "do przejrzenia", "fix": "do poprawy"}
INDICATORS = {"rhythm": "rytm zdań", "wording": "dobór słów", "diversity": "różnorodność słownictwa", "discrepancy": "Fast-DetectGPT"}
COLORS = {"Prace sprzed ChatGPT": "#8f8788", "Twoje starsze teksty": "#00896a", "Ta praca": "#4f1524", "Ta praca po poprawkach": "#a8576b"}
AI_COLOR = "#ea6a12"
# Granice to udziały, których nie przekracza 95% prac ludzi. Największa wartość zależałaby od jednej nietypowej pracy.
PEOPLE_LIMIT, PEOPLE_STRICT_LIMIT, PERPLEXITY_LIMIT = (quantiles(BASELINE["theses"][key], n=20, method="inclusive")[-1] for key in ("shares", "strict", "low_perplexity"))
# Legenda oznaczeń na mapie i w tekście: klucz, nazwa i znaczenie.
MARKS = {
    "copied": ("fraza ze źródła", "Co najmniej 5 tych samych słów z rzędu."),
    "near": ("zdanie bliskie źródłu", "To samo znaczenie, także w innym języku."),
    "fix": ("do korekty", "Literówka, przecinek, powtórzenie albo pusty odsyłacz."),
    "ai": ("podobne do tekstu z AI", "Pasek z lewej: fragment ma 95 lub więcej w skali AI."),
    "predictable": ("niska perplexity", "Jasny pasek z lewej: tę miarę stosuje JSA."),
    "odd": ("inny styl", "Pasek z prawej: fragment brzmi inaczej niż reszta pracy."),
}
# Poziomy porównania stylu: nazwa i to, na co poziom reaguje. Wynik łączny stoi pierwszy.
STYLE_LEVELS = {
    "total": ("Razem", "średnia z poziomów, decyduje o oznaczeniu"),
    "characters4": ("4 znaki", "końcówki i krótkie słowa"),
    "characters6": ("6 znaków", "całe słowa, więc także temat"),
    "pairs": ("2 słowa", "pary kolejnych słów, czyli zwroty"),
    "habits": ("Nawyki", "słowa takie jak „oraz” i „jednak”, interpunkcja"),
}


# Zbiera wyniki wszystkich modułów dla jednej pracy. Pole corrected_scores to ocena AI tekstu z poprawionymi literówkami i przecinkami.
@dataclass
class Results:
    document: Document
    megabytes: float
    sources: list
    unreadable: list
    versions: list
    words: list
    passages: list
    repeats: list
    matches: list
    supports: list
    runs: list
    entries: list
    cited: list
    missing: dict
    links: dict
    claims: list
    catalog: dict
    scores: dict
    corrected_scores: dict
    own_scores: list
    styles: dict
    findings: list
    unfinished: list
    slips: list
    remarks: list
    acronyms: list
    names: list
    figures: list
    orphans: dict
    spelling: tuple


# Rysuje udział fragmentów podobnych do AI. Mała kropka to jedna praca, duża to ta praca albo grupa tekstów z AI. Szary pas obejmuje 95% prac ludzi, a linia to przedział ufności tej pracy.
def comparison_chart(facts, low, high, own_shares):
    people, own = [100 * value for value in BASELINE["theses"]["shares"]], [100 * value for value in own_shares]
    single = {"Ta praca": 100 * facts["share"], "Ta praca po poprawkach": 100 * facts["share_after"], **{f"Teksty AI: {group['name']}": 100 * group["share"] for group in BASELINE["ai"]}}
    order = ["Prace sprzed ChatGPT", *["Twoje starsze teksty"] * bool(own), *single]
    sns.set_theme(style="white", rc={"font.size": 11, "svg.fonttype": "none", "font.family": "sans-serif"})
    figure, axes = plt.subplots(figsize=(7.2, 0.52 * len(order) + 0.7))
    axes.axvspan(0, 100 * PEOPLE_LIMIT, color="#f1eded", linewidth=0)
    axes.plot([100 * low, 100 * high], [order.index("Ta praca")] * 2, color=COLORS["Ta praca"], linewidth=4, alpha=0.3, solid_capstyle="round")
    sns.swarmplot(x=people + own, y=[order[0]] * len(people) + [order[1]] * len(own), order=order, hue=[order[0]] * len(people) + [order[1]] * len(own), palette=COLORS, size=4, legend=False, ax=axes)
    sns.stripplot(x=list(single.values()), y=list(single), order=order, hue=list(single), palette={name: COLORS.get(name, AI_COLOR) for name in single}, size=11, jitter=False, edgecolor="white", linewidth=1, legend=False, ax=axes)
    for name, value in single.items():
        axes.annotate(f"{value:.0f}%", (value, order.index(name)), xytext=(0, 8), textcoords="offset points", ha="center", color="#1f1a1b", fontweight="bold")
    axes.set(xlim=(-3, 103), xlabel="Fragmenty podobne do tekstu z AI", ylabel="")
    axes.xaxis.set_major_locator(plt.MultipleLocator(25))
    axes.xaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    axes.grid(axis="x", color="#ddd6d7", linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(axis="x", colors="#655d5f", length=0)
    axes.tick_params(axis="y", colors="#1f1a1b", length=0)
    axes.xaxis.label.set_color("#655d5f")
    sns.despine(ax=axes, left=True, bottom=True)
    buffer = io.StringIO()
    figure.savefig(buffer, format="svg", bbox_inches="tight", transparent=True)
    plt.close(figure)
    svg = buffer.getvalue()
    return svg[svg.index("<svg"):]


# Podaje miejsca do poprawy w zdaniu: błędy językowe, powtórzone słowa, niedokończone miejsca i literówki ze słownika fixes.
def places_to_fix(text, fixes):
    places = find_mistakes(text) + find_slips(text)
    places += [(match.start(), match.end(), "Literówka", fixes[match.group().lower()]) for match in re.finditer(r"[^\W\d_]{4,}", text) if match.group().lower() in fixes]
    return sorted(places)


# Dzieli zdanie na kawałki, żeby szablon mógł zaznaczyć słowa skopiowane ze źródła i miejsca do poprawy.
def mark_sentence(sentence, words, copied, places):
    ranges = []
    for position, word in words:
        if position in copied:
            if ranges and position == ranges[-1][2] + 1:
                ranges[-1][1:] = [word.end, position]
            else:
                ranges.append([word.start, word.end, position])
    cuts = sorted({0, len(sentence.text), *(edge for start, end, *_ in [*ranges, *places] for edge in (start, end))})
    pieces = []
    for start, end in zip(cuts, cuts[1:]):
        hint = next((f"{name}: {hint}" for first, last, name, hint in places if first <= start < last), "")
        pieces.append({"text": sentence.text[start:end], "copied": any(first <= start < last for first, last, _ in ranges), "hint": hint})
    return pieces


# Opisuje frazy wspólne ze źródłami. Fraza od 10 słów potrzebuje właściwego odsyłacza i cudzysłowu.
def describe_passages(results, kept):
    rows = []
    for passage in kept:
        state, text = citation_state(results.document, results.cited, results.links, passage.first, passage.last, passage.source)
        quote_missing = passage.length >= LONG and not passage.quoted
        rows.append({"passage": passage, "state": state, "text": text, "quote_missing": quote_missing, "problem": state in ("missing", "other") or quote_missing})
    return rows


# Opisuje zdania bliskie źródłu i akapity, które idą za źródłem zdanie po zdaniu. Oba rodzaje mają te same pola.
def describe_close(results):
    sentences = results.document.sentences

    def row(numbers, item, note):
        state, text = citation_state(results.document, results.cited, results.links, numbers[0], numbers[-1], item.source)
        return {"numbers": numbers, "text": " ".join(sentences[number].text for number in numbers), "page": sentences[numbers[0]].page, "item": item, "note": note, "state": state, "citation": text, "problem": state in ("missing", "other")}

    matches = [row([match.sentence], match, f"Podobieństwo {match.score:.2f}".replace(".", ",")) for match in results.matches]
    return matches, [row(run.sentences, run, f"{plural(len(run.sentences), 'zdanie', 'zdania', 'zdań')} w kolejności źródła") for run in results.runs]


# Zestawia źródła, z którymi praca ma najwięcej wspólnego: słowa we wspólnych frazach i liczba bliskich zdań.
def rank_sources(results):
    positions, close = {}, Counter(match.source for match in results.matches)
    for passage in results.passages:
        positions.setdefault(passage.source, set()).update(passage.positions)
    names = sorted(set(positions) | set(close), key=lambda name: (-len(positions.get(name, ())), -close[name]))
    return [{"name": name, "words": len(positions.get(name, ())), "close": close[name], "entry": name_of(results.links[name]) if name in results.links else ""} for name in names[:10]]


# Liczy wyniki osobno dla każdego rozdziału w kolejności z pracy.
def chapter_rows(results, kept):
    sentences = results.document.sentences
    rows = {}

    def row(name):
        return rows.setdefault(name or "Bez rozdziału", {"words": 0, "shared": set(), "close": 0, "scored": 0, "flagged": 0, "sentences": 0, "cited": 0})

    for sentence, found in zip(sentences, results.cited):
        entry = row(sentence.chapter)
        entry["sentences"] += 1
        entry["cited"] += bool(found)
    for word in results.words:
        row(sentences[word.sentence].chapter)["words"] += 1
    for passage in kept:
        row(sentences[passage.first].chapter)["shared"] |= passage.positions
    for match in results.matches:
        row(sentences[match.sentence].chapter)["close"] += 1
    for fragment in results.document.fragments:
        if fragment.number in results.scores:
            entry = row(fragment.chapter)
            entry["scored"] += 1
            entry["flagged"] += results.scores[fragment.number].flagged
    return rows


# Łączy pozycję bibliografii z uwagami o formie, stanem z katalogu i plikiem źródła.
def entry_rows(results):
    rows = []
    for entry in results.entries:
        status = results.catalog.get(key_of(entry), {})
        serious = [status["note"]] if status.get("status") in ("mismatch", "missing") else []
        serious += [status["address"]] if status.get("address") else []
        rows.append({"entry": entry, "name": name_of(entry), "serious": serious, "catalog": status.get("note", "") if status.get("status") == "found" else "", "problem": bool(serious or entry.remarks)})
    return rows


def noun(count, one, few, many):
    return one if count == 1 else few if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else many


def plural(count, *forms):
    return f"{count} {noun(count, *forms)}"


# Wylicza po przecinku tylko to, czego jest więcej niż zero.
def listed(*items):
    return ", ".join(plural(count, *forms) for count, *forms in items if count)


# Układa zadania: najpierw to, co na pewno trzeba poprawić (fix), potem miejsca do przejrzenia (look). Każde zadanie to stan, odnośnik do sekcji i tekst.
def next_steps(results, facts):
    steps = []
    if not results.sources:
        steps.append(("fix", "frazy", "Dodaj źródła, bo bez nich program nie szuka zapożyczeń. Uruchom polecenie sources albo skopiuj pliki do folderu sources."))
    if facts["unrelated"]:
        steps.append(("fix", "frazy", "Zbierz źródła tej pracy, bo w folderze sources nie ma żadnej pozycji z jej bibliografii. Uruchom polecenie sources albo skopiuj pliki. Bez nich niski wynik podobieństwa nic nie znaczy."))
    if results.document.layout.repaired:
        steps.append(("fix", "znaki", "Popraw polskie litery w PDF. Dodaj na początku preambuły \\usepackage{cmap}, a po nim \\usepackage[T1]{fontenc}, i skompiluj pracę jeszcze raz. JSA też pobiera tekst z tego pliku."))
    if facts["phrases"]:
        steps.append(("fix", "frazy", f"Popraw {plural(facts['phrases'], 'frazę', 'frazy', 'fraz')} od {LONG} słów. Dodaj właściwy odsyłacz i cudzysłów albo napisz własnymi słowami."))
    if facts["runs"]:
        steps.append(("look", "zdania", f"Przeczytaj {plural(facts['runs'], 'akapit, który idzie', 'akapity, które idą', 'akapitów, które idą')} za źródłem zdanie po zdaniu. Dodaj odsyłacz i ułóż treść według własnego planu."))
    if facts["close"]:
        steps.append(("look", "zdania", f"Porównaj ze źródłem {plural(facts['close'], 'zdanie', 'zdania', 'zdań')} bez właściwego odsyłacza. Dodaj odsyłacz tam, gdzie myśl jest cudza."))
    if facts["unfinished"]:
        steps.append(("fix", "korekta", f"Uzupełnij {plural(facts['unfinished'], 'niedokończone miejsce', 'niedokończone miejsca', 'niedokończonych miejsc')}, na przykład puste odsyłacze."))
    if results.missing:
        steps.append(("fix", "bibliografia", f"Dopisz do bibliografii pozycje, do których prowadzą odsyłacze: {', '.join(f'[{label}]' for label in list(results.missing)[:8])}."))
    if facts["serious"]:
        steps.append(("fix", "bibliografia", f"Sprawdź {plural(facts['serious'], 'pozycję', 'pozycje', 'pozycji')} bibliografii, bo numer DOI albo adres jest błędny."))
    if facts["characters"]:
        steps.append(("look", "znaki", "Sprawdź w pliku miejsca z tabeli znaków. JSA może pokazać je jako manipulację."))
    if results.megabytes > MAX_FILE_MB:
        steps.append(("fix", "znaki", f"Zmniejsz plik poniżej {MAX_FILE_MB} MB, na przykład przez kompresję obrazów."))
    if len(results.scores) >= MIN_FOR_SHARE and facts["share"] > PEOPLE_LIMIT:
        steps.append(("look", "ai", "Przeczytaj fragmenty podobne do tekstu z AI. Ich udział jest wyższy niż w 95% prac sprzed ChatGPT. Zachowaj wersje robocze i historię zmian, bo pokazują, jak powstał tekst."))
    if facts["corrections"]:
        steps.append(("look", "korekta", f"Przejrzyj {plural(facts['corrections'], 'miejsce', 'miejsca', 'miejsc')} do korekty, czyli literówki, przecinki i typowe błędy."))
    if facts["claims"]:
        steps.append(("look", "bibliografia", f"Sprawdź, czy {plural(facts['claims'], 'zdanie potrzebuje', 'zdania potrzebują', 'zdań potrzebuje')} źródła. Recenzent zapyta, skąd pochodzi ta informacja."))
    if facts["uncited"]:
        steps.append(("look", "bibliografia", f"Dodaj odsyłacze do {plural(facts['uncited'], 'pozycji', 'pozycji', 'pozycji')} bibliografii albo usuń je ze spisu."))
    return sorted(steps, key=lambda step: step[0] != "fix")


def percent(value, digits=0):
    return f"{100 * value:.{digits}f}%".replace(".", ",")


# Buduje wiersze tabeli wyniku. Stan ok, look albo fix decyduje o oznaczeniu, a none to sama informacja.
def summary_rows(results, facts, before):
    groups = [group["share"] for group in BASELINE["ai"]]
    scored = len(results.scores)

    def row(name, link, key, value, state, reference, show=str):
        earlier = before.get(key) if before else None
        return {"key": key, "name": name, "link": link, "value": value, "before": "" if earlier is None else show(earlier), "state": state, "reference": reference}

    def points(value):
        return f"{value:.1f}%".replace(".", ",")

    def share_row(name, key, highest, reference):
        state = "none" if scored < MIN_FOR_SHARE else "look" if facts[key] > highest else "ok"
        return row(name, "ai", key, percent(facts[key]) if scored else "brak", state, reference, percent)

    rows = [
        row("PRP, frazy od 10 słów", "frazy", "prp10", points(facts["prp10"]), "look" if facts["prp10"] else "ok", "0% między pracami na różne tematy", points),
        row("Frazy od 10 słów do poprawy", "frazy", "phrases", str(facts["phrases"]), "fix" if facts["phrases"] else "ok", "Bez właściwego odsyłacza albo bez cudzysłowu"),
        row("Akapity ułożone jak w źródle", "zdania", "runs", str(facts["runs"]), "look" if facts["runs"] else "ok", "Mniej więcej jeden fałszywy alarm na dziewięć prac"),
        row("Zdania bliskie źródłom bez odsyłacza", "zdania", "close", f"{facts['close']} z {len(results.matches)}", "look" if facts["close"] else "ok", "Liczą się też źródła angielskie"),
        share_row("Fragmenty podobne do tekstu z AI", "share", PEOPLE_LIMIT, f"Najwyżej {percent(PEOPLE_LIMIT)} w 95% prac ludzi, od {percent(min(groups))} do {percent(max(groups))} w tekstach z AI"),
        share_row(f"Fragmenty od {STRICT_LIMIT} w skali AI, próg rygorystyczny", "strict", PEOPLE_STRICT_LIMIT, f"Średnio {percent(mean(BASELINE['theses']['strict']))} w pracach ludzi, w 95% z nich najwyżej {percent(PEOPLE_STRICT_LIMIT)}"),
        share_row("Fragmenty podobne do tekstu z AI po poprawkach", "share_after", PEOPLE_LIMIT, "Po poprawieniu literówek i przecinków z tego raportu"),
        share_row("Fragmenty z niską perplexity, czyli miarą z JSA", "perplexity", PERPLEXITY_LIMIT, f"Najwyżej {percent(PERPLEXITY_LIMIT)} w 95% prac ludzi"),
        row("Fragmenty w innym stylu", "styl", "style", str(facts["style"]) if results.styles else "brak", "none" if not results.styles else "look" if facts["style"] else "ok", "W pracach ludzi około 3%, najczęściej początek pracy i wykazy"),
    ]
    if not results.sources:
        for item in rows[:4]:
            item.update(value="brak źródeł", state="none", before="")
    if facts["unrelated"]:
        rows[0].update(state="fix", reference="Żadne źródło nie pochodzi z bibliografii tej pracy")
    state = "fix" if facts["serious"] or results.missing else "look" if facts["bibliography"] else "ok"
    rows.append(row("Pozycje bibliografii z uwagami", "bibliografia", "bibliography", f"{facts['bibliography']} z {len(results.entries)}" if results.entries else "brak", state if results.entries else "none", "Brak odsyłacza, zły DOI, brak daty dostępu"))
    return rows + [
        row("Zdania, które mogą potrzebować źródła", "bibliografia", "claims", str(facts["claims"]), "look" if facts["claims"] else "ok", "Od 0 do 12 w pracach ludzi"),
        row("Niedokończone miejsca", "korekta", "unfinished", str(facts["unfinished"]), "fix" if facts["unfinished"] else "ok", "Puste odsyłacze i notatki robocze"),
        row("Literówki, przecinki i typowe błędy", "korekta", "corrections", str(facts["corrections"]), "look" if facts["corrections"] else "ok", "Mniej więcej co dziesiąta literówka to fałszywy alarm"),
        row("Podejrzane znaki", "znaki", "characters", str(facts["characters"]), "look" if facts["characters"] else "ok", "Rodzaje miejsc, które JSA może uznać za manipulację"),
        row("Polskie litery w pliku", "znaki", "repaired", "uszkodzone" if results.document.layout.repaired else "poprawne", "fix" if results.document.layout.repaired else "ok", f"Naprawione przed analizą: {results.document.layout.repaired}", lambda value: "uszkodzone" if value else "poprawne"),
    ]


# Podaje najgorszy stan w każdej sekcji raportu.
def section_states(rows):
    order = list(STATES)
    return {link: max((row["state"] for row in rows if row["link"] == link), key=order.index) for link in dict.fromkeys(row["link"] for row in rows)}


# Wybiera cztery najważniejsze wyniki na początek raportu. Opis pod wynikiem mówi, skąd wziął się jego stan.
def headline(results, rows, states, facts):
    values = {row["key"]: row["value"] for row in rows}
    borrowed = max(states["frazy"], states["zdania"], key=list(STATES).index)
    checks = listed((facts["phrases"], "fraza", "frazy", "fraz"), (facts["runs"], "akapit", "akapity", "akapitów"), (facts["close"], "zdanie bez odsyłacza", "zdania bez odsyłacza", "zdań bez odsyłacza"))
    entries = listed((facts["uncited"], "pozycja bez odsyłacza w tekście", "pozycje bez odsyłacza w tekście", "pozycji bez odsyłacza w tekście"), (facts["bibliography"] - facts["uncited"], "pozycja z inną uwagą", "pozycje z inną uwagą", "pozycji z inną uwagą"), (facts["claims"], "zdanie bez źródła", "zdania bez źródła", "zdań bez źródła"))
    commas = sum(place.name == "Brak przecinka" for place in results.remarks)
    places = listed((facts["unfinished"], "niedokończone miejsce", "niedokończone miejsca", "niedokończonych miejsc"), (facts["typos"], "literówka", "literówki", "literówek"), (commas, "przecinek", "przecinki", "przecinków"), (facts["corrections"] - facts["typos"] - commas, "inna uwaga", "inne uwagi", "innych uwag"))
    return [
        {"name": "Wspólne ze źródłami", "value": values["prp10"], "link": "frazy" if facts["phrases"] or not checks else "zdania", "state": borrowed, "note": "Program nie miał z czym porównać pracy." if borrowed == "none" else "Program porównał tylko źródła spoza bibliografii tej pracy." if facts["unrelated"] else "Udział słów w frazach od 10 słów." + (f" Do sprawdzenia: {checks}." if checks else "")},
        {"name": "Podobne do tekstu z AI", "value": values["share"], "link": "ai", "state": states["ai"], "note": f"Udział fragmentów. W 95% prac ludzi najwyżej {percent(PEOPLE_LIMIT)}." + (f" W wariancie rygorystycznym {percent(facts['strict'])}." if results.scores else "") + (f" Ocena wymaga {MIN_FOR_SHARE} fragmentów, a praca ma {len(results.scores)}." if len(results.scores) < MIN_FOR_SHARE else "")},
        {"name": "Bibliografia", "value": values["bibliography"], "link": "bibliografia", "state": states["bibliografia"], "note": f"{entries or 'Pozycje bez uwag'}." if results.entries else "Program nie znalazł spisu pozycji."},
        {"name": "Korekta", "value": str(facts["unfinished"] + facts["corrections"]), "link": "korekta", "state": states["korekta"], "note": f"{places or 'Brak miejsc do poprawy'}."},
    ]


# Zbiera uwagi na margines: skąd pochodzi fraza albo zdanie. Kluczem jest numer zdania.
def margin_notes(passages, close):
    notes = defaultdict(list)
    for row in passages:
        passage = row["passage"]
        notes[passage.first].append({"kind": "copied", "text": f"{passage.length} {noun(passage.length, 'słowo', 'słowa', 'słów')} jak w źródle", "source": passage.source, "page": passage.page, "state": row["state"], "citation": row["text"]})
    for row in close:
        item = row["item"]
        notes[row["numbers"][0]].append({"kind": "near", "text": row["note"], "source": item.source, "page": item.source_page, "state": row["state"], "citation": row["citation"]})
    return notes


# Układa cały tekst z oznaczeniami fraz, bliskich zdań, fragmentów podobnych do AI, innego stylu i miejsc do poprawy.
def fragment_rows(results, kept, passages, close):
    copied = set().union(*(passage.positions for passage in kept)) if kept else set()
    near = {number for row in close for number in row["numbers"]}
    fixes, sources = {typo.word: typo.suggestion for typo in results.spelling[0]}, margin_notes(passages, close)
    by_sentence = {}
    for position, word in enumerate(results.words):
        by_sentence.setdefault(word.sentence, []).append((position, word))
    rows, number = [], 0
    for fragment in results.document.fragments:
        sentences, notes = [], []
        for sentence in fragment.sentences:
            places = places_to_fix(sentence.text, fixes) if fragment.language == "pl" and not fragment.small else []
            sentences.append({"pieces": mark_sentence(sentence, by_sentence.get(number, []), copied, places), "near": number in near, "fixes": len(places), "page": sentence.page, "chapter": sentence.chapter})
            notes += sources.get(number, []) + [{"kind": "fix", "text": sentence.text[start:end], "hint": hint} for start, end, _, hint in places]
            number += 1
        score, style = results.scores.get(fragment.number), results.styles.get(fragment.number)
        row = {
            "fragment": fragment, "sentences": sentences, "notes": notes, "score": score, "style": style,
            "copied": any(piece["copied"] for sentence in sentences for piece in sentence["pieces"]), "near": any(sentence["near"] for sentence in sentences), "fix": any(sentence["fixes"] for sentence in sentences),
            "ai": bool(score and score.flagged), "predictable": bool(score and score.low_perplexity), "odd": bool(style and style["total"] > 1)}
        rows.append({**row, "marked": any(row[key] for key in MARKS)})
    return rows


# Układa mapę pracy: strony pogrupowane w rozdziały. Zdanie zajmuje na stronie tyle miejsca, ile ma znaków, więc oznaczenie leży mniej więcej tam, gdzie w pliku. Plik bez numerów stron dostaje strony po 1800 znaków. Mapa pomija strony bez tekstu głównego.
def page_map(fragments):
    sheets, position = {}, 0
    for row in fragments:
        sides = [key for key in ("ai", "predictable", "odd") if row[key] and not (key == "predictable" and row["ai"])]
        for sentence in row["sentences"]:
            sheet = sheets.setdefault(sentence["page"] or position // LOOSE_PAGE + 1, {"chapter": sentence["chapter"], "first": row["fragment"].number, "strips": [], "count": Counter()})
            strips = [("fix" if piece["hint"] else "copied" if piece["copied"] else "near" if sentence["near"] else "plain", len(piece["text"]), sides) for piece in sentence["pieces"]]
            count = Counter({"copied": int(any(kind == "copied" for kind, *_ in strips)), "near": int(sentence["near"]), "fix": sentence["fixes"], **dict.fromkeys(sides, 1)})
            if count.total():
                sheet.setdefault("marked", row["fragment"].number)
            sheet["count"] += count
            sheet["strips"] += [*strips, ("", 1, sides)]
            position += sum(size for _, size, _ in strips) + 1
    width = max((sum(size for _, size, _ in sheet["strips"]) for sheet in sheets.values()), default=0) // MAP_LINES + 1
    pages = [{"number": number, "link": sheet.get("marked", sheet["first"]), "chapter": sheet["chapter"], "count": sheet["count"], "paths": draw_sheet(sheet["strips"], max(60, width))} for number, sheet in sorted(sheets.items())]
    return [(re.sub(r"^Rozdział (?=\d)", "", name.capitalize() if name.isupper() else name), list(group)) for name, group in groupby(pages, key=lambda page: page["chapter"])]


# Zamienia tekst strony na ścieżki SVG: poziome kreski to tekst, a pionowe na brzegach to oceny całego fragmentu. Strona ma 100 jednostek szerokości, a wiersz 6 jednostek wysokości.
def draw_sheet(strips, width):
    paths, sides, place = defaultdict(str), defaultdict(set), 0
    for kind, size, marks in strips:
        while size > 0:
            line, column = divmod(place, width)
            part = min(size, width - column)
            if kind:
                paths[kind] += f"M{100 * column / width:.1f} {6 * line}h{100 * part / width:.1f}"
            for mark in marks:
                sides[mark].add(line)
            place, size = place + part, size - part
    for mark, lines in sides.items():
        paths[mark] = "".join(f"M{109 if mark == 'odd' else -9} {6 * line - 3}v6" for line in sorted(lines))
    return paths


# Zestawia legendę: znak, nazwa, znaczenie i liczba stron, na których znak występuje.
def legend_rows(map_parts):
    return [{"key": key, "name": name, "meaning": meaning, "pages": sum(page["count"][key] > 0 for _, pages in map_parts for page in pages)} for key, (name, meaning) in MARKS.items()]


# Zestawia fragmenty o najniższej perplexity z ich wynikiem po poprawkach, bo takie fragmenty JSA wskaże najpierw.
def most_predictable(results):
    ordered = sorted((fragment for fragment in results.document.fragments if fragment.number in results.scores), key=lambda fragment: results.scores[fragment.number].perplexity)
    return [{"fragment": fragment, "score": results.scores[fragment.number], "after": results.corrected_scores[fragment.number]} for fragment in ordered[:MOST_PREDICTABLE]]


# Zestawia fragmenty, które najbardziej odstają stylem: wszystkie oznaczone, a zawsze co najmniej kilka pierwszych.
def most_unusual(fragments):
    ordered = sorted((row for row in fragments if row["style"]), key=lambda row: -row["style"]["total"])
    return ordered[:max(MOST_UNUSUAL, sum(row["odd"] for row in ordered))]


def write_report(path, results):
    document = results.document
    kept = merge_sources(results.passages)
    passages, entries = describe_passages(results, kept), entry_rows(results)
    matches, runs = describe_close(results)
    typos, unknown = results.spelling
    shares = prp(results.words, results.passages)
    facts = {
        "words": len(results.words), "prp10": shares[10]["percent"], "prp5": shares[5]["percent"],
        "phrases": sum(row["problem"] for row in passages if row["passage"].length >= LONG), "close": sum(row["problem"] for row in matches), "runs": len(runs),
        "share": share_flagged(results.scores), "strict": share_suspected(results.scores), "share_after": share_flagged(results.corrected_scores), "perplexity": share_low_perplexity(results.scores), "perplexity_after": share_low_perplexity(results.corrected_scores),
        "unrelated": bool(results.sources and results.entries and not results.links),
        "style": sum(levels["total"] > 1 for levels in results.styles.values()),
        "bibliography": sum(row["problem"] for row in entries), "serious": sum(bool(row["serious"]) for row in entries), "uncited": sum(not entry.cited for entry in results.entries), "claims": len(results.claims),
        "unfinished": len(results.unfinished), "typos": len(typos), "corrections": len(typos) + len(results.remarks) + len(results.slips),
        "characters": sum(finding.count > 0 and not finding.minor for finding in results.findings), "repaired": document.layout.repaired}
    earlier, change = remember(document, facts)
    before = earlier[-1] if earlier else None
    own_shares = [share_flagged(scores) for scores in results.own_scores]
    lengths = Counter()
    for fragment in document.fragments:
        lengths[fragment.language] += len(fragment.text)
    low, high = share_interval(facts["share"], len(results.scores))
    fragments, summary = fragment_rows(results, kept, passages, matches + runs), summary_rows(results, facts, before)
    state_of, map_parts = section_states(summary), page_map(fragments)

    environment = Environment(loader=FileSystemLoader(HERE), autoescape=True, trim_blocks=True, lstrip_blocks=True)
    environment.filters["percent"] = percent
    environment.filters["number"] = lambda value, digits=1: f"{value:,.{digits}f}".replace(",", "\u00a0").replace(".", ",").replace("-", "\u2212")
    environment.globals["plural"] = plural
    html = environment.get_template("report.html").render(
        name=document.name, title=re.sub(r"[_\s]+", " ", Path(document.name).stem), created=datetime.now().strftime("%d.%m.%Y, %H:%M"), font=base64.b64encode((HERE / "poltawski.woff2").read_bytes()).decode(), results=results, facts=facts, change=change, before=before, history=(earlier + [{"time": "teraz", **facts}])[-10:],
        states=STATES, section_states=state_of, headline=headline(results, summary, state_of, facts), map_parts=map_parts, legend=legend_rows(map_parts), numbered=any(sentence.page for sentence in document.sentences), steps=next_steps(results, facts), summary=summary, prp=shares, phrase_lengths=PHRASE_LENGTHS, longest=max((passage.length for passage in kept), default=0), passages=passages, matches=matches, runs=runs, ranking=rank_sources(results), chapters=chapter_rows(results, kept),
        entries=entries, checked=any(results.catalog.get(key_of(entry), {}).get("status", "error") != "error" for entry in results.entries), any_cited=any(entry.cited for entry in results.entries), sentences=document.sentences, fragments=fragments, scored=len(results.scores), low=low, high=high, min_for_share=MIN_FOR_SHARE, own_shares=own_shares, baseline=BASELINE, indicators=INDICATORS, thesis_median=median(BASELINE["theses"]["shares"]), people_limit=PEOPLE_LIMIT, foreign=lengths["en"] / lengths.total(),
        chart=comparison_chart(facts, low, high, own_shares) if results.scores else "", suspected=sorted((row for row in fragments if row["score"] and row["score"].suspected), key=lambda row: -row["score"].rank), strict_limit=STRICT_LIMIT, strict_mean=mean(BASELINE["theses"]["strict"]), watermark=scenarios(document), predictable=most_predictable(results), style_levels=STYLE_LEVELS, unusual=most_unusual(fragments), typos=typos, unknown=unknown, volume=volume(document), text=text_numbers(document, results.cited, results.entries), text_names=NAMES, long=LONG,
        printout=describe_printout(results), max_file=MAX_FILE_MB, accepted=Path(document.name).suffix.lower() in JSA_FORMATS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
