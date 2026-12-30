# Wewnętrzna kontrola plagiatowa

Program sprawdza pracę dyplomową na twoim komputerze i zapisuje raport HTML. Szuka zapożyczeń, tekstu podobnego do AI, błędów w bibliografii i miejsc do korekty. Działa dla każdej polskiej pracy, a progi nie zależą od tematu.

Program nie łączy się z JSA, nie zna jego progów i nie wysyła zdań z pracy. Jego raport nie zastępuje raportu JSA.

## Start w Windowsie

1. Sprawdź, czy dysk ma 5 GB wolnego miejsca. Po instalacji program zajmuje około 2,5 GB.
2. Zainstaluj Pythona 3.14 z https://www.python.org/downloads/.
3. Pobierz program i rozpakuj go do dowolnego folderu.
4. Przeciągnij plik z pracą na `start.bat`. Możesz też kliknąć `start.bat` dwa razy i podać plik w oknie.
5. Gdy Windows ostrzega przed plikiem z internetu, otwórz `start.bat` w Notatniku, przeczytaj go i dopiero wtedy uruchom.

Pierwszy start pobiera ponad 1 GB bibliotek i modeli, więc może potrwać kilkanaście minut. Program pyta o źródła z internetu, sprawdza pracę i zapisuje raport w folderze `reports`. Raport otwierasz sam, a jego nazwę podaje okno na końcu. Okno pokazuje też każdy etap:

```text
  Wewnętrzna kontrola plagiatowa

  Program działa na tym komputerze i nie wysyła zdań z pracy.

  Uruchamianie programu        gotowe, 1 s
  Praca: praca.pdf

  Czytanie pracy i źródeł      gotowe, 3 s
  Porównanie ze źródłami       gotowe, 12 s
  Korekta tekstu               gotowe, 1 s
  Ocena tekstu AI              ██████████████░░░░░░░░░░  57%, zostało około 8 s
```

Program czyta PDF, DOCX, ODT, EPUB, HTML, TXT i MD. Pracę podawaj w PDF, bo tylko PDF pokazuje numery stron, uszkodzone litery i ukryty tekst.

## Start z PowerShella

Ta komenda robi to samo co `start.bat`, także instalację:

```powershell
py -3.14 check.py start praca.pdf
```

Po instalacji każdy etap ma też osobną komendę:

```powershell
.venv\Scripts\python check.py sources praca.pdf
.venv\Scripts\python check.py run praca.pdf
.venv\Scripts\python check.py wikipedia "Tytuł artykułu"
.venv\Scripts\python check.py setup
```

1. `sources` sprawdza numery DOI i adresy oraz pobiera źródła: wolno dostępne teksty z bibliografii, artykuły Wikipedii i otwarte prace po polsku na ten sam temat. Uruchom je raz dla każdej pracy i po każdej zmianie bibliografii.
2. `run` tworzy raport i działa bez internetu.
3. `wikipedia` dodaje wybrany artykuł do źródeł.
4. `setup` pobiera modele. Komenda `start` robi to sama.

## Które pliki gdzie trafiają

Foldery `sources`, `own_texts`, `reports`, `cache` i `models` program tworzy sam przy pierwszym uruchomieniu.

1. **Sprawdzana praca.** Nie kopiuj jej do żadnego folderu. Wystarczy przeciągnąć plik na `start.bat`.
2. **Teksty innych autorów: folder `sources`.** Skopiuj tam artykuły, książki i strony, z których korzystasz. Bez nich program nie szuka zapożyczeń. Część z nich pobierze sam, gdy pozwolisz mu zebrać źródła z internetu.
3. **Twoja wcześniejsza obroniona praca: też `sources`.** JSA porównuje z bazą obronionych prac, więc pokaże zdania, które z niej powtarzasz.
4. **Twoje starsze teksty bez AI: folder `own_texts`.** To dodatek. Raport pokaże je obok pracy, więc porównasz pracę z własnym stylem.
5. **Następna praca.** Zbierz dla niej osobne źródła. Pliki poprzedniej pracy mogą zostać w folderze. Gdy żadne źródło nie pochodzi z bibliografii nowej pracy, raport o tym napisze.

