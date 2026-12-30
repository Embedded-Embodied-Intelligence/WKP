# Uruchamia wewnętrzną kontrolę plagiatową pracy dyplomowej: start robi wszystko po kolei, setup pobiera modele, sources zbiera teksty do porównania, wikipedia dodaje wybrane artykuły, a run tworzy raport HTML. Polecenie run działa bez internetu. Program nie łączy się z JSA i nie zna jego progów.

import argparse
import hashlib
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources"
# Foldery robocze, których nie ma w repo. Program tworzy brakujące na początku każdego uruchomienia.
FOLDERS = [ROOT / name for name in ("sources", "own_texts", "reports", "cache", "models")]


def read_thesis(path):
    from jsa.extract import UnreadableDocument, read_document
    if not path.is_file():
        sys.exit(f"Brak pliku: {path}")
    try:
        return read_document(path)
    except UnreadableDocument as error:
        sys.exit(f"Nie można sprawdzić pracy. {error}")


# Czyta wszystkie pliki z folderów razem z podfolderami, a identyczne kopie tylko raz. Pliki, których nie da się odczytać, trafiają na osobną listę do raportu.
def read_folders(folders):
    from jsa import progress
    from jsa.extract import SUPPORTED, UnreadableDocument, read_document
    documents, unreadable, seen = [], [], set()
    for path in sorted({item for folder in folders for item in folder.resolve().rglob("*") if item.suffix.lower() in SUPPORTED and not item.name.startswith("~$")}):
        digest = hashlib.sha256(path.read_bytes()).digest()
        if digest in seen:
            continue
        seen.add(digest)
        try:
            documents.append(read_document(path))
        except UnreadableDocument as error:
            progress.note(f"Pominięto {path.name}: {error}", progress.WARN)
            unreadable.append(path.name)
    return documents, unreadable


# Oddziela źródła od starszych wersji tej samej pracy, czyli plików, które mają większość jej zdań. Bez tego starsza wersja dałaby prawie 100% podobieństwa.
def split_versions(thesis, documents):
    sentences = {sentence.text for sentence in thesis.sentences}
    versions = [document for document in documents if len(sentences & {sentence.text for sentence in document.sentences}) > 0.6 * len(sentences)]
    return [document for document in documents if document not in versions], [document.name for document in versions]


def collect(arguments):
    from jsa import bibliography, library, wikipedia
    thesis = read_thesis(arguments.thesis)
    entries = bibliography.read_entries(thesis.layout)
    print(f"Pozycje w bibliografii: {len(entries)}. Program wysyła tylko dane z bibliografii i najczęstsze terminy, a nie zdania z pracy.")
    bibliography.link_sources(entries, read_folders([arguments.sources, SOURCES])[0])
    if not library.collect(entries, SOURCES / "bibliography"):
        print("Katalogi nie odpowiadają. Sprawdź internet i uruchom to polecenie jeszcze raz.")
        return
    terms = wikipedia.find_terms(thesis, entries)
    print("Artykuły Wikipedii na temat pracy.")
    wikipedia.save_articles(wikipedia.find_titles(terms), SOURCES / "wikipedia")
    print("Otwarte prace po polsku na ten sam temat.")
    library.collect_topic(terms, SOURCES / "topic")
    print("Gotowe. Źródła leżą w folderze sources.")


def run(arguments):
    from jsa import progress
    with progress.waiting("Uruchamianie bibliotek"):
        from jsa import bibliography, characters, language, library, model, predictability, proofread, report, semantic, similarity, spelling, style
    if not model.is_ready():
        sys.exit("Brak modeli. Uruchom najpierw: python check.py setup")
    with progress.waiting("Czytanie pracy i źródeł"):
        thesis = read_thesis(arguments.thesis)
        documents, unreadable = read_folders([arguments.sources, SOURCES])
        sources, versions = split_versions(thesis, documents)
        own, _ = read_folders([arguments.own])
    for name in versions:
        progress.note(f"Pominięto {name}: ma ponad 60% tych samych zdań, więc to wersja tej pracy.", progress.WARN)
    if not sources:
        progress.note("Brak źródeł, więc raport nie pokaże podobieństw. Dodaj pliki do folderu sources albo pobierz źródła.", progress.WARN)

    with progress.waiting("Szukanie wspólnych fraz"):
        entries = bibliography.read_entries(thesis.layout)
        cited, missing = bibliography.link_citations(thesis, entries)
        links = bibliography.link_sources(entries, sources)
        bibliography.check_form(entries)
        words, passages = similarity.find_passages(thesis, sources)
    copied = {words[position].sentence for passage in passages if passage.length >= 10 for position in passage.positions}
    files = {}
    for name, entry in links.items():
        for number, found in enumerate(cited):
            if any(item is entry for item in found):
                files.setdefault(number, {})[name] = bibliography.name_of(entry)
    matches, supports, runs = semantic.compare(thesis, sources, copied, files)
    with progress.waiting("Korekta tekstu"):
        typos, unknown = spelling.check_spelling(thesis)
        remarks = language.check_document(thesis) + language.wrong_percentages(thesis)
    scores = predictability.score_document(thesis, "Ocena tekstu AI")
    corrected_scores = predictability.score_document(language.corrected_document(thesis, typos), "Ocena po poprawkach")
    own_scores = [predictability.score_document(document, "Twoje starsze teksty") for document in own]

    name = re.sub(r"[^\w-]", "_", arguments.thesis.stem)
    target = ROOT / "reports" / f"{name}_{datetime.now():%Y-%m-%d_%H%M%S}.html"
    with progress.waiting("Raport"):
        report.write_report(target, report.Results(
            document=thesis, megabytes=arguments.thesis.stat().st_size / 1e6, sources=sources, unreadable=unreadable, versions=versions, words=words, passages=passages, repeats=similarity.find_repeats(thesis, words),
            matches=matches, supports=supports, runs=runs, entries=entries, cited=cited, missing=missing, links=links, claims=bibliography.find_claims(thesis, cited), catalog=library.load_status(),
            scores=scores, corrected_scores=corrected_scores, own_scores=[item for item in own_scores if item], styles=style.style_levels(thesis),
            findings=characters.inspect(arguments.thesis, thesis), unfinished=proofread.find_unfinished(thesis), slips=proofread.find_repeated_words(thesis) + proofread.find_open_quotes(thesis),
            remarks=remarks, acronyms=language.unexplained_acronyms(thesis), names=language.mixed_names(thesis),
            figures=proofread.check_figures(thesis), orphans=proofread.find_orphans(thesis), spelling=(typos, unknown)))
    print()
    progress.note(f"Raport jest gotowy. Plik: {target.relative_to(ROOT)}", progress.GOOD)


