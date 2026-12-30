# Pobiera artykuły z polskiej i angielskiej Wikipedii do folderu źródeł, bo JSA też porównuje prace z Wikipedią. Wysyła tylko podane tytuły albo najczęstsze terminy z pracy. Zdań z pracy nie wysyła i nie szuka w reszcie internetu.

import json
import math
import re
import urllib.parse
from collections import Counter

from simplemma import is_known

from jsa.bibliography import title_of
from jsa.library import Unavailable, fetch
from jsa.similarity import FUNCTION_WORDS, lemma
from jsa.spelling import load_common

MIN_COUNT = 3
TERMS = 12


def ask(language, **parameters):
    query = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "redirects": 1, **parameters})
    data, _ = fetch(f"https://{language}.wikipedia.org/w/api.php?{query}")
    return json.loads(data).get("query", {}).get("pages", [])


# Zbiera grupy dwóch i trzech sąsiednich słów znaczących z liczbą użyć i najczęstszą formą.
def word_groups(texts, normal):
    counts, forms = Counter(), {}
    for text in texts:
        for part in re.split(r"[^\w\s-]", text):
            words = re.findall(r"[^\W\d_]{2,}", part)
            for size in (2, 3):
                for start in range(len(words) - size + 1):
                    group = tuple(normal(word.lower()) for word in words[start:start + size])
                    if all(item not in FUNCTION_WORDS and len(item) > 2 for item in group):
                        counts[group] += 1
                        forms.setdefault(group, Counter())[" ".join(words[start:start + size]).lower()] += 1
    return counts, forms


def is_english(title):
    words = re.findall(r"[^\W\d_]{3,}", title.lower())
    return sum(is_known(word, lang="en") for word in words) > sum(is_known(word, lang="pl") for word in words)


# Wybiera terminy pracy: częste grupy słów, które w zwykłych tekstach są rzadkie. Angielskie terminy bierze z tytułów w bibliografii.
def find_terms(document, entries):
    common = load_common()
    texts = [sentence.text for fragment in document.fragments if fragment.language == "pl" and not fragment.small for sentence in fragment.sentences]
    titles = [title for title in map(title_of, entries) if is_english(title)]
    terms = []
    for language, sources, normal, least in (("pl", texts, lemma, MIN_COUNT), ("en", titles, str, 2)):
        counts, forms = word_groups(sources, normal)
        weight = {group: count * sum(math.log(2 + common.get(item, len(common))) for item in group) for group, count in counts.items() if count >= least}
        terms += [(language, forms[group].most_common(1)[0][0], group) for group in sorted(weight, key=lambda item: -weight[item])[:TERMS]]
    return terms


# Szuka artykułów dla terminów. Przyjmuje tylko tytuł, który ma z terminem wspólne słowo, bo wyszukiwarka dla nieznanego terminu zwraca przypadkowe artykuły.
def find_titles(terms):
    titles = []
    for language, term, group in terms:
        try:
            pages = ask(language, generator="search", gsrsearch=term, gsrlimit=2, prop="langlinks", lllang="en")
        except Unavailable as error:
            print(f"Wikipedia nie odpowiedziała na termin {term}: {error}")
            continue
        for page in pages:
            words = {lemma(word.lower()) if language == "pl" else word.lower() for word in re.findall(r"[^\W\d_]{3,}", page["title"])}
            if words & set(group):
                titles += [f"{language}:{page['title']}", *(f"en:{link['title']}" for link in page.get("langlinks", []) if language == "pl")]
    return list(dict.fromkeys(titles))


# Dwie litery i dwukropek przed tytułem wybierają język, na przykład en:Anomaly detection. Bez nich program pyta polską Wikipedię.
def save_articles(titles, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for entry in titles:
        language, title = re.match(r"(?:(pl|en):)?(.+)", entry).groups()
        language = language or "pl"
        try:
            page = ask(language, prop="extracts", explaintext=1, titles=title)[0]
        except (Unavailable, IndexError) as error:
            print(f"Nie pobrano: {entry} ({error})")
            continue
        if not page.get("extract"):
            print(f"Brak artykułu: {entry}")
            continue
        target = folder / (re.sub(r"[^\w -]", "", f"{language} {page['title']}") + ".txt")
        paragraphs = [line for line in page["extract"].splitlines() if line.strip() and not line.startswith("==")]
        target.write_text("\n\n".join([page["title"], *paragraphs]), encoding="utf-8")
        print(f"Zapisano: {target.name}")
