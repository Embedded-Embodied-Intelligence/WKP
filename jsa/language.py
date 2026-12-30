# Szuka typowych błędów językowych w polskim tekście: brakujących przecinków, błędnych zwrotów, skrótów bez rozwinięcia, nazw zapisanych na dwa sposoby i źle zapisanych liczb. Działa na regułach, więc nie zastępuje korektora i nie rozumie sensu zdania.

import re
from collections import Counter
from dataclasses import replace

from simplemma import is_known

from jsa.proofread import cut_place
from jsa.spelling import is_polish

WHICH = "który|która|które|którego|której|któremu|którą|którym|których|którymi|którzy"
PREPOSITIONS = set("w we z ze na do od ode dla przez przy po pod nad przed za o u bez między pomiędzy wśród spośród dzięki według podczas wobec poprzez wokół obok oprócz mimo pomimo około względem zamiast poza spod znad sprzed".split())
PHRASES = (
    "za pomocą|na podstawie|w ramach|w wyniku|w trakcie|w przypadku|przy użyciu|przy pomocy|na temat|w stosunku do|w zależności od|pod względem|w skład|na rzecz|ze względu na|w celu|z wykorzystaniem|za pośrednictwem|w odniesieniu do|na skutek|w obrębie|w oparciu o|w czasie|w pobliżu|na przykładzie"
    "|zgodnie z|co do|wraz z|razem z|łącznie z|w związku z|w porównaniu z|w porównaniu do|w połączeniu z|niezależnie od|zależnie od|stosownie do|począwszy od|w przeciwieństwie do|w odróżnieniu od|na mocy|w myśl|w świetle|na bazie|w miejsce|w zakresie|z udziałem|pod wpływem|za sprawą|na czele z|na wzór|z powodu|w drodze|w toku"
    "|jeden z|jedna z|jedno z|jednym z|jedną z|każdy z|każda z|każde z|część z|większość z|wiele z|kilka z|żaden z|żadna z|żadne z|dwa z|dwie z|trzy z"
).split("|")
GENITIVE = {"którego", "której", "których"}
# W zdaniu „wartość, po przekroczeniu której” przecinek stoi już przed przyimkiem.
OPENED = re.compile(rf"[,(–—]\s*(?:{'|'.join(sorted(PREPOSITIONS))})(?:\s+\w+){{1,2}}$", re.I)
JOINERS = set("i oraz lub albo a ani czy bądź ale lecz że jak niż".split())
# Każdy spójnik ma słowa, po których przecinek stoi wcześniej albo wcale, na przykład „mimo że” i „nawet jeśli”.
CONJUNCTIONS = {
    "że": set("mimo pomimo dlatego tylko chyba jako zwłaszcza bardziej tyle tak szczególnie więc jedynie głównie przede".split()),
    "ponieważ": set("właśnie głównie tylko zwłaszcza między innymi".split()),
    "gdyż": set(),
    "aby": set("tak jedynie tylko jak".split()),
    "żeby": set("tak tylko jak chyba".split()),
    "jeśli": set("nawet tylko zwłaszcza szczególnie jedynie więc natomiast jednak zatem dopiero".split()),
    "jeżeli": set("nawet tylko zwłaszcza szczególnie jedynie więc natomiast jednak zatem dopiero".split()),
    "ale": set(),
    "lecz": set(),
    "czyli": set(),
}
COUNTABLE = "osób|użytkowników|pracowników|uczniów|studentów|pacjentów|klientów|respondentów|mieszkańców|plików|elementów|testów|zapytań|wierszy|kolumn|rekordów|zdarzeń|próbek|obiektów|warstw|neuronów|iteracji|kroków|błędów|urządzeń|parametrów|klas|metod|funkcji|zmiennych|procesów|wątków|serwerów|firm|przypadków|punktów|pytań|odpowiedzi|dni|godzin|stron|słów|zdań|prac|badań|wartości|operacji|połączeń|pakietów|zadań"
# Pary: wzorzec i poprawna forma. Wzorce łapią tylko połączenia, które w pracy dyplomowej są prawie zawsze błędne.
MISTAKES = [(re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.I), hint) for pattern, hint in (
    ("wogóle|w ogule", "w ogóle"), ("napewno", "na pewno"), ("narazie", "na razie"), ("conajmniej", "co najmniej"), ("conajwyżej", "co najwyżej"), ("poprostu", "po prostu"), ("odrazu", "od razu"),
    ("pozatym", "poza tym"), ("przedewszystkim|przede wszystkich", "przede wszystkim"), ("wkońcu", "w końcu"), ("niewiem", "nie wiem"), ("z poza", "spoza"), ("z pośród", "spośród"), ("z przed", "sprzed"),
    ("z pod(?= \\w)", "spod"), ("z nad", "znad"), ("po przez", "poprzez"), ("po nad", "ponad"), ("po mimo", "pomimo"), ("po między", "pomiędzy"), ("po za", "poza"), ("na prawdę", "naprawdę"), ("w śród", "wśród"),
    ("w skutek", "wskutek"), ("w obec", "wobec"), ("pod czas", "podczas"), ("w raz z", "wraz z"), ("w między czasie", "w międzyczasie"), ("spowrotem", "z powrotem"), ("z tąd", "stąd"), ("nie zależnie", "niezależnie"),
    ("nie możliw(?:e|y|a|ość)", "pisownia łączna: niemożliwe"), ("nie zbędn\\w+", "pisownia łączna: niezbędny"), ("co raz (?:bardziej|więcej|częściej|mniej|lepiej|większ\\w+|lepsz\\w+)", "coraz"), ("nie któr(?:e|zy|ych|ym)", "niektóre"),
    ("wziąść", "wziąć"), ("w?yłancz\\w+|włancz\\w+", "włączać, wyłączać"), ("przekonywując\\w+", "przekonujący"), ("w każdym bądź razie", "w każdym razie"), ("okres(?:ie|u|em)? czasu", "samo „okres” albo „czas”"),
    ("w miesiącu (?:styczniu|lutym|marcu|kwietniu|maju|czerwcu|lipcu|sierpniu|wrześniu|październiku|listopadzie|grudniu)", "bez słowa „miesiącu”"), ("(?:na dzień dzisiejszy|w dniu dzisiejszym|w chwili obecnej)", "obecnie albo dziś"),
    ("pełni(?:ą|ć|ł|ła|ło|ły)? (?:\\w+ )?rolę", "odgrywać rolę albo pełnić funkcję"), ("najbardziej optymaln\\w+|najoptymalniejsz\\w+", "samo „optymalny”"), ("kontynuow\\w+ dalej", "samo „kontynuować”"), ("odnośnie (?!do\\b)\\w+", "odnośnie do albo w sprawie"),
    ("półtorej (?:roku|miesiąca|tygodnia|dnia|metra)", "półtora"), (f"iloś(?:ć|ci|cią) (?:{COUNTABLE})", "liczba, gdy rzeczy da się policzyć"), ("tą (?!samą|\\w+ą\\b)\\w{3,}ę", "tę, bo to biernik"),
    ("te (?:narzędzie|zadanie|rozwiązanie|podejście|urządzenie|pytanie|badanie|zjawisko|miejsce|ustawienie|polecenie|zapytanie)", "to, bo rzeczownik jest nijaki"), ("ciężko (?:powiedzieć|stwierdzić|określić|ocenić)", "trudno"),
    ("w przeciągu \\w+", "w ciągu"), ("pod kontem", "pod kątem, gdy chodzi o punkt widzenia"), ("bynajmniej nie(?= tylko)", "sprawdź sens słowa bynajmniej"), ("tak na prawdę", "tak naprawdę"), ("mi się wydaje", "wydaje mi się"), ("orginaln\\w+", "oryginalny"), ("standart\\w*", "standard"))]