Źródła mogą leżeć też w innym folderze. Program tylko go czyta:

```powershell
py -3.14 check.py start praca.pdf --sources D:\Artykuły
```

## Aktualizacja

1. Skopiuj nowe pliki do folderu programu i zastąp stare.
2. Gdy aktualizujesz pierwszą wersję, usuń folder `cache`. Przy nowszej wersji możesz usunąć z niego pliki `.npy`, bo program policzy źródła od nowa. Trwa to 1 do 2 minut.
3. Uruchom program. Przy pierwszym starcie sam sprawdzi biblioteki, a modele zostają na dysku.

## Gdy coś nie działa

1. **Okno nagle stoi.** Kliknięcie w oknie zaznacza tekst i wstrzymuje program. Naciśnij Esc.
2. **Program pisze, że Windows nie ma bibliotek dla PyTorcha.** Zainstaluj https://aka.ms/vc14/vc_redist.x64.exe od Microsoftu i uruchom program jeszcze raz.
3. **Instalacja się przerwała.** Uruchom `start.bat` jeszcze raz. Gdy błąd wraca, usuń folder `.venv`.
4. **Raport nie widzi bibliografii albo rozdziałów.** Program szuka nagłówków takich jak „Bibliografia” i „Rozdział 1”. Sprawdź, jak nazywają się w pracy.

## Co robi JSA, a co ten program

| Część | JSA | Ten program |
|---|---|---|
| Podobieństwo | PRP dla fraz od 5, 10, 20 i 40 słów. Bazy: ORPPD, internet NEKST, akty prawne, baza uczelni | Te same długości, ale tylko na zebranych źródłach |
| Tłumaczenia i parafrazy | Wykrywa synonimy, odmianę i zmieniony szyk. Tłumaczy tylko prace napisane w innym języku niż polski | Dolicza lekkie parafrazy do PRP, porównuje znaczenie zdań między polskim a angielskim i wykrywa akapity ułożone jak w źródle |
| Odsyłacze | Promotor ocenia je sam | Mówi, czy odsyłacz prowadzi do właściwego źródła, i wskazuje zdania, które mogą potrzebować źródła |
| Bibliografia | Znalezione materiały o JSA jej nie opisują | Szuka pozycji bez odsyłacza, złych numerów DOI, martwych adresów i braków w zapisie |
| Tekst z AI | Sama perplexity i próg | Cztery wskaźniki, dwa progi, porównanie z 33 pracami ludzi, wynik po poprawkach i szacunek dla znaku wodnego |
| Styl | N-gramy fragmentów po około 1000 znaków wobec n-gramów pracy | Trzy długości n-gramów: 4 znaki, 6 znaków i 2 słowa. Do tego słowa funkcyjne i interpunkcja |
| Znaki | Znaki spoza języka, mikrospacje, biały font, podzielone słowa | Te same typy, uszkodzone polskie litery z LaTeXa i strony zapisane jako obraz |
| Korekta | Liczba nierozpoznanych słów | Literówki, przecinki, typowe błędy, puste odsyłacze, skróty, rysunki bez odwołania, sierotki |
| Historia | Raport z jednego badania | Zmiana względem poprzedniego sprawdzenia |
| Widok promotora | Metryka, analiza tekstu, wyniki ogólne, wyniki z baz i wnioski | Część „Co zobaczy promotor” podaje te dane w tej samej kolejności |

JSA ma przewagę w jednym miejscu: korzysta z ORPPD i z bazy polskiego internetu. Prywatny program nie ma do nich dostępu.

## Czy poprawki podniosą wynik AI

1. **Poprawiasz sam literówki i przecinki.** Wynik prawie się nie zmienia. Na 33 pracach średni udział oznaczonych fragmentów wynosił 5,0% przed poprawkami i 5,1% po nich.
2. **Dajesz akapit AI do poprawienia stylu.** Wynik rośnie. Na 8 fragmentach napisanych przez ludzi średnie miejsce wzrosło z 47 do 82 w skali do 100, ale żaden nie przekroczył progu oznaczenia.
3. **Raport liczy to dla twojej pracy.** Pokazuje wynik przed poprawkami z raportu i po nich.

