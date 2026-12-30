# Układa dane do części raportu „Co zobaczy promotor”: PRP na trzy sposoby, wyniki z baz oraz długie i nierozpoznane wyrazy. Kolejność części jest taka jak w wydruku JSA. Liczy tylko na zebranych źródłach, więc nie zastępuje raportu JSA.

import re
from pathlib import Path

from simplemma import is_known

from jsa.bibliography import citation_state
from jsa.similarity import FUNCTION_WORDS, PHRASE_LENGTHS, lemma
from jsa.spelling import is_polish

SOURCES = Path(__file__).resolve().parent.parent / "sources"
BASES = {"bibliography": "Teksty z bibliografii", "wikipedia": "Artykuły Wikipedii", "topic": "Otwarte prace na ten sam temat"}
ADDED = "Pliki dodane ręcznie"
LONG_WORD = 20
# Najmniejsza część wspólnych słów i najmniejszy stosunek długości, przy których zdanie bliskie źródłu jest lekką parafrazą. Bez tych progów wynik rósłby też od zdań, które mają tylko ten sam temat.
SHARED = 0.45
SAME_LENGTH = 0.8
# Najmniej, mediana i najwięcej w 33 pracach ludzi sprzed ChatGPT: procent nierozpoznanych wyrazów i liczba długich wyrazów na 1000 słów.
PEOPLE = {"unknown": (0.8, 1.9, 4.8), "long": (0, 0.2, 1.3)}


# Sprawdza, czy zdanie powtarza zdanie źródła z kilkoma innymi słowami: ma podobną długość i dość wspólnych słów znaczących. Porównuje formy podstawowe.
def is_light_paraphrase(text, source):
    shorter, longer = sorted(len(sentence.split()) for sentence in (text, source))
    first, second = ({lemma(word.lower()) for word in re.findall(r"[^\W\d_]{3,}", sentence)} - FUNCTION_WORDS for sentence in (text, source))
    return shorter >= SAME_LENGTH * longer and 2 * len(first & second) / max(1, len(first) + len(second)) >= SHARED


# Zwraca cztery wartości PRP dla podanych fraz. Fraza to zbiór pozycji słów, a pozycje ze skipped nie liczą się do wyniku.
def percents(phrases, total, skipped=()):
    return [100 * len(set().union(*(phrase for phrase in phrases if len(phrase) >= length)).difference(*skipped)) / max(1, total) for length in PHRASE_LENGTHS]


# Liczy PRP na trzy sposoby: dla wspólnych fraz, bez poprawnych cytatów i razem z lekkimi parafrazami. Poprawny cytat to fraza w cudzysłowie z odsyłaczem do właściwego źródła. Lekka parafraza liczy się jak fraza o długości całego zdania.
def prp_rows(results):
    sentences, total = results.document.sentences, len(results.words)
    phrases = [passage.positions for passage in results.passages]
    quotes = [passage.positions for passage in results.passages if passage.quoted and citation_state(results.document, results.cited, results.links, passage.first, passage.last, passage.source)[0] == "ok"]
    close = {match.sentence: set() for match in results.matches if is_light_paraphrase(sentences[match.sentence].text, match.source_text)}
    for position, word in enumerate(results.words):
        if word.sentence in close:
            close[word.sentence].add(position)
    return {"phrases": percents(phrases, total), "unquoted": percents(phrases, total, quotes), "paraphrased": percents([*phrases, *close.values()], total), "quotes": len(quotes), "close": len(close)}


# Dzieli źródła na bazy i liczy wyniki każdej z nich. Bazą jest podfolder folderu sources, a plik spoza znanych podfolderów to źródło dodane ręcznie.
def base_rows(results):
    folders = {path.name: path.relative_to(SOURCES).parts[0] for path in SOURCES.rglob("*") if path.is_file()}
    groups = {name: set() for name in (*BASES.values(), ADDED)}
    for source in results.sources:
        groups[BASES.get(folders.get(source.name), ADDED)].add(source.name)
    rows = []
    for name, files in groups.items():
        phrases = [passage.positions for passage in results.passages if passage.source in files]
        rows.append({"name": name, "files": len(files), "prp": percents(phrases, len(results.words)), "longest": max(map(len, phrases), default=0)})
    return rows


# Sprawdza wyraz w słowniku polskim i angielskim. Uznaje też przymiotnik złożony z dwóch, na przykład „wejściowowyjściowy”, bo łącznik z końca wiersza znika przy odczycie pliku.
def is_word(word):
    small = word.lower()
    if len(word) < 3 or is_polish(word) or is_polish(small) or is_known(small, lang="en"):
        return True
    return any(small[place - 1] == "o" and is_polish(small[:place - 1] + "y") and is_polish(small[place:]) for place in range(5, len(small) - 4))


# Szuka wyrazów, które JSA pokazuje w analizie tekstu: nierozpoznanych i bardzo długich. Na liście zostają tylko długie wyrazy spoza słownika.
def word_rows(document):
    known, places, total, unknown = {}, {}, 0, 0
    for sentence in document.sentences:
        for word in re.findall(r"[^\W\d_]+", sentence.text):
            if word not in known:
                known[word] = is_word(word)
            total += 1
            unknown += not known[word]
            if len(word) >= LONG_WORD:
                places.setdefault(word, []).append(sentence.page)
    return {
        "unknown": 100 * unknown / max(1, total), "often": 1000 * sum(map(len, places.values())) / max(1, total), "people": PEOPLE,
        "long": [(word, sorted(set(pages))) for word, pages in places.items() if not known[word]]}


def describe_printout(results):
    polish = sum(fragment.language == "pl" for fragment in results.document.fragments)
    return {"language": "polski" if 2 * polish >= len(results.document.fragments) else "angielski", "prp": prp_rows(results), "bases": base_rows(results), **word_rows(results.document)}
