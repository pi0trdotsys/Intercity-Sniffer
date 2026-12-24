"""
Gdzie jest użytkownik - Wrocław czy Kielce - żeby raport pokazywał kierunek,
w którym faktycznie trzeba jechać (we Wrocławiu: do Kielc, w Kielcach: z
powrotem).

Lokalizację bot dostaje od samego użytkownika w Telegramie: załącznik
"Lokalizacja" (jednorazowo albo na żywo) albo komenda /wro, /klc. Przy każdym
uruchomieniu czytamy nowe wiadomości przez getUpdates i zapamiętujemy w pliku
stanu tylko miasto i czas - nie współrzędne. Tą samą drogą przychodzi komenda
/jade z terminem wyjazdu (patrz plan.py). Telegram trzyma niepotwierdzone
aktualizacje ok. doby, więc stan jest potrzebny, żeby kierunek przeżył dłuższą
przerwę między udostępnieniami.
"""

import json
import math
import os
import time
from pathlib import Path

import requests

import plan
from jezyk import tr

# nazwa, szerokość, długość geograficzna (centrum miasta)
MIASTA = {
    "WRO": ("Wrocław", 51.1079, 17.0385),
    "KLC": ("Kielce", 50.8661, 20.6286),
}
KIERUNKI = {"WRO": "WRO_KLC", "KLC": "KLC_WRO"}  # miasto -> dokąd jedziemy
KOMENDY = {"/wro": "WRO", "/wroclaw": "WRO", "/klc": "KLC", "/kielce": "KLC"}

PROMIEN_KM = 40  # dalej od obu miast = "w drodze", nie zmieniamy ostatniego miasta
MAKS_WIEK_S = 14 * 24 * 3600  # starszej lokalizacji nie uznajemy za aktualną
MAKS_STRON = 20  # getUpdates oddaje do 100 naraz; żywa lokalizacja potrafi nasypać setki
PLIK_STANU = Path(os.environ.get("INTERCITY_STATE") or Path(__file__).with_name("state.json"))


def odleglosc_km(szer1: float, dl1: float, szer2: float, dl2: float) -> float:
    """Odległość po powierzchni Ziemi (wzór haversine)."""
    p1, p2 = math.radians(szer1), math.radians(szer2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(dl2 - dl1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def miasto_dla(szerokosc: float, dlugosc: float) -> str | None:
    """"WRO"/"KLC", jeśli punkt leży w promieniu PROMIEN_KM od miasta, inaczej None."""
    odleglosci = {
        klucz: odleglosc_km(szerokosc, dlugosc, szer, dl)
        for klucz, (_nazwa, szer, dl) in MIASTA.items()
    }
    najblizsze = min(odleglosci, key=odleglosci.get)
    return najblizsze if odleglosci[najblizsze] <= PROMIEN_KM else None


def wczytaj_stan() -> dict:
    try:
        return json.loads(PLIK_STANU.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def zapisz_stan(stan: dict) -> None:
    tymczasowy = PLIK_STANU.with_suffix(".tmp")
    tymczasowy.write_text(json.dumps(stan), encoding="utf-8")
    tymczasowy.replace(PLIK_STANU)  # atomowo - przerwany zapis nie zepsuje stanu


def _pobierz_aktualizacje(token: str, offset: int) -> list[dict]:
    resp = requests.get(
        f"https://api.telegram.org/bot{token}/getUpdates",
        params={
            "offset": offset,
            "timeout": 0,
            "allowed_updates": json.dumps(["message", "edited_message"]),
        },
        timeout=20,
        proxies={"http": None, "https": None},
    )
    resp.raise_for_status()
    dane = resp.json()
    if not dane.get("ok"):
        raise RuntimeError(f"getUpdates: {dane}")
    return dane["result"]


def _miasto_z_wiadomosci(wiadomosc: dict) -> tuple[str, str] | None:
    """(miasto, źródło) albo None, gdy wiadomość nic nie mówi o położeniu."""
    polozenie = wiadomosc.get("location")
    if polozenie:
        miasto = miasto_dla(polozenie["latitude"], polozenie["longitude"])
        return (miasto, "lokalizacja") if miasto else None
    komenda = (wiadomosc.get("text") or "").strip().lower().split("@")[0]
    miasto = KOMENDY.get(komenda)
    return (miasto, "komenda") if miasto else None


def odswiez_z_telegrama(token: str, chat_id: str, stan: dict,
                        pobierz=_pobierz_aktualizacje) -> dict:
    """Czyta nowe wiadomości od użytkownika i zwraca zaktualizowany stan.
    Obcy czat jest ignorowany; "w drodze" (poza obiema miastami) nie zmienia
    ostatniego miasta. Żywa lokalizacja przychodzi jako edited_message."""
    stan = dict(stan)
    offset = stan.get("offset", 0)
    for _ in range(MAKS_STRON):
        aktualizacje = pobierz(token, offset)
        if not aktualizacje:
            break
        for aktualizacja in aktualizacje:
            offset = aktualizacja["update_id"] + 1
            wiadomosc = aktualizacja.get("edited_message") or aktualizacja.get("message")
            if not wiadomosc or str(wiadomosc.get("chat", {}).get("id")) != str(chat_id):
                continue
            czas = wiadomosc.get("edit_date") or wiadomosc.get("date", 0)
            znaleziono = _miasto_z_wiadomosci(wiadomosc)
            if znaleziono and czas >= stan.get("ts", 0):
                stan.update(miasto=znaleziono[0], ts=czas, zrodlo=znaleziono[1])
            plan.zastosuj(stan, wiadomosc, czas)  # /jade - termin wyjazdu
    stan["offset"] = offset
    return stan


def _wiek(sekundy: float) -> str:
    godziny = sekundy / 3600
    if godziny < 1:
        return tr("przed chwilą", "just now")
    if godziny < 48:
        return tr(f"{int(godziny)} godz. temu", f"{int(godziny)} h ago")
    return tr(f"{int(godziny // 24)} dni temu", f"{int(godziny // 24)} days ago")


def wybierz_kierunek(stan: dict, teraz: float | None = None) -> tuple[list[str], str]:
    """(klucze tras, opis do stopki). Bez świeżej lokalizacji - oba kierunki."""
    teraz = time.time() if teraz is None else teraz
    miasto = stan.get("miasto")
    wiek = teraz - stan.get("ts", 0)
    if miasto in KIERUNKI and wiek <= MAKS_WIEK_S:
        return [KIERUNKI[miasto]], f"📍 {MIASTA[miasto][0]} ({tr('dane', 'as of')}: {_wiek(wiek)})"
    return list(KIERUNKI.values()), tr(
        "📍 Nie znam Twojej lokalizacji, więc pokazuję oba kierunki. Wyślij mi ją w "
        "Telegramie (📎 → Lokalizacja) albo napisz /wro lub /klc.",
        "📍 I do not know where you are, so both directions are shown. Send me your location in "
        "Telegram (📎 → Location) or type /wro or /klc.",
    )
