# Tworzy środowisko .venv i instaluje w nim biblioteki z requirements.txt. Działa na zwykłym Pythonie, zanim ruszy reszta programu. Robi to raz i po każdej zmianie requirements.txt.

import os
import re
import subprocess
import sys
import time
import venv
from pathlib import Path

from jsa import progress

ROOT = Path(__file__).resolve().parent.parent
ENVIRONMENT = ROOT / ".venv"
PYTHON = ENVIRONMENT / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = ROOT / "requirements.txt"
INSTALLED = ENVIRONMENT / "installed.txt"
SHOWN_LINES = 12


# Kopia requirements.txt w środowisku oznacza, że ostatnia instalacja doszła do końca.
def is_installed():
    return PYTHON.exists() and INSTALLED.exists() and INSTALLED.read_bytes() == REQUIREMENTS.read_bytes()


def has_pip():
    return PYTHON.exists() and subprocess.run([PYTHON, "-m", "pip", "--version"], capture_output=True).returncode == 0


# Uruchamia pip i zamienia jego wiersze na jeden pasek. Zwraca kod wyjścia i pozostałe wiersze, bo przy błędzie trzeba je pokazać.
def run_pip():
    command = [PYTHON, "-m", "pip", "install", "--progress-bar", "raw", "--disable-pip-version-check", "-r", REQUIREMENTS]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"})
    lines, package, started = [], "", time.monotonic()
    for line in process.stdout:
        size = re.match(r"Progress (\d+) of (\d+)", line)
        found = re.match(r"\s*(Collecting|Downloading) ([\w.-]+?)(?=[-=<>~!\s\[]|$)", line)
        if size:
            done, total = int(size[1]), int(size[2])
            progress.bar("Biblioteki", done, total, f"{package}, {done / 1e6:.0f} z {total / 1e6:.0f} MB")
        elif line.startswith("Installing collected packages"):
            break
        else:
            lines.append(line)
            if found:
                package = found[2]
                progress.draw("Biblioteki", f"sprawdzanie: {package}", progress.WARN)
    with progress.waiting("Biblioteki", started):
        lines += process.stdout.readlines()
        return process.wait(), lines


def install():
    if not has_pip():
        try:
            with progress.waiting("Środowisko Pythona"):
                venv.create(ENVIRONMENT, with_pip=True, symlinks=os.name != "nt")
        except (OSError, subprocess.CalledProcessError) as error:
            sys.exit(f"\n  Nie udało się utworzyć środowiska Pythona ({error}). Usuń folder .venv i uruchom program jeszcze raz.")
    code, lines = run_pip()
    if code:
        for line in lines[-SHOWN_LINES:]:
            progress.note(line.rstrip())
        sys.exit("\n  Nie udało się zainstalować bibliotek. Sprawdź internet i uruchom program jeszcze raz. Gdy błąd wraca, usuń folder .venv.")
    INSTALLED.write_bytes(REQUIREMENTS.read_bytes())
