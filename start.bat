@echo off
rem Sprawdza prace dyplomowa. Przeciagnij plik pracy na ten plik albo kliknij go dwa razy. Postep pokazuje check.py.
title Kontrola plagiatowa
echo Uruchamiam program...
py -3.14 -c ""
if not %errorlevel% == 0 goto python
py -3.14 "%~dp0check.py" start "%~1"
goto end

:python
echo Nie znaleziono Pythona 3.14. Zainstaluj go z https://www.python.org/downloads/ i uruchom ten plik jeszcze raz.

:end
echo.
pause
