# Liczy statystykę tekstu, taką jak objętość, długość zdań i różnorodność słów, i zestawia ją z innymi pracami. Nie ocenia, czy wartość jest dobra: pokazuje tylko, jak piszą inni.

import re

from jsa.predictability import diversity, scorable

PAGE_CHARS = 1800
SHEET_CHARS = 40000
LONG_SENTENCE = 35
NAMES = {
    "words": "Słowa w tekście głównym",
    "sentence": "Średnia długość zdania, słowa",
    "long": f"Zdania dłuższe niż {LONG_SENTENCE} słów, procent",
    "diversity": "Różne słowa wśród 80 znaczących, procent",
    "citations": "Zdania z odsyłaczem, procent",
    "entries": "Pozycje w bibliografii",
    "captions": "Podpisy rysunków, tabel i listingów",
}


def text_numbers(document, cited, entries):
    sentences = [sentence for fragment in document.fragments if not fragment.small for sentence in fragment.sentences]
    lengths = [len(re.findall(r"\w+", sentence.text)) for sentence in sentences]
    varied = [value for value in (diversity(fragment.text) for fragment in scorable(document)) if value is not None]
    return {
        "words": sum(lengths),
        "sentence": sum(lengths) / max(1, len(lengths)),
        "long": 100 * sum(length > LONG_SENTENCE for length in lengths) / max(1, len(lengths)),
        "diversity": 100 * sum(varied) / len(varied) if varied else None,
        "citations": 100 * sum(map(bool, cited)) / max(1, len(cited)),
        "entries": len(entries),
        "captions": len(document.layout.captions),
    }


# Podaje objętość w miarach, których wymagają uczelnie i wydawnictwa: znaki ze spacjami, strony po 1800 znaków i arkusze po 40 tysięcy znaków.
def volume(document):
    characters = sum(len(sentence.text) + 1 for sentence in document.sentences)
    return {"characters": characters, "pages": characters / PAGE_CHARS, "sheets": characters / SHEET_CHARS}
