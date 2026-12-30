# Zapamiętuje wynik każdego sprawdzenia pracy i porównuje go z poprzednim. Zapisuje liczby i skróty zdań, a nie sam tekst. Historia powstaje tylko na tym komputerze, więc nie jest dowodem dla uczelni.

import hashlib
import json
from datetime import datetime
from pathlib import Path

HISTORY_FILE = Path(__file__).resolve().parent.parent / "reports" / "history.json"
KEPT = 50


def digest(sentence):
    return hashlib.sha256(sentence.text.encode("utf-8")).hexdigest()[:12]


# Dopisuje wynik do historii pliku o tej nazwie i zwraca wcześniejsze wyniki oraz liczbę zdań dodanych i usuniętych. Skróty zdań trzyma tylko dla ostatniego sprawdzenia. Gdy wspólnych zdań jest mniej niż 10%, plik o tej nazwie jest już inną pracą i historia zaczyna się od nowa.
def remember(document, numbers):
    history = json.loads(HISTORY_FILE.read_text(encoding="utf-8")) if HISTORY_FILE.exists() else {}
    record = history.setdefault(document.name, {"runs": [], "sentences": []})
    before, now = set(record["sentences"]), {digest(sentence) for sentence in document.sentences}
    if len(before & now) < 0.1 * min(len(before), len(now)):
        record["runs"], before = [], set()
    earlier = list(record["runs"])
    change = {"added": len(now - before), "removed": len(before - now)} if earlier else None
    record["runs"] = [*earlier, {"time": datetime.now().strftime("%d.%m.%Y, %H:%M"), **numbers}][-KEPT:]
    record["sentences"] = sorted(now)
    HISTORY_FILE.parent.mkdir(exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")
    return earlier, change