KNOWN_ACRONYMS = set("PDF HTTP HTTPS URL WWW USB CPU GPU RAM ROM API SQL HTML CSS JSON XML CSV IT AI UE USA UK WHO PKB VAT PIT CIT ZUS GUS NFZ DNA RNA GPS TV PC OS ID IP TCP UDP DNS SSH FTP LAN WAN LED LCD SMS MMS OK RP PRL ISBN ISSN DOI IEEE ACM PWN AGH UJ UW PW ISO PN EN PL DE UX UI IDE SDK NATO ONZ RODO KRS NIP CEO HR PR II III IV VI VII VIII IX XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI".split())


# Sprawdza, czy zwrot rządzi tą formą słowa „który”. Po „na” i „o” może stać biernik, po „z” narzędnik, a dopełniacz po każdym zwrocie. Dlatego „w czasie którego” to jeden zwrot, a w „uporządkowane w czasie, które” przecinek stoi przed „które”.
def governs(phrase, word):
    if word in GENITIVE:
        return True
    return word in ("który", "które", "którą") if phrase.endswith((" na", " o")) else phrase.endswith(" z") and word in ("którym", "którą", "którymi")


# Cofa się od słowa „który” przez przyimki i zwroty typu „za pomocą”, bo przecinek stoi przed całym zwrotem.
def phrase_start(text, place, word):
    before = text[:place].rstrip()
    for phrase in PHRASES:
        start = len(before) - len(phrase)
        if before.lower().endswith(phrase) and not before[max(0, start - 1):start].isalnum() and governs(phrase, word):
            return start
    last = re.search(r"(\w+)$", before)
    return last.start() if last and last[1].lower() in PREPOSITIONS else place