Wyniku w JSA nie da się przewidzieć, bo jego model i próg są nieznane.

## Jak dobrze działa

Punkt odniesienia to 33 prace inżynierskie i magisterskie z publicznych repozytoriów GitHuba. Ich ostatnia zmiana jest sprzed listopada 2022, czyli sprzed ChatGPT. Każdą pracę program ocenił na progach policzonych bez niej.

| Oznaczone fragmenty | 33 prace ludzi | Inne teksty ludzi | Claude | Modele otwarte |
|---|---|---|---|---|
| **Wynik łączny** | 5% | 6% | 81% | 86% |
| Sama perplexity, miara z JSA | 5% | 32% | 6% | 73% |
| Rytm zdań | 5% | 4% | 67% | 13% |
| Dobór słów | 5% | 5% | 31% | 85% |
| Różnorodność słownictwa | 6% | 28% | 75% | 20% |
| Fast-DetectGPT | 5% | 5% | 11% | 62% |

1. „Inne teksty ludzi” i „modele otwarte” to po 800 tekstów ze zbioru ŚMIGIEL z konkursu PolEval 2025. Claude to 36 fragmentów z 17 dziedzin, więc te liczby są orientacyjne.
2. W 95% prac ludzi oznaczenie ma najwyżej 16% fragmentów, a mediana to 4%. Dwie prace miały więcej: 18% i 34%.
3. W symulacji AI napisała część pracy. Granicą jest udział, którego nie przekracza 95% prac ludzi, czyli 16%. Przy 30% tekstu z AI praca przekroczyła ją w 99% prób. Przy 20% stało się tak w około 80% prób, a przy 10% w około 18%.
4. Akapity ułożone jak w źródle: program znalazł 11 z 13 akapitów przepisanych własnymi słowami i żadnego z 6 własnych tekstów na te same tematy. Na 33 pracach i 2640 parach plików dał 8 fałszywych wskazań.
5. Styl: program wykrył 76% z 660 wstawek z innych prac i 54% z 300 wstawek z prac o najbliższym temacie. Poprzednia wersja wykryła na tych samych wstawkach 46% i 31%. Na 33 pracach program oznacza 3% fragmentów, a wcześniej oznaczał 3,5%.
6. Literówki: w 33 pracach program dał 342 podpowiedzi, a 29 z nich było błędnych, czyli 8%. W 9 pracach dodanych później było to 11 z 37, bo mają dużo angielskich terminów.
7. Przecinki: w tych samych 9 pracach program dał 125 wskazań i żadne nie było błędne.
8. Podłożone błędy: w pracy o innym temacie program znalazł wszystkie w DOCX, ODT i HTML. Były to kopie, tłumaczenie, odsyłacz do złego źródła, cyrylica, pusty odsyłacz, notatka, literówka i powtórzone słowo.
9. Zmieniona praca: do kopii jednej pracy trafiło 19 podłożonych miejsc, a program znalazł 16. Pominął dwa przecinki i jeden z trzech akapitów AI, który trafił do fragmentu razem ze zwykłym tekstem. Zmiana w rozdziale 2 nie zmieniła skali AI w innych rozdziałach.
10. Próg rygorystyczny w skali AI to 80 zamiast 95. Przekroczyło go 36 z 36 tekstów Claude, 93% tekstów modeli otwartych i 5 z 8 akapitów, które AI tylko przepisała. Przekracza go też średnio 20% fragmentów w pracach ludzi, dlatego to lista do przeczytania, a nie oznaczenie.
11. Lekkie parafrazy: program wskazał 15 z 20 zdań z zamienionymi słowami, a same wspólne frazy nie wskazały żadnego. Te zdania napisał model i nie służyły do wyboru progów. Gdy program porównał ze sobą 33 prace, parafrazy podniosły PRP najwyżej o 0,3 punktu procentowego. W 12 pracach spoza tego zestawu było to najwyżej 0,4 punktu.

## Decyzje

