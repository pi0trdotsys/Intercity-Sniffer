"""
Język wiadomości, raportu i podpowiedzi w terminalu: polski (domyślny) albo
angielski, ustawiany zmienną INTERCITY_LANG=pl|en, np. w telegram.env.
Nie zgadujemy go z ustawień systemu, bo bot działa zwykle na serwerze, którego
język nic nie mówi o tym, kto czyta wiadomości. Tylko biblioteka standardowa.
"""

import os
from datetime import date


def po_angielsku() -> bool:
    return os.environ.get("INTERCITY_LANG", "").strip().lower().startswith("en")


def tr(pl: str, en: str) -> str:
    """Tekst w wybranym języku. Oba są obok siebie, więc nie da się dodać jednego bez drugiego."""
    return en if po_angielsku() else pl


def dzien_miesiaca(dzien: date) -> str:
    """"23.12" albo "23 Dec"."""
    return tr(f"{dzien:%d.%m}", f"{dzien.day} {_MIESIACE_EN[dzien.month - 1]}")


def okres(od: date, do: date) -> str:
    return f"{dzien_miesiaca(od)}–{dzien_miesiaca(do)}"


def dzien_tygodnia(dzien: date) -> str:
    return tr(_DNI_PL[dzien.weekday()], _DNI_EN[dzien.weekday()])


def swieto(nazwa: str) -> str:
    """Nazwa święta lub długiego weekendu; w kalendarzu nazwy są po polsku."""
    return tr(nazwa, SWIETA_EN.get(nazwa, nazwa))


_DNI_PL = ["PON", "WT", "ŚR", "CZW", "PT", "SOB", "NDZ"]
_DNI_EN = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
_MIESIACE_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
SWIETA_EN = {
    "Nowy Rok": "New Year's Day",
    "Trzech Króli": "Epiphany",
    "Wielkanoc": "Easter",
    "Poniedziałek Wielkanocny": "Easter Monday",
    "Święto Pracy": "Labour Day",
    "3 Maja": "Constitution Day",
    "Majówka": "the May long weekend",
    "Zielone Świątki": "Pentecost",
    "Boże Ciało": "Corpus Christi",
    "Wniebowzięcie NMP": "Assumption Day",
    "Wszystkich Świętych": "All Saints' Day",
    "Święto Niepodległości": "Independence Day",
    "Boże Narodzenie": "Christmas",
    "Drugi dzień świąt": "Boxing Day",
    "Wigilia": "Christmas Eve",
}
