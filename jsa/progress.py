# Pokazuje w oknie terminala, co robi program: nagłówek, nazwy etapów, paski postępu i komunikaty. Używa tylko biblioteki standardowej, bo działa też przed instalacją pozostałych bibliotek. W pliku i w potoku pisze zwykły tekst bez kolorów.

import os
import shutil
import sys
import textwrap
import threading
import time
from contextlib import contextmanager

TITLE = "Wewnętrzna kontrola plagiatowa"
NAME_WIDTH = 28
BAR_WIDTH = 24
COVER = "48;2;79;21;36;38;2;230;200;132"
GOOD, WARN, MUTED, BAD = "92", "93", "37", "91"


# Włącza kolory i rysowanie w miejscu. Windows wymaga do tego osobnego trybu okna, a w starszej wersji go nie ma.
def has_live_window():
    if not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    kernel, mode = ctypes.windll.kernel32, ctypes.c_ulong()
    handle = kernel.GetStdHandle(-11)
    return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4))


LIVE = has_live_window()


def paint(text, color):
    return f"\033[{color}m{text}\033[0m" if LIVE else text


# Wypisuje tekst jednym wywołaniem, bo zegar etapu pisze z osobnego wątku.
def emit(text):
    sys.stdout.write(text)
    sys.stdout.flush()


# Rysuje etap i zastępuje to, co stało w bieżącym wierszu. Skraca opis do szerokości okna, bo zawiniętego wiersza nie da się zastąpić. Poza oknem pisze tylko wynik etapu.
def draw(name, detail, color=MUTED, final=False):
    room = max(10, shutil.get_terminal_size().columns - NAME_WIDTH - 5)
    if LIVE:
        emit(f"\r\033[K  {name:<{NAME_WIDTH}} {paint(detail[:room], color)}" + "\n" * final)
    elif final:
        emit(f"  {name:<{NAME_WIDTH}} {detail}\n")


# Pisze zdanie pod etapami i łamie je między słowami do szerokości okna.
def note(text, color=MUTED):
    for line in textwrap.wrap(text, max(40, shutil.get_terminal_size().columns - 4)):
        emit(("\r\033[K" if LIVE else "") + f"  {paint(line, color)}\n")


# Ustawia tytuł okna oraz rysuje pas w kolorach okładki raportu i zdania pod nim.
def header(lines):
    width = shutil.get_terminal_size().columns - 1
    if LIVE:
        emit(f"\033]0;{TITLE}\007\r\033[K\n" + "".join(paint(f"  {text:<{width}}"[:width], COVER) + "\n" for text in ("", TITLE, "")) + "\n")
    else:
        emit(f"  {TITLE}\n\n")
    for line in lines:
        note(line)
    emit("\n")


def ask(question, hint):
    emit("\n")
    note(question)
    emit(f"  {paint(hint, WARN)} ")
    answer = input().strip()
    emit("\n")
    return answer


def duration(seconds):
    seconds = round(seconds)
    return f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"


def bar(name, done, total, detail):
    filled = round(BAR_WIDTH * min(1, done / max(1, total)))
    draw(name, f"{'█' * filled}{'░' * (BAR_WIDTH - filled)}  {detail}", WARN)


# Pokazuje etap, który nie zna swojej długości. Co pół sekundy odświeża czas, więc widać, że program pracuje. Czas liczy od started, gdy etap zaczął się wcześniej.
@contextmanager
def waiting(name, started=None):
    started, stop = started or time.monotonic(), threading.Event()

    def refresh():
        while not stop.wait(0.5):
            draw(name, f"trwa {duration(time.monotonic() - started)}", WARN)

    draw(name, "trwa", WARN)
    clock = threading.Thread(target=refresh, daemon=True)
    clock.start()
    result, color = "przerwane", BAD
    try:
        yield
        result, color = f"gotowe, {duration(time.monotonic() - started)}", GOOD
    finally:
        stop.set()
        clock.join()
        draw(name, result, color, final=True)


# Przechodzi po elementach i przed każdym odświeża pasek z przewidywanym czasem do końca.
def track(items, name):
    started = time.monotonic()
    for done, item in enumerate(items):
        spent = time.monotonic() - started
        left = f", zostało około {duration(spent / done * (len(items) - done))}" if done else ""
        bar(name, done, len(items), f"{100 * done // len(items)}%{left}")
        yield item
    draw(name, f"gotowe, {duration(time.monotonic() - started)}", GOOD, final=True)
