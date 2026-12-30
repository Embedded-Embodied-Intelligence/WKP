# Porównuje styl każdego fragmentu ze stylem reszty pracy na czterech poziomach. Trzy z nich to n-gramy, które stosuje też JSA: 4 znaki, 6 znaków i 2 słowa. Czwarty to nawyki, czyli słowa funkcyjne i interpunkcja, które najmniej zależą od tematu. O oznaczeniu decyduje średnia, bo poziomy reagują na co innego: 6 znaków najmocniej na inny temat, a 2 słowa i nawyki na inny sposób pisania. Program wskazuje różnicę stylu, a nie jej powód. Brak wskazań niczego nie dowodzi.

import math
import re
from collections import Counter
from functools import partial

import numpy as np

from jsa.extract import MIN_FRAGMENT_CHARS, guess_language

HABITS = 60
MIN_FRAGMENTS = 12
FUNCTION_WORDS = set("i w z na się do jest że nie to dla przez jako który która które od po a oraz jak ale o za tym tego być są może można także również tylko więc jednak gdy co ich jego jej ten ta te został została zostały poprzez podczas ponieważ dlatego natomiast".split())


# Zostawia tylko polskie zdania fragmentu. Angielskie streszczenie albo cytat zmienia n-gramy, chociaż autor jest ten sam.
def polish_text(fragment):
    return " ".join(sentence.text for sentence in fragment.sentences if guess_language(sentence.text) == "pl")


# N-gramy to ciągi kolejnych znaków albo słów. Cyfry zamieniają się na zera, żeby same liczby nie zmieniały wyniku.
def characters(text, size):
    text = re.sub(r"\d", "0", re.sub(r"\s+", " ", text.lower()))
    return Counter(text[start:start + size] for start in range(len(text) - size + 1))


def word_pairs(text):
    words = re.findall(r"[^\W_]+", re.sub(r"\d", "0", text.lower()))
    return Counter(zip(words, words[1:]))


def habits(text):
    return Counter(item for item in re.findall(r"[^\W\d_]+|[,.;:()„”\"–-]", text.lower()) if item in FUNCTION_WORDS or not item.isalnum())


# Liczy odległość każdego fragmentu od reszty pracy: 1 minus cosinus kąta między ich n-gramami. Wagą n-gramu jest pierwiastek z jego udziału, bo inaczej o wyniku decydowałyby n-gramy, które ma każdy tekst. Wektor fragmentu ma wtedy długość 1.
def gram_distances(counts):
    weights = [{gram: math.sqrt(count / counter.total()) for gram, count in counter.items()} for counter in counts]
    whole = Counter()
    for weight in weights:
        whole.update(weight)
    length = sum(value ** 2 for value in whole.values())
    shared = np.array([sum(value * whole[gram] for gram, value in weight.items()) for weight in weights])
    return 1 - (shared - 1) / np.sqrt(length - 2 * shared + 1)


# Liczy, jak bardzo udziały słów funkcyjnych i znaków interpunkcyjnych we fragmencie różnią się od średniej w pracy.
def habit_distances(counts):
    common = [item for item, _ in sum(counts, Counter()).most_common(HABITS)]
    usage = np.array([[count[item] / max(1, count.total()) for item in common] for count in counts])
    return np.abs((usage - usage.mean(axis=0)) / (usage.std(axis=0) + 1e-9)).mean(axis=1)


# Wyraża odległości w odchyleniach MAD od mediany, żeby poziomy miały wspólną skalę.
def standardize(values):
    middle = np.median(values)
    return (values - middle) / (1.4826 * np.median(np.abs(values - middle)) + 1e-9)


# Poziomy: co liczyć, jak mierzyć odległość i jaka jest granica. Granicy nie przekracza 97% fragmentów w 33 pracach ludzi. TOTAL_LIMIT to taka sama granica dla średniej z poziomów.
LEVELS = {
    "characters4": (partial(characters, size=4), gram_distances, 2.25),
    "characters6": (partial(characters, size=6), gram_distances, 1.91),
    "pairs": (word_pairs, gram_distances, 1.70),
    "habits": (habits, habit_distances, 2.33),
}
TOTAL_LIMIT = 0.79


# Zwraca słownik: numer fragmentu, a w nim wynik każdego poziomu i wynik łączny total. Wynik 1 to granica. Pomija krótkie fragmenty, bo mają za mało słów, żeby pokazać styl.
def style_levels(document):
    texts = {fragment.number: polish_text(fragment) for fragment in document.fragments if fragment.language == "pl" and not fragment.small}
    texts = {number: text for number, text in texts.items() if len(text) >= MIN_FRAGMENT_CHARS}
    if len(texts) < MIN_FRAGMENTS:
        return {}
    levels = {name: standardize(distance([count(text) for text in texts.values()])) / limit for name, (count, distance, limit) in LEVELS.items()}
    levels["total"] = np.mean(list(levels.values()), axis=0) / TOTAL_LIMIT
    return {number: {name: float(values[place]) for name, values in levels.items()} for place, number in enumerate(texts)}
