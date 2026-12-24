"""
"Kiedy byś chciał jechać" - termin wyjazdu podany przez użytkownika.

Użytkownik odpowiada botowi na Telegramie komendą /jade z terminem, np.
`/jade 27.12`, `/jade pt`, `/jade jutro`; `/jade brak` kasuje plan. Raport
pokazuje wtedy ten jeden dzień na samym początku - z werdyktem "kupuj / spokojnie"
- aż do dnia wyjazdu, po którym plan wygasa sam. Tylko biblioteka standardowa.
"""

import re
from datetime import date, datetime, timedelta

import kalendarz

KOMENDY = {"/jade", "/go"}  # po angielsku /go; oba działają zawsze, niezależnie od języka
BRAK = {"brak", "nie", "-", "kasuj", "anuluj", "none", "no", "cancel", "clear"}

_BEZ_OGONKOW = str.maketrans("ąćęłńóśźż", "acelnoszz")

# skróty i pełne nazwy dni tygodnia (bez polskich znaków) -> weekday() (pon = 0)
_DNI_TYGODNIA = {
    "pn": 0, "pon": 0, "poniedzialek": 0,
    "wt": 1, "wto": 1, "wtorek": 1,
    "sr": 2, "sro": 2, "sroda": 2,
    "cz": 3, "czw": 3, "czwartek": 3,
    "pt": 4, "pia": 4, "piatek": 4,
    "sob": 5, "sobota": 5,
    "nd": 6, "ndz": 6, "niedz": 6, "niedziela": 6,
    "mon": 0, "monday": 0, "tue": 1, "tuesday": 1, "wed": 2, "wednesday": 2, "thu": 3, "thursday": 3,
    "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}
_WZGLEDNE = {"dzis": 0, "dzisiaj": 0, "jutro": 1, "pojutrze": 2, "today": 0, "tomorrow": 1}
_DATA_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DATA_PL = re.compile(r"^(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2}|\d{4}))?$")


def parsuj_termin(tekst: str, dzis: date) -> date | None:
    """Termin z tekstu użytkownika albo None, gdy nie da się go odczytać.
    Zawsze zwraca dzień nie wcześniejszy niż dzis: nazwa dnia tygodnia to
    najbliższy taki dzień PO dzisiejszym (dzisiaj trzeba napisać wprost),
    data bez roku to najbliższe wystąpienie tego dnia."""
    tekst = tekst.strip().lower().translate(_BEZ_OGONKOW)
    if tekst in _WZGLEDNE:
        return dzis + timedelta(days=_WZGLEDNE[tekst])
    if tekst in _DNI_TYGODNIA:
        przesuniecie = (_DNI_TYGODNIA[tekst] - dzis.weekday()) % 7 or 7
        return dzis + timedelta(days=przesuniecie)

    iso = _DATA_ISO.match(tekst)
    try:
        if iso:
            wynik = date(int(iso[1]), int(iso[2]), int(iso[3]))
            return wynik if wynik >= dzis else None
        pl = _DATA_PL.match(tekst)
        if not pl:
            return None
        dzien, miesiac, rok = int(pl[1]), int(pl[2]), pl[3]
        if rok:
            wynik = date(int(rok) + 2000 if len(rok) == 2 else int(rok), miesiac, dzien)
            return wynik if wynik >= dzis else None
        wynik = date(dzis.year, miesiac, dzien)
        return wynik if wynik >= dzis else date(dzis.year + 1, miesiac, dzien)
    except ValueError:  # np. 31.02
        return None


def z_wiadomosci(wiadomosc: dict) -> tuple[str, date | None] | None:
    """("ustaw", data) / ("kasuj", None) albo None, gdy to nie komenda /jade
    z czytelnym terminem. "Dziś" liczymy z daty wiadomości, nie z zegara - tak
    samo odpowie bot dzień później, gdy odczyta ją dopiero przy raporcie."""
    czesci = (wiadomosc.get("text") or "").strip().split(None, 1)
    if len(czesci) != 2 or czesci[0].lower().split("@")[0] not in KOMENDY:
        return None
    argument = czesci[1].strip().lower()
    if argument in BRAK:
        return "kasuj", None
    napisano = datetime.fromtimestamp(wiadomosc.get("date", 0), kalendarz.STREFA).date()
    termin = parsuj_termin(argument, napisano)
    return ("ustaw", termin) if termin else None


def aktualny(stan: dict, dzis: date) -> date | None:
    """Zapamiętany plan, o ile nie minął."""
    try:
        termin = date.fromisoformat(stan.get("plan", ""))
    except (TypeError, ValueError):
        return None
    return termin if termin >= dzis else None


def zastosuj(stan: dict, wiadomosc: dict, czas: int) -> None:
    """Aktualizuje stan o komendę /jade z tej wiadomości (jeśli to ona i jest
    nowsza niż ostatnia zmiana planu)."""
    znaleziono = z_wiadomosci(wiadomosc)
    if not znaleziono or czas < stan.get("plan_ts", 0):
        return
    akcja, termin = znaleziono
    if akcja == "ustaw":
        stan["plan"] = termin.isoformat()
    else:
        stan.pop("plan", None)
    stan["plan_ts"] = czas