# Szuka spójników, przed którymi brakuje przecinka. Pomija początek zdania, znak przestankowy i spójnik łączny przed nimi. Zwraca początek i koniec miejsca, podpowiedź oraz pozycję brakującego przecinka.
def missing_commas(text):
    found = []
    for match in re.finditer(rf"(?<![\w-])({WHICH}|{'|'.join(CONJUNCTIONS)})(?![\w-])", text):
        word = match[1]
        place = match.start() if word in CONJUNCTIONS else phrase_start(text, match.start(), word)
        before = text[:place].rstrip()
        if word in GENITIVE and OPENED.search(before):
            continue
        previous = re.search(r"([\w.]+)$", before)
        if not previous or not re.search(r"[^\W\d_]", previous[1]):
            continue
        last = previous[1].lower()
        if last in JOINERS or last in CONJUNCTIONS.get(word, ()) or last.endswith("."):
            continue
        found.append((previous.start(), match.end(), f"{previous[1]}, {text[place:match.end()]}", previous.end()))
    return found


# Zwraca błędy w zdaniu jako czwórki: początek, koniec, nazwa i podpowiedź.
def find_mistakes(text):
    found = [(start, end, "Brak przecinka", hint) for start, end, hint, _ in missing_commas(text)]
    found += [(match.start(), match.end(), "Typowy błąd", hint) for pattern, hint in MISTAKES for match in pattern.finditer(text)]
    found += [(match.start(), match.end(), "Nietypowy zapis liczby", "odstęp co trzy cyfry od końca") for match in re.finditer(r"(?<![\d.,])(?<!\d )\d{4,} \d{3}(?![\d.,])(?! \d)", text)]
    return found


# Wstawia do zdania brakujące przecinki i poprawia literówki ze słownika fixes.
def corrected(text, fixes):
    for _, _, _, place in reversed(missing_commas(text)):
        text = f"{text[:place]},{text[place:]}"

    def fix(match):
        word = match.group()
        right = fixes.get(word.lower())
        return word if not right else right.capitalize() if word[0].isupper() else right

    return re.sub(r"[^\W\d_]{4,}", fix, text)


# Zwraca kopię pracy z poprawionymi przecinkami i literówkami. Raport liczy na niej, jak poprawki zmienią wynik AI. Pliku pracy nie zmienia.
def corrected_document(document, typos):
    fixes = {typo.word: typo.suggestion for typo in typos}
    fragments = [replace(fragment, sentences=[replace(sentence, text=corrected(sentence.text, fixes)) for sentence in fragment.sentences]) if fragment.language == "pl" else fragment for fragment in document.fragments]
    return replace(document, name=f"{document.name} po poprawkach", fragments=fragments)