1. **Wynik łączny zamiast osobnych sygnałów.** Pierwsza wersja liczyła fragment z dowolnym sygnałem. Miała 13% fałszywych alarmów w pracach i 35% w innych tekstach ludzi, a teraz ma 5% i 6%. Odrzucona regresja uczona na zbiorze ŚMIGIEL, bo gorzej wykrywała Claude.
2. **Perplexity osobno.** Raport pokazuje ją, bo JSA jej używa, ale nie wchodzi do wyniku łącznego. W teście myliła się przy 32% zwykłych tekstów ludzi.
3. **Bez wskazywania pojedynczych zdań.** W teście takie wskazania miały 8% trafień przy 5% fałszywych alarmów, czyli prawie losowo.
4. **Polski GPT-2 medium zamiast większego modelu.** Pobierzesz go bez konta, a progi policzono dokładnie na nim. Odrzucony GPT-2 large, bo w teście nie był lepszy. Para modeli Bielik 4.5B dała w konkursie PolEval 2025 około 80% trafności, ale potrzebuje konta Hugging Face i nie ma dla niej policzonych progów. Ładowana po kolei zajmuje około 9 GB RAM. Bez testu na tych samych pracach nie wiadomo, czy jest lepsza, więc na razie jest odrzucona.
5. **Kolejność zdań zamiast niższego progu.** Akapit przepisany własnymi słowami ma pary zdań o podobieństwie około 0,6 do 0,8. Niższy próg dla pojedynczych zdań jest odrzucony, bo zdania na ten sam temat mają podobne wartości. O wskazaniu decydują trzy pary w kolejności źródła i przewaga nad tłem.
6. **Katalogi zamiast wyszukiwarki.** Crossref, DataCite, OpenAlex i Wikipedia dostają tylko dane z bibliografii i terminy. Wyszukiwarka dostałaby zdania z pracy, więc jest odrzucona.
7. **Słownik sjp.pl i własne reguły zamiast LanguageTool.** Słownik ma 1,5 MB i działa bez dodatkowych programów. LanguageTool wymaga Javy.
8. **MiniLM do porównania znaczenia zdań.** Odrzucony multilingual-e5-small, bo gorzej odróżniał parafrazę od zdania na ten sam temat.
9. **Każde zdanie liczone osobno.** Dzięki temu poprawka w jednym miejscu pracy nie zmienia wyniku innego zdania. Paczki po 32 zdania są odrzucone, bo nie były szybsze, a zmieniały wynik.
10. **Trzy długości n-gramów zamiast jednej.** 4 znaki pokazują końcówki, 6 znaków całe słowa, a 2 słowa zwroty. Odrzucone 4 słowa z rzędu, bo 98% takich ciągów występuje tylko w jednym fragmencie, więc nie pokazują stylu. Odrzucone też samo 6 znaków. Wykrywa 82% wstawek, ale reaguje głównie na temat. Gdy AI przepisała 8 akapitów, wynik 6 znaków prawie się nie zmienił, a wynik 2 słów wzrósł w każdym.
11. **Szacunek dla znaku wodnego zamiast wykrywania.** Raport podaje szansę, że detektor firmy zobaczyłby tekst wklejony z modelu. Liczy ją wzorem z publikacji OpenAI i z najlepszego podanego wyniku: 80% przy 200 tokenach i 1% fałszywych alarmów. Przy 400 tokenach wzór daje 98%, a OpenAI podało 95%, więc szacunek jest surowszy niż pomiar. Odrzucona ocena, czy praca ma znak, bo bez klucza byłaby zgadywaniem.
12. **Parafraza musi mieć wspólne słowa i podobną długość.** Do PRP wchodzi zdanie bliskie źródłu, które ma z nim co najmniej 45% wspólnych słów znaczących. Krótsze z tych dwóch zdań musi mieć co najmniej 80% długości dłuższego. Odrzucony sam próg podobieństwa, bo doliczał też zdania, które miały tylko ten sam temat, i podnosił PRP nawet o 4,2 punktu. Odrzucone też same wspólne słowa, bo definicje w pracach na jeden temat podnosiły PRP nawet o 1,2 punktu.
13. **Liczba długich wyrazów zamiast wykresu długości.** JSA rysuje wykres. W teście na 33 pracach sklejenie co dziesiątego słowa prawie nie zmieniło wykresu, a liczba wyrazów od 20 liter wzrosła z 0,2 do 8,4 na 1000 słów. Dlatego raport podaje liczbę i listę.

