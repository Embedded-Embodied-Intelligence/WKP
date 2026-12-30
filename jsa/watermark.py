# Liczy, co zobaczyłby detektor znaku wodnego, gdyby część pracy napisał model Claude, ChatGPT albo Gemini. Samego znaku nie szuka, bo do tego trzeba tajnego klucza firmy. Zakłada wariant rygorystyczny: tekst wklejony bez zmian i najlepszy wynik, który podało OpenAI. Tekst poprawiony, krótki albo pełen wzorów detektor wykrywa rzadziej.

from math import sqrt
from statistics import NormalDist

NORMAL = NormalDist()
# Mediana dla 33 polskich prac w słowniku o200k, którego używa ChatGPT.
TOKEN_CHARS = 3.4
FALSE_ALARM = 0.01
THRESHOLD = NORMAL.inv_cdf(1 - FALSE_ALARM)
# Siła znaku w jednym tokenie. OpenAI podało, że detektor wykrywa 80% tekstów po 200 tokenów.
STRENGTH = (NORMAL.inv_cdf(0.80) + THRESHOLD) / sqrt(200)
PASTED = (1, 2, 3, 5, 10)


# Podaje szansę wykrycia tekstu, w którym model napisał podaną część. Wzór pochodzi z publikacji o metodzie textGrain: sygnał rośnie z pierwiastkiem długości, a tekst człowieka go osłabia.
def detection(characters, share=1):
    return NORMAL.cdf(STRENGTH * share * sqrt(characters / TOKEN_CHARS) - THRESHOLD)


# Zestawia, jak szanse zależą od liczby fragmentów z modelu, gdy detektor czyta całą pracę naraz (whole) albo każdy fragment osobno (parts). Pole mistake to szansa, że w pracy człowieka detektor wskaże fałszywie co najmniej jeden fragment.
def scenarios(document):
    characters, count = sum(len(fragment.text) for fragment in document.fragments), len(document.fragments)
    single = detection(characters / count)
    rows = [{"count": pasted, "share": pasted / count, "whole": detection(characters, pasted / count), "parts": 1 - (1 - single) ** pasted} for pasted in PASTED if pasted <= count]
    return {"rows": rows, "length": characters / count, "mistake": 1 - (1 - FALSE_ALARM) ** count}