def polish_sentences(document):
    return [sentence for fragment in document.fragments if fragment.language == "pl" and not fragment.small for sentence in fragment.sentences]


def check_document(document):
    return [cut_place(name, sentence.page, sentence.text, start, end, hint) for sentence in polish_sentences(document) for start, end, name, hint in find_mistakes(sentence.text)]


# Szuka skrótów użytych co najmniej dwa razy, których praca nigdzie nie rozwija: ani w nawiasie, ani w wykazie skrótów. Pomija powszechne skróty i zwykłe słowa pisane wielkimi literami, na przykład polecenia SQL.
def unexplained_acronyms(document):
    uses = {}
    for sentence in polish_sentences(document):
        for match in re.finditer(r"(?<![\w/.-])[A-ZĄĆĘŁŃÓŚŹŻ]{2,6}(?![\w/-]|\.\w)", sentence.text):
            uses.setdefault(match.group(), []).append(sentence.page)
    everything = "\n".join(document.layout.pages.values())
    found = []
    for acronym, pages in uses.items():
        if len(pages) < 2 or acronym in KNOWN_ACRONYMS or is_known(acronym.lower(), lang="en") or is_polish(acronym.lower()):
            continue
        name = re.escape(acronym)
        explained = re.search(rf"\([^()]*\b{name}\b[^()]*\)|\b{name}\b\s*\((?:ang\.|z ang|pol\.|[^()]{{12,}})|\b{name}\b[^.\n]{{0,25}}\bang\.|^\s*{name}\s*[–—:-]?\s+[^\W\d_]{{3,}}\s+[^\W\d_]{{3,}}|\b{name}\b\s*[–—-]\s*[^\W\d_]{{3,}}\s+[^\W\d_]{{3,}}", everything, re.M)
        if not explained:
            found.append((acronym, len(pages), pages[0]))
    return sorted(found, key=lambda item: -item[1])


# Szuka nazw zapisanych na dwa sposoby, które różnią się wielką literą w środku, na przykład Nextcloud i NextCloud. Różnicę w łączniku zgłasza tylko dla znanego słowa, bo łącznik na końcu wiersza znika przy czytaniu PDF.
def mixed_names(document):
    forms = {}
    for sentence in polish_sentences(document):
        for word in re.findall(r"(?<![\w./@-])[^\W\d_]+(?:-[^\W\d_]+)*(?![\w/@-]|\.\w)", sentence.text):
            if len(word) >= 4 and not word.isupper():
                forms.setdefault(word.replace("-", "").lower(), Counter())[word[0].upper() + word[1:]] += 1
    found = []
    for name, variants in forms.items():
        spaced = len({word.replace("-", "") for word in variants}) == 1
        if len(variants) > 1 and (not spaced or is_known(name, lang="en") or is_polish(name)):
            found.append(variants.most_common())
    return found


# Sprawdza zdania typu „40 z 50 osób (80%)”. Dopuszcza różnicę z zaokrąglenia.
def wrong_percentages(document):
    found = []
    for sentence in polish_sentences(document):
        for match in re.finditer(r"(\d{1,3}(?: \d{3})*|\d+) (?:z|spośród) (\d{1,3}(?: \d{3})*|\d+)(?: [^\W\d_]+){0,3},? \(?(?:czyli |to jest |tj\. |co stanowi )?(\d+(?:[.,]\d+)?)\s?(?:%|procent)", sentence.text):
            part, whole, given = int(match[1].replace(" ", "")), int(match[2].replace(" ", "")), float(match[3].replace(",", "."))
            if whole and part <= whole and abs(100 * part / whole - given) > 1:
                found.append(cut_place("Procent się nie zgadza", sentence.page, sentence.text, match.start(), match.end(), f"z tych liczb wychodzi {100 * part / whole:.1f}%".replace(".", ",")))
    return found
