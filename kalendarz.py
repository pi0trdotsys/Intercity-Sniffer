"""
Polski kalendarz świąt i wybór dni, dla których warto sprawdzić dostępność
miejsc z wyprzedzeniem: najbliższe dni oraz weekendy i święta, czyli wtedy,
gdy "wszyscy jadą". Tylko biblioteka standardowa.
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

STREFA = ZoneInfo("Europe/Warsaw")

# Intercity otwiera sprzedaż dokładnie 30 dni przed odjazdem - widać to w
# komunikatach przedsprzedaży z API (odjazd 2027-01-02 -> "Przedsprzedaż na to
# połączenie możliwa od 2026-12-03"), sprawdzone 2026-11-28. Dalej w przód nie
# ma czego kupować, a /grm/sklad zwraca 404 (od ok. 45 dni naprzód).
OKNO_PRZEDSPRZEDAZY = 30
NAJBLIZSZE_DNI = 3  # dziś + dwa kolejne dni - na spontaniczny wyjazd
MIN_DLUGOSC_OKAZJI = 3  # tyle dni wolnych z rzędu to już "długi weekend"
PIATEK = 4

# Święta, które tworzą jedną okazję do wyjazdu, pod wspólną nazwą.
NAZWY_OKAZJI = {
    "Wigilia": "Boże Narodzenie",
    "Boże Narodzenie": "Boże Narodzenie",
    "Drugi dzień świąt": "Boże Narodzenie",
    "Wielkanoc": "Wielkanoc",
    "Poniedziałek Wielkanocny": "Wielkanoc",
    "Święto Pracy": "Majówka",
    "3 Maja": "Majówka",
}


def wielkanoc(rok: int) -> date:
    """Niedziela Wielkanocna (algorytm Meeusa/Jonesa/Butchera)."""
    a = rok % 19
    b, c = divmod(rok, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    w = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * w) // 451
    miesiac, dzien = divmod(h + w - 7 * m + 114, 31)
    return date(rok, miesiac, dzien + 1)


def swieta(rok: int) -> dict[date, str]:
    """Polskie święta ustawowo wolne od pracy w danym roku."""
    pascha = wielkanoc(rok)
    dni = {
        date(rok, 1, 1): "Nowy Rok",
        date(rok, 1, 6): "Trzech Króli",
        pascha: "Wielkanoc",
        pascha + timedelta(days=1): "Poniedziałek Wielkanocny",
        date(rok, 5, 1): "Święto Pracy",
        date(rok, 5, 3): "3 Maja",
        pascha + timedelta(days=49): "Zielone Świątki",
        pascha + timedelta(days=60): "Boże Ciało",
        date(rok, 8, 15): "Wniebowzięcie NMP",
        date(rok, 11, 1): "Wszystkich Świętych",
        date(rok, 11, 11): "Święto Niepodległości",
        date(rok, 12, 25): "Boże Narodzenie",
        date(rok, 12, 26): "Drugi dzień świąt",
    }
    if rok >= 2025:  # Wigilia jest dniem wolnym od 2025
        dni[date(rok, 12, 24)] = "Wigilia"
    return dni


def swieta_w_zakresie(od: date, do: date) -> dict[date, str]:
    wynik = {}
    for rok in range(od.year, do.year + 1):
        wynik.update(swieta(rok))
    return {dzien: nazwa for dzien, nazwa in wynik.items() if od <= dzien <= do}


def _wolny(dzien: date, swieta_dni: dict[date, str]) -> bool:
    if dzien in swieta_dni or dzien.weekday() >= 5:
        return True
    # dzień mostowy: poniedziałek przed wtorkowym świętem, piątek po czwartkowym
    if dzien.weekday() == 0 and dzien + timedelta(days=1) in swieta_dni:
        return True
    return dzien.weekday() == 4 and dzien - timedelta(days=1) in swieta_dni


def okazje(od: date, do: date) -> list[dict]:
    """Długie weekendy: ciągi dni wolnych (weekendy, święta, dni mostowe) z
    co najmniej jednym świętem i długości >= MIN_DLUGOSC_OKAZJI - wtedy
    "wszyscy jadą". "dni_podrozy" to dzień poprzedzający ciąg (wyjazd w
    przeddzień) plus cały ciąg."""
    margines = timedelta(days=7)
    swieta_dni = swieta_w_zakresie(od - margines, do + margines)
    wynik, ciag = [], []
    dzien = od - margines
    while dzien <= do + margines:
        if _wolny(dzien, swieta_dni):
            ciag.append(dzien)
        else:
            _dodaj_okazje(wynik, ciag, swieta_dni)
            ciag = []
        dzien += timedelta(days=1)
    _dodaj_okazje(wynik, ciag, swieta_dni)

    dzien_przed = timedelta(days=1)
    return [
        o for o in wynik
        if o["koniec"] >= od - dzien_przed and o["start"] <= do + dzien_przed
    ]


def _dodaj_okazje(wynik: list[dict], ciag: list[date], swieta_dni: dict[date, str]) -> None:
    swieta_ciagu = [swieta_dni[d] for d in ciag if d in swieta_dni]
    if len(ciag) < MIN_DLUGOSC_OKAZJI or not swieta_ciagu:
        return
    wynik.append({
        "nazwa": NAZWY_OKAZJI.get(swieta_ciagu[0], swieta_ciagu[0]),
        "start": ciag[0],
        "koniec": ciag[-1],
        "dni_podrozy": [ciag[0] - timedelta(days=1), *ciag],
    })


def dni_okazji(od: date, do: date) -> set[date]:
    """Święta i dni podróży przy długich weekendach - tam miejsca znikają
    najszybciej."""
    wynik = set(swieta_w_zakresie(od, do))
    for okazja in okazje(od, do):
        wynik.update(okazja["dni_podrozy"])
    return {dzien for dzien in wynik if od <= dzien <= do}


def dni_do_sprawdzenia(dzis: date, horyzont: int = OKNO_PRZEDSPRZEDAZY,
                       najblizsze: int = NAJBLIZSZE_DNI) -> list[date]:
    """Najbliższe dni (spontaniczny wyjazd) oraz piątki, soboty, niedziele
    i dni okazji w oknie przedsprzedaży. Pozostałe dni powszednie pomijamy -
    wtedy miejsc zwykle nie brakuje, a każdy dzień to kilkadziesiąt zapytań
    do API (i ryzyko blokady Akamai)."""
    ostatni = dzis + timedelta(days=horyzont)
    wybrane = {dzis + timedelta(days=i) for i in range(najblizsze)}
    dzien = dzis
    while dzien <= ostatni:
        if dzien.weekday() >= PIATEK:
            wybrane.add(dzien)
        dzien += timedelta(days=1)
    wybrane |= dni_okazji(dzis, ostatni)
    return sorted(d for d in wybrane if d <= ostatni)


def sprzedaz_rusza(dzis: date, w_ciagu_dni: int = 14) -> list[dict]:
    """Długie weekendy, na które sprzedaż biletów otworzy się w ciągu
    najbliższych dni (albo właśnie dziś) - najlepszy moment na zakup, bo
    miejsca i tanie taryfy znikają od pierwszego dnia."""
    zasieg = dzis + timedelta(days=OKNO_PRZEDSPRZEDAZY + w_ciagu_dni + 1)
    wynik = []
    for okazja in okazje(dzis, zasieg):
        pierwszy_dzien = okazja["dni_podrozy"][0]
        otwarcie = pierwszy_dzien - timedelta(days=OKNO_PRZEDSPRZEDAZY)
        if dzis <= otwarcie <= dzis + timedelta(days=w_ciagu_dni):
            wynik.append({
                "nazwa": okazja["nazwa"],
                "otwarcie": otwarcie,
                "za_dni": (otwarcie - dzis).days,
                "od": pierwszy_dzien,
                "do": okazja["koniec"],
            })
    return sorted(wynik, key=lambda s: s["otwarcie"])