## Pre-mortem

1. **Poprawiasz tekst pod wskaźnik.** Praca traci na jakości, a ryzyko w JSA zostaje, bo JSA ma inny model. Używaj oznaczeń jako listy fragmentów do ponownego przeczytania.
2. **Dobry raport nie gwarantuje wyniku w JSA.** Program nie widzi ORPPD ani bazy internetu. Poproś promotora o próbne badanie w JSA.
3. **Ktoś bierze oznaczenie za dowód.** Co dwudziesty fragment człowieka dostaje oznaczenie. Raport służy autorowi pracy, a nie do oceniania innych.
4. **Program zabiera czas przed oddaniem pracy.** Test na 2 rdzeniach: praca z 28 fragmentami to niecała minuta, a praca ze 130 fragmentami to dwie minuty. Kolejne uruchomienia są krótsze.

## Ograniczenia

1. Tę wersję sprawdzono na Linuksie. Na prawdziwym Windowsie działała poprzednia wersja, a biblioteki są te same. Kolory okna sprawdzono tylko w symulowanym terminalu.
2. Polecenie `sources` sprawdzono na nagranych odpowiedziach katalogów i na lokalnym serwerze, a nie na żywo. Wydawcy często blokują programy, wtedy zapisze się tylko abstrakt.
3. Brak pozycji w Crossref nie oznacza błędu. Polskich książek zwykle tam nie ma.
4. Tekst pisany krótkimi, równymi zdaniami dostanie wyższy wskaźnik rytmu, nawet gdy napisał go człowiek.
5. Program ocenia pod kątem AI tylko polski tekst główny, bo model zna tylko polski.
6. Reguły językowe łapią typowe błędy. Nie zastąpią korektora.
7. Skanu bez warstwy tekstowej program nie przeczyta. Raport wymieni takie pliki.
8. Rysunków, wzorów i kodu program nie porównuje.
9. Program nie wykrywa znaków wodnych, które Claude, ChatGPT i Gemini zostawiają w tekście. To nie są powtórzone słowa ani ukryte znaki. Wybór słowa zależy od tajnego klucza firmy i od kilku poprzednich słów, więc bez klucza nie da się tego sprawdzić. Detektory Anthropic i OpenAI nie są publiczne. Raport podaje tylko szansę, że znak zobaczyłby detektor firmy.

## Pliki

1. `start.bat`: uruchamia program w Windowsie.
2. `check.py`: polecenia `start`, `setup`, `sources`, `wikipedia` i `run`.
3. `jsa/pdf.py`: czyta PDF i EPUB według położenia i kroju pisma.
4. `jsa/extract.py`: czyta inne formaty i dzieli tekst na zdania oraz fragmenty.
5. `jsa/layout.py`: wspólny układ dokumentu i wzorce nagłówków, podpisów i bibliografii.
6. `jsa/similarity.py`: wspólne frazy, PRP, cudzysłowy i powtórzenia.
7. `jsa/semantic.py`: zdania bliskie źródłom, akapity ułożone jak w źródle i miejsca pasujące do odsyłaczy.
8. `jsa/bibliography.py`: pozycje, odsyłacze, zdania bez źródła i łączenie z plikami źródeł.
9. `jsa/library.py`: sprawdza bibliografię w katalogach, pobiera teksty i szuka prac na ten sam temat.
10. `jsa/wikipedia.py`: wybiera terminy pracy i pobiera artykuły Wikipedii.
11. `jsa/predictability.py`: wskaźniki tekstu z AI.
12. `jsa/watermark.py`: szacuje, co zobaczyłby detektor znaku wodnego.
13. `jsa/style.py`: porównuje styl fragmentu ze stylem pracy na czterech poziomach.
14. `jsa/characters.py`: ukryty tekst i podejrzane znaki.
15. `jsa/language.py`: przecinki, typowe błędy, skróty, nazwy, liczby i kopia pracy z poprawkami.
16. `jsa/proofread.py`: niedokończone miejsca, powtórzone słowa, podpisy i sierotki.
17. `jsa/spelling.py` i `jsa/pl_PL.zip`: słownik i literówki.
18. `jsa/volume.py`: objętość i statystyka tekstu.
19. `jsa/history.py`: porównanie z poprzednim sprawdzeniem.
20. `jsa/model.py`: pobiera modele i zamienia format GPT-2.
21. `jsa/report.py`, `jsa/report.html` i `jsa/poltawski.woff2`: składają raport.
22. `jsa/printout.py` i `jsa/printout.html`: część raportu „Co zobaczy promotor”.
23. `jsa/baseline.json` i `jsa/wording.json`: punkt odniesienia i wagi słów.
24. `jsa/install.py`: tworzy środowisko i instaluje biblioteki.
25. `jsa/progress.py`: nagłówek, etapy i paski postępu w oknie.
26. `requirements.txt`: wersje bibliotek, na których program przeszedł test.