# Przeprowadza całe sprawdzenie po kolei. Na zwykłym Pythonie najpierw instaluje biblioteki, a potem uruchamia się jeszcze raz w środowisku .venv. Pyta o plik, gdy nikt go nie podał. Plik przeciągnięty do okna ma ścieżkę w cudzysłowie.
def start(arguments):
    from jsa import install, progress
    if sys.prefix == sys.base_prefix:
        lines = ["Program działa na tym komputerze i nie wysyła zdań z pracy."]
        if not install.PYTHON.exists():
            lines.append("Pierwszy start pobiera ponad 1 GB bibliotek i modeli. To może potrwać kilkanaście minut.")
        progress.header(lines)
        if not install.is_installed():
            install.install()
        sys.exit(subprocess.run([install.PYTHON, __file__, *sys.argv[1:]]).returncode)
    with progress.waiting("Uruchamianie programu"):
        from jsa import model
    if not model.is_ready():
        model.setup()
    if arguments.thesis == Path():
        arguments.thesis = None
    while not arguments.thesis or not arguments.thesis.is_file():
        if arguments.thesis:
            progress.note(f"Nie ma takiego pliku: {arguments.thesis}", progress.BAD)
        arguments.thesis = Path(progress.ask("Którą pracę sprawdzić?", "Przeciągnij plik do tego okna i naciśnij Enter:").strip("&'\" "))
    progress.note(f"Praca: {arguments.thesis.name}")
    if progress.ask("Zebrać źródła z internetu? Zrób to raz dla każdej pracy i po każdej zmianie bibliografii.", "Wpisz t albo n:").lower() == "t":
        collect(arguments)
        print()
    run(arguments)


def main():
    parser = argparse.ArgumentParser(description="Wewnętrzna kontrola plagiatowa pracy dyplomowej")
    commands = parser.add_subparsers(dest="command", required=True)
    everything = commands.add_parser("start", help="zrób wszystko po kolei")
    commands.add_parser("setup", help="pobierz modele, raz")
    material = commands.add_parser("sources", help="pobierz teksty z bibliografii i artykuły Wikipedii na temat pracy")
    articles = commands.add_parser("wikipedia", help="pobierz wybrane artykuły Wikipedii")
    articles.add_argument("titles", nargs="+")
    check = commands.add_parser("run", help="sprawdź pracę i zapisz raport")
    for command in (everything, material, check):
        command.add_argument("thesis", type=Path, nargs="?" if command is everything else None)
        command.add_argument("--sources", type=Path, default=SOURCES, help="dodatkowy folder ze źródłami, program tylko go czyta")
        command.add_argument("--own", type=Path, default=ROOT / "own_texts", help="folder z twoimi starszymi tekstami bez AI")
    arguments = parser.parse_args()
    for folder in FOLDERS:
        folder.mkdir(exist_ok=True)

    if arguments.command == "setup":
        from jsa.model import setup
        setup()
    elif arguments.command == "wikipedia":
        from jsa.wikipedia import save_articles
        save_articles(arguments.titles, SOURCES / "wikipedia")
    else:
        {"start": start, "sources": collect, "run": run}[arguments.command](arguments)


if __name__ == "__main__":
    try:
        main()
    except ImportError as error:
        if "DLL" not in str(error):
            raise
        sys.exit("Windows nie ma bibliotek, których potrzebuje PyTorch. Zainstaluj https://aka.ms/vc14/vc_redist.x64.exe i uruchom program jeszcze raz.")