## Sprzątanie

Usuń folder programu. Środowisko, modele, cache, źródła i raporty leżą tylko w nim. Gdy dodasz folder do repo, zostaw poza nim `.venv`, `models`, `cache`, `reports`, `sources` i `own_texts`.

## Źródła

1. Baza wiedzy JSA, analiza użycia sztucznej inteligencji: https://jsa-cp.opi.org.pl/baza-wiedzy-skroty/uzycie-sztucznej-inteligencji/
2. Dokumentacja API JSA 2.15, PRP i bazy: https://jsa-cp.opi.org.pl/wp-content/uploads/2018/12/integracja_api_jsa_2.15.pdf
3. Materiały szkoleniowe JSA, stylometria i manipulacje: https://bok.uw.edu.pl/wp-content/uploads/sites/68/2021/07/materialy-poszkoleniowe-JSA.pdf
4. Limit 60 MB i formaty plików w JSA: https://jsa-cp.opi.org.pl/baza-wiedzy-skroty/dodanie-pliku/
5. PolEval 2025, zadanie ŚMIGIEL: https://aclanthology.org/2025.poleval-main.2.pdf
6. PolEval 2025, wynik pary modeli Bielik: https://aclanthology.org/2025.poleval-main.4.pdf
7. Polski GPT-2, autor Sławomir Dadas: https://github.com/sdadas/polish-nlp-resources
8. MiniLM w formacie ONNX: https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2
9. Słownik ortograficzny sjp.pl na licencjach GPL, LGPL, MPL, Apache 2.0 i CC SA: https://github.com/LibreOffice/dictionaries
10. Krój pisma Poltawski Nowy na licencji SIL OFL 1.1: https://github.com/kosmynkab/Poltawski-Nowy
11. Katalogi publikacji: https://api.crossref.org, https://api.datacite.org, https://api.openalex.org
12. Materiały szkoleniowe JSA z UMCS, n-gramy i fragmenty po około 1000 znaków: https://phavi.umcs.pl/at/attachments/2019/0429/154017-jsa-po-api-materialy-szkolenie-050419.pdf
13. Anthropic, znak wodny w tekście Claude: https://www.anthropic.com/news/claude-text-watermark
14. OpenAI, znak wodny textGrain: https://arxiv.org/pdf/2612.12290
15. Wyniki detektora OpenAI dla 200 i 400 tokenów: https://thenewstack.io/openai-api-text-watermarking/
16. Niższy limit na uczelni, 20 MB w piśmie Uniwersytetu Rzeszowskiego z 2026 roku: https://www.ur.edu.pl/files/ur/import/private/113/Student-Praca%20dyplomowa%20i%20egzamin%20dyplomowy/Pismo%20do%20Prom.%20i%20Recenz.%202026.pdf
17. Części wydruku raportu JSA: https://jsa-cp.opi.org.pl/baza-wiedzy-skroty/wyglad-wydruku/
18. Synonimy, wykluczanie cytatów i długie wyrazy w JSA: https://jsa-cp.opi.org.pl/baza-wiedzy-skroty/analiza-raportu/
19. Tłumaczenia w JSA: https://jsa-cp.opi.org.pl/baza-wiedzy-skroty/badanie-przetlumaczonych-tekstow/
