#!/usr/bin/env python3
"""
Kierunkowy raport dostępności miejsc w bezpośrednich pociągach Intercity
Wrocław Główny <-> Kielce. Odpowiada na jedno pytanie: "czy mogę pojechać w
dany dzień i czy już czas kupić bilet?" - zwłaszcza na weekendy i święta,
kiedy wszyscy jadą, a miejsca (i tanie taryfy) znikają od pierwszego dnia
sprzedaży.

Kierunek wynika z lokalizacji użytkownika (patrz lokalizacja.py): we
Wrocławiu sprawdzamy Wrocław -> Kielce, w Kielcach - powrót. Bez świeżej
lokalizacji raport pokazuje oba kierunki.

Horyzont to okno przedsprzedaży (30 dni, patrz kalendarz.py), ale nie każdy
dzień: sprawdzamy najbliższe dni oraz weekendy i święta - tam miejsca się
kończą, a każdy dzień to kilkadziesiąt zapytań do API. Wiadomość zaczyna się
od werdyktu (widać go w podglądzie powiadomienia), niżej są dni z godzinami
odjazdów i kolorem zapełnienia 2. klasy, a na końcu zapowiedź startu
sprzedaży na nadchodzące długie weekendy.

Bez filtrowania po godzinie i po polu "grm" z wyszukiwarki - to pole okazało
się niewiarygodne (potwierdzone empirycznie 2026-07-28: pociąg z grm=0 miał
w pełni działającą mapę miejsc), więc próbujemy pobrać skład dla KAŻDEGO
bezpośredniego połączenia, a brak odpowiedzi z /grm/sklad traktujemy jako
brak danych dla tego jednego pociągu. Klasa 2 liczona zawsze, klasa 1 tylko
awaryjnie - gdy w klasie 2 zero wolnych miejsc.

Raport to jedna wiadomość tekstowa: ma dać szybki rzut oka, a nie zastąpić
wybór miejsca w apce Intercity. Próby ze zdjęciami map miejsc i paskami per
wagon zostały świadomie wycofane (patrz historia git).

api-gateway.intercity.pl stoi za Akamai Bot Manager - zwykłe zapytania HTTP
(bez prawdziwego środowiska przeglądarki) dostają 418 "I'm a teapot", a nawet
headless Chromium (także --headless=new) jest blokowany/zawieszany na
ebilet.intercity.pl. Dlatego wszystkie zapytania do intercity.pl wykonujemy
jako fetch() z wnętrza prawdziwego, WIDOCZNEGO okna Chromium (Playwright,
headless=False; na serwerze bez ekranu przez xvfb-run) - dopiero po jednym
przejściu strony mamy poprawne ciasteczka/sensor Akamai, których używają
wszystkie kolejne zapytania w tej samej sesji. Telegram nie ma takiej
ochrony, więc tam zwykłe requests.

Konfiguracja przez zmienne środowiskowe:
    TELEGRAM_BOT_TOKEN
    TELEGRAM_CHAT_ID
    INTERCITY_ROUTE   - opcjonalnie wymusza kierunek: "WRO_KLC", "KLC_WRO" albo "OBA"
    INTERCITY_STATE   - opcjonalna ścieżka pliku stanu lokalizacji (domyślnie
                        state.json obok skryptu)

Użycie:
    pip install -r requirements.txt && playwright install chromium
    python3 intercity_checker.py                 # kierunek wg lokalizacji
    python3 intercity_checker.py --dry-run       # wypisz zamiast wysyłać, bez zmian stanu
    python3 intercity_checker.py --kierunek OBA --dry-run
"""

import argparse
import html
import json
import os
import random
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta

import requests
from playwright.sync_api import sync_playwright

import kalendarz
import lokalizacja
import plan
from jezyk import dzien_miesiaca, dzien_tygodnia, okres, swieto, tr

API_BASE = "https://api-gateway.intercity.pl"
FORMAT_DATY = "%Y-%m-%d %H:%M:%S"

# Kody EVA/IBNR (wyszukiwarka połączeń) są ogólnodostępne i wymienne wprost
# przy odwróceniu kierunku. Kody GRM ("wbnet", podsystem rezerwacji miejsc)
# zostały pierwotnie ustalone przez przechwycenie ruchu (intercity_sniff.py)
# tylko dla relacji Wrocław Główny -> Kielce; hipoteza, że to kody per-stacja
# (nie per-relacja) i że dla KLC_WRO wystarczy zamienić je rolami, została
# potwierdzona ręcznie 2026-07-21 na pociągu IC 2606 Kielce->Wrocław (07:12,
# ED74) - pobierz_sklad() zwrócił prawdziwy skład wagonów, a parsowanie SVG
# poprawnie wykryło 46 miejsc w wagonie 2 (wolne/zajęte, numer, okno/
# korytarz). Jeśli mimo to kiedyś pojawi się CheckError na tym torze, to
# oznacza że coś się zmieniło po stronie API - zweryfikuj ponownie przez
# sniffing wyszukiwania Kielce -> Wrocław.
ROUTES = {
    "WRO_KLC": {
        "nazwa": "Wrocław Główny ⟶ Kielce",
        "skrot": "Wrocław → Kielce",
        "stacja_wyjazdu": 5100069,     # Wrocław Główny (kod EVA/IBNR)
        "stacja_przyjazdu": 5100022,   # Kielce Główne (kod EVA/IBNR)
        "grm_stacja_wyjazdu": "5100044",
        "grm_stacja_przyjazdu": "5100143",
    },
    "KLC_WRO": {
        "nazwa": "Kielce ⟶ Wrocław Główny",
        "skrot": "Kielce → Wrocław",
        "stacja_wyjazdu": 5100022,     # Kielce Główne (kod EVA/IBNR)
        "stacja_przyjazdu": 5100069,   # Wrocław Główny (kod EVA/IBNR)
        "grm_stacja_wyjazdu": "5100143",    # zweryfikowane empirycznie 2026-07-21
        "grm_stacja_przyjazdu": "5100044",  # zweryfikowane empirycznie 2026-07-21
    },
}

PAUZA_MIEDZY_ZAPYTANIAMI = 0.5  # sekundy - żeby nie walić API seriami
PAUZA_MIEDZY_DNIAMI = 2.0  # sekundy - przerwa przed startem sesji dla kolejnego dnia
ZAPAS_ODJAZDU_MIN = 20  # dziś pomijamy pociągi, które odjeżdżają za mniej niż tyle minut

# api-gateway.intercity.pl (Akamai Bot Manager) czasem odpowiada 418 na
# pierwszą próbę danego zapytania jako sensor/challenge - potwierdzone, że
# nawet oficjalny frontend intercity.pl dostaje to i po prostu automatycznie
# ponawia (patrz MAX_PROBY_418 / fetch() poniżej). Ale samo retry nie
# wystarcza: "ryzyko" narasta też w obrębie CAŁEJ sesji/ciasteczka wraz z
# liczbą zapytań - test na 7 dni w jednej sesji padał na piątym dniu mimo
# retry. Dlatego każdy dzień dostaje własny, świeży kontekst przeglądarki.

SEAT_RE = re.compile(
    r'<g[^>]*aria-label="Miejsce (\d+) klasa (\d+),\s*([^,]+),\s*(Wolne|Niedostepne)[^"]*"'
    r'[^>]*>\s*<image[^>]*status="(\d+)"',
    re.IGNORECASE,
)

FETCH_JS = """
async ({url, method, body}) => {
    const opts = {method, headers: {"accept": "application/json, text/plain, */*"}};
    if (body !== null) {
        opts.body = JSON.stringify(body);
        opts.headers["content-type"] = "application/json";
    }
    const resp = await fetch(url, opts);
    const text = await resp.text();
    return {status: resp.status, text};
}
"""


class CheckError(Exception):
    pass


class Blokada(CheckError):
    """HTTP 418 mimo ponowień: Akamai odmówił odpowiedzi. Nie mówi to nic
    o miejscach, więc nie może trafić do raportu jako brak biletów."""


MAX_PROBY_418 = 4  # nawet oficjalny frontend intercity.pl dostaje czasem 418
                    # (sensor/challenge Akamai) przy pierwszej próbie i po prostu ponawia


def fetch(page, url: str, method: str = "GET", body: dict | None = None) -> str:
    for proba in range(1, MAX_PROBY_418 + 1):
        result = page.evaluate(FETCH_JS, {"url": url, "method": method, "body": body})
        if result["status"] == 418 and proba < MAX_PROBY_418:
            time.sleep(1.0 * proba)
            continue
        if result["status"] >= 400:
            rodzaj_bledu = Blokada if result["status"] == 418 else CheckError
            raise rodzaj_bledu(f"{method} {url} -> HTTP {result['status']}: {result['text'][:300]}")
        time.sleep(PAUZA_MIEDZY_ZAPYTANIAMI)
        return result["text"]


def _czas(tekst: str) -> datetime:
    return datetime.strptime(tekst, FORMAT_DATY)


def search_connections(page, trasa: dict, dzien: date) -> list[dict]:
    dzien_str = dzien.isoformat()
    body = {
        "metoda": "wyszukajPolaczenia",
        "wersja": "1.5.20_desktop",
        "url": (
            f"https://ebilet.intercity.pl/wyszukiwanie?dwyj={dzien_str}"
            f"&swyj={trasa['stacja_wyjazdu']}&sprzy={trasa['stacja_przyjazdu']}&time=00%3A00"
            "&przy=0&sprzez=&ticket100=1990&ticket50=&polbez=0"
        ),  # "time" w url to tylko metadana (jak URL frontendu) - dataWyjazdu/dataPrzyjazdu
            # poniżej i tak obejmują całą dobę, nic tu realnie nie filtruje wyników
        "dataWyjazdu": f"{dzien_str} 00:00:00",
        "dataPrzyjazdu": f"{dzien_str} 23:59:59",
        "stacjaWyjazdu": trasa["stacja_wyjazdu"],
        "stacjaPrzyjazdu": trasa["stacja_przyjazdu"],
        "czasNaPrzesiadkeMin": 5,
        "stacjePrzez": [],
        "polaczeniaBezposrednie": 0,
        "polaczeniaNajszybsze": 0,
        "liczbaPolaczen": 0,
        "kategoriePociagow": [],
        "kodyPrzewoznikow": [],
        "rodzajeMiejsc": [],
        "typyMiejsc": [],
        "czasNaPrzesiadkeMax": 1440,
        "braille": 0,
        "liczbaPrzesiadekMax": 2,
        "atrybutyHandlowe": [],
        "urzadzenieNr": 956,
    }
    text = fetch(page, f"{API_BASE}/server/public/endpoint/Pociagi", "POST", body)
    data = json.loads(text)
    if data.get("bledy"):
        raise CheckError(tr("Błąd wyszukiwania połączeń", "Train search failed") + f": {data['bledy']}")
    return data.get("polaczenia", [])


def wybierz_polaczenia_dnia(polaczenia: list[dict]) -> list[dict]:
    """Wszystkie bezpośrednie połączenia (bez przesiadki), bez względu na porę.

    Pole "grm" z wyszukiwarki NIE jest wiarygodnym sygnałem, czy mapa miejsc
    faktycznie istnieje - potwierdzone empirycznie 2026-07-28: IC 2600 miał
    grm=0, a /grm/sklad zwrócił dla niego pełne, poprawne dane (i realna
    strona intercity.pl pokazuje dla niego działającą mapę miejsc). Wcześniejsze
    filtrowanie po grm==1 po cichu gubiło realne połączenia. Zamiast ufać temu
    polu, próbujemy pobrać skład dla KAŻDEGO bezpośredniego połączenia - jeśli
    się nie uda (patrz sprawdz_dzien), traktujemy to jako brak danych dla tego
    konkretnego pociągu, a nie odsiewamy z góry.
    """
    return [
        p["pociagi"][0]
        for p in polaczenia
        if len(p.get("pociagi", [])) == 1  # pomijamy połączenia z przesiadką
    ]


def pobierz_sklad(page, trasa: dict, pociag: dict) -> dict:
    odjazd, przyjazd = _czas(pociag["dataWyjazdu"]), _czas(pociag["dataPrzyjazdu"])
    url = (
        f"{API_BASE}/grm/sklad/wbnet/{pociag['kategoriaPociagu']}/{pociag['nrPociagu']}/"
        f"{przyjazd:%Y%m%d%H%M}/{trasa['grm_stacja_przyjazdu']}/"
        f"{odjazd:%Y%m%d%H%M}/{trasa['grm_stacja_wyjazdu']}"
    )
    return json.loads(fetch(page, url))


def pobierz_miejsca_wagonu(page, trasa: dict, pociag: dict, nr_wagonu: int, schemat: str) -> list[dict]:
    odjazd, przyjazd = _czas(pociag["dataWyjazdu"]), _czas(pociag["dataPrzyjazdu"])
    url = (
        f"{API_BASE}/grm/wagon/svg/wbnet/{pociag['kategoriaPociagu']}/{pociag['nrPociagu']}/"
        f"{nr_wagonu}/{schemat}/{odjazd:%Y%m%d%H%M}/{przyjazd:%Y%m%d%H%M}/"
        f"{trasa['grm_stacja_przyjazdu']}/{trasa['grm_stacja_wyjazdu']}"
    )
    svg_text = fetch(page, url)
    miejsca = []
    for seat_num, klasa, gdzie, _status_tekst, status in SEAT_RE.findall(svg_text):
        miejsca.append({
            "numer": seat_num,
            "klasa": klasa,
            "gdzie": gdzie.strip(),
            "wolne": status == "1",
        })
    return miejsca


def policz_klase(page, trasa: dict, pociag: dict, numery_wagonow: list[int],
                 wagony_schemat: dict, niedostepne: set) -> tuple[int, int]:
    """(wolne, wszystkie) miejsca w danej klasie. Pojemność obejmuje też
    wagony zapełnione w całości - inaczej procent wolnych byłby zawyżony
    właśnie wtedy, gdy pociąg się wyprzedaje."""
    wolne = pojemnosc = 0
    for nr_wagonu in numery_wagonow:
        if nr_wagonu in niedostepne:
            continue
        schemat = wagony_schemat.get(str(nr_wagonu))
        if not schemat:
            continue
        miejsca = pobierz_miejsca_wagonu(page, trasa, pociag, nr_wagonu, schemat)
        pojemnosc += len(miejsca)
        wolne += sum(1 for m in miejsca if m["wolne"])
    return wolne, pojemnosc


def sprawdz_pociag(page, trasa: dict, pociag: dict) -> dict:
    sklad = pobierz_sklad(page, trasa, pociag)
    niedostepne = set(sklad.get("wagonyNiedostepne", []))
    wagony_schemat = sklad.get("wagonySchemat", {})

    wolne_k2, pojemnosc_k2 = policz_klase(
        page, trasa, pociag, sklad.get("klasa2", []), wagony_schemat, niedostepne,
    )
    # klasa 1 sprawdzana tylko awaryjnie - gdy w klasie 2 zero wolnych miejsc
    wolne_k1 = None
    if wolne_k2 == 0:
        wolne_k1, _ = policz_klase(
            page, trasa, pociag, sklad.get("klasa1", []), wagony_schemat, niedostepne,
        )

    return {
        "pociag": pociag,
        "wolne_k2": wolne_k2,
        "pojemnosc_k2": pojemnosc_k2,
        "wolne_k1": wolne_k1,
    }


def sprawdz_dzien(page, trasa: dict, dzien: date, od_godziny: datetime | None) -> dict:
    polaczenia = search_connections(page, trasa, dzien)
    kandydaci = wybierz_polaczenia_dnia(polaczenia)
    if od_godziny:
        kandydaci = [p for p in kandydaci if _czas(p["dataWyjazdu"]) > od_godziny]
    print(f"    -> {trasa['skrot']}: {tr('bezpośrednie połączenia do sprawdzenia', 'direct trains to check')}: {len(kandydaci)}", flush=True)

    pociagi, blad = [], None
    for pociag in kandydaci:
        try:
            pociagi.append(sprawdz_pociag(page, trasa, pociag))
        except Blokada as wyjatek:
            # blokada dotyczy całej sesji, nie tego pociągu - o reszcie dnia nie
            # wiemy nic i nie zgadujemy; bez żadnego pociągu dzień jest nieudany
            if not pociagi:
                raise
            print("    -> " + tr(
                f"blokada przy pociągu {pociag['nrPociagu']}, reszta dnia niesprawdzona: {wyjatek}",
                f"blocked at train {pociag['nrPociagu']}, the rest of the day not checked: {wyjatek}",
            ), flush=True)
            return {"pociagi": pociagi, "blad": None, "blokada": True}
        except CheckError as wyjatek:
            # to konkretne połączenie faktycznie nie ma danych o miejscach -
            # pomijamy TYLKO je, zamiast wywalać cały raport (patrz
            # wybierz_polaczenia_dnia: "grm" nie mówi, czy dane istnieją)
            blad = blad or repr(wyjatek)
            print("    -> " + tr(
                f"pociąg {pociag['nrPociagu']} bez danych o miejscach: {wyjatek}",
                f"no seat data for train {pociag['nrPociagu']}: {wyjatek}",
            ), flush=True)
    # pociągi są, tylko o żadnym nic nie wiemy: to brak danych, a nie "brak bezpośredniego"
    return {"pociagi": pociagi, "blad": None if pociagi else blad, "blokada": False}


MAX_PROBY_GOTO = 3  # strona/API bywają chwilowo wolne lub przeciążone - kilka prób zamiast od razu się poddawać


def zaladuj_strone(context) -> "Page":
    """Otwiera ebilet.intercity.pl z retry - pojedynczy Page.goto czasem
    dostaje Timeout, jeśli strona jest akurat wolna/przeciążona (zaobserwowane
    2026-07-27), a nie ma powodu poddawać się po jednej nieudanej próbie."""
    ostatni_blad = None
    for proba in range(1, MAX_PROBY_GOTO + 1):
        page = context.new_page()
        try:
            page.goto("https://ebilet.intercity.pl/", wait_until="load", timeout=45000)
            page.wait_for_timeout(5000)
            return page
        except Exception as wyjatek:  # noqa: BLE001 - retry na dowolny błąd nawigacji
            ostatni_blad = wyjatek
            page.close()
            if proba < MAX_PROBY_GOTO:
                time.sleep(5.0 * proba)
    raise ostatni_blad


def zbierz_wyniki(trasy: list[str], dni: list[date], teraz: datetime) -> dict[str, dict[date, dict]]:
    """Wyniki per trasa i dzień. Jeden zepsuty dzień (np. timeout) nie kosztuje
    całego raportu - dostaje znacznik błędu; wyjątek lecący na zewnątrz tylko,
    gdy nie udał się ŻADEN dzień (wtedy to awaria, nie pojedynczy zgrzyt)."""
    wyniki: dict[str, dict[date, dict]] = {klucz: {} for klucz in trasy}
    pierwszy_wyjatek = None
    with sync_playwright() as p:
        # headless=False: ebilet.intercity.pl blokuje/zawiesza połączenia
        # z headless Chromium (sprawdzone - także z --headless=new), więc
        # potrzebne jest widoczne okno przeglądarki.
        browser = p.chromium.launch(headless=False, args=["--no-proxy-server"])
        for numer, dzien in enumerate(dni, start=1):
            print(f"[{numer}/{len(dni)}] {tr('sprawdzam', 'checking')} {dzien.isoformat()}...", flush=True)
            if numer > 1:
                time.sleep(PAUZA_MIEDZY_DNIAMI)
            od_godziny = teraz + timedelta(minutes=ZAPAS_ODJAZDU_MIN) if dzien == teraz.date() else None

            context = browser.new_context()
            try:
                # Ładujemy prawdziwą stronę, żeby przejść wyzwanie JS Akamai
                # i dostać świeże, poprawne ciasteczka sensor dla tego dnia.
                page = zaladuj_strone(context)
                for klucz in trasy:
                    wyniki[klucz][dzien] = sprawdz_dzien(page, ROUTES[klucz], dzien, od_godziny)
            except Exception as wyjatek:  # noqa: BLE001 - jeden zepsuty dzień nie może kosztować całego raportu
                pierwszy_wyjatek = pierwszy_wyjatek or wyjatek
                print(f"    -> {tr('brak danych na dzień', 'no data for')} {dzien.isoformat()}: {wyjatek!r}", flush=True)
                for klucz in trasy:
                    wyniki[klucz].setdefault(dzien, {
                        "pociagi": [], "blad": repr(wyjatek), "blokada": isinstance(wyjatek, Blokada),
                    })
            finally:
                context.close()
        browser.close()

    nic_sie_nie_udalo = not any(
        wynik["blad"] is None for dni_trasy in wyniki.values() for wynik in dni_trasy.values()
    )
    if pierwszy_wyjatek and nic_sie_nie_udalo:
        raise pierwszy_wyjatek
    return wyniki


def kolor_zapelnienia(udzial_wolnych: float) -> str:
    """Jeden spójny system barw dla całego raportu - kolor mówi "jak bardzo
    warto kupować" (dużo wolnych = zielono, mało = czerwono). Celowo ten sam,
    jednoznaczny zestaw kwadracików (🟩🟨🟧🟥) wszędzie."""
    if udzial_wolnych >= 0.5:
        return "🟩"
    if udzial_wolnych >= 0.2:
        return "🟨"
    if udzial_wolnych > 0:
        return "🟧"
    return "🟥"


def udzial_pociagu(w: dict) -> float:
    return w["wolne_k2"] / w["pojemnosc_k2"] if w["pojemnosc_k2"] else 0.0


def kolor_pociagu(w: dict) -> str:
    if not w["pojemnosc_k2"]:
        return "⬜"  # brak danych o 2. klasie - nie udajemy, że wiemy
    return kolor_zapelnienia(udzial_pociagu(w))


def najlepszy_pociag(pociagi: list[dict]) -> dict:
    """Pociąg dnia z największym udziałem wolnych miejsc - jeśli da się jechać
    którymkolwiek, to dzień jest "do zrobienia"."""
    return max(pociagi, key=lambda w: (udzial_pociagu(w), w["wolne_k2"]))


def opis_pociagu(w: dict) -> str:
    godzina = _czas(w["pociag"]["dataWyjazdu"]).strftime("%H:%M")
    if w["wolne_k2"] == 0 and w["wolne_k1"]:
        return f"{godzina} 🟥 <i>{tr('tylko 1 kl.', '1st class only')}: {w['wolne_k1']}</i>"
    return f"{godzina} {kolor_pociagu(w)} {w['wolne_k2']}"


def _etykieta_dnia(dzien: date) -> str:
    return f"{dzien_tygodnia(dzien)} {dzien_miesiaca(dzien)}"


def _zostalo(wolne: int, udzial: float) -> str:
    if wolne == 1:
        forma = tr("zostało 1 miejsce", "1 seat left")
    elif 2 <= wolne % 10 <= 4 and not 12 <= wolne % 100 <= 14:
        forma = tr(f"zostały {wolne} miejsca", f"{wolne} seats left")
    else:
        forma = tr(f"zostało {wolne} miejsc", f"{wolne} seats left")
    return f"{forma} ({udzial:.0%} {tr('wolnych', 'free')})"


def _kiedy(za_dni: int) -> str:
    if za_dni == 0:
        return tr("dziś", "today")
    if za_dni == 1:
        return tr("jutro", "tomorrow")
    return tr(f"za {za_dni} dni", f"in {za_dni} days")


def werdykt(trasa: dict, dni_wyniki: dict[date, dict], dni_okazji: set[date], dzis: date) -> tuple[str, str]:
    """Pierwsza linia raportu - odpowiedź na "czy mogę jechać i czy już
    kupować", widoczna w podglądzie powiadomienia. Zwraca (rodzaj, linia).
    Dzisiejszy dzień pomijamy: werdykt służy planowaniu zakupu, a dziś widać
    i tak w sekcji "Najbliższe dni". Dnia przerwanego blokadą nie oceniamy,
    nawet gdy część pociągów sprawdzono: w pozostałych mogą być miejsca."""
    ocenione = []
    zablokowane = 0
    for dzien, wynik in dni_wyniki.items():
        if dzien == dzis:
            continue
        if wynik["blokada"]:
            zablokowane += 1
            continue
        if wynik["blad"] or not wynik["pociagi"]:
            continue
        najlepszy = najlepszy_pociag(wynik["pociagi"])
        kolor = kolor_pociagu(najlepszy)
        if kolor != "⬜":
            ocenione.append((dzien, najlepszy, kolor))

    skrot = trasa["skrot"]
    # święta i dni wokół nich wyprzedają się najszybciej - tam już "żółte"
    # (połowa miejsc zajęta) znaczy "kupuj"
    kupuj = [(d, w) for d, w, k in ocenione if k == "🟧" or (k == "🟨" and d in dni_okazji)]
    wyprzedane = [d for d, _w, k in ocenione if k == "🟥"]
    obserwuj = [d for d, _w, k in ocenione if k == "🟨"]
    if kupuj:
        dzien, w = kupuj[0]
        co = tr("kup bilet na", "buy a ticket for")
        return "kup", f"🔥 {skrot}: {co} {_etykieta_dnia(dzien)} — {_zostalo(w['wolne_k2'], udzial_pociagu(w))}"
    if wyprzedane:
        return "wyprzedane", f"⛔ {skrot}: {_etykieta_dnia(wyprzedane[0])} {tr('wyprzedane', 'is sold out')}"
    if obserwuj:
        return "obserwuj", f"👀 {skrot}: {_etykieta_dnia(obserwuj[0])} — {tr('miejsc ubywa', 'seats are going')}"
    if ocenione and zablokowane:
        jeden = zablokowane == 1
        return "blokada", f"⚠️ {skrot}: " + tr(
            f"miejsc dużo, ale przez blokadę nie sprawdzono {'1 dnia' if jeden else f'{zablokowane} dni'}",
            f"plenty of seats, but {'1 day was' if jeden else f'{zablokowane} days were'} blocked and not checked",
        )
    if ocenione:
        return "spokojnie", f"✅ {skrot}: {tr('miejsc dużo, nic nie goni', 'plenty of seats, no rush')}"
    if zablokowane:
        return "blokada", f"🚫 {skrot}: " + tr(
            "Intercity zablokowało sprawdzanie, dane są niepełne", "Intercity blocked the check, the data is incomplete",
        )
    return "brak", f"⚠️ {skrot}: {tr('brak danych z Intercity', 'no data from Intercity')}"


def najblizszy_wyjazd(dni_wyniki: dict[date, dict]) -> tuple[date, dict] | None:
    """Pierwszy (chronologicznie) pociąg z wolnym miejscem w 2. klasie - czyli
    realna, najbliższa okazja do wyjazdu. W odróżnieniu od werdyktu uwzględnia
    też dzisiaj (odjechane pociągi są odfiltrowane już przy zbieraniu danych)
    i nie ocenia pilności zakupu, tylko mówi "kiedy da się pojechać"."""
    for dzien in sorted(dni_wyniki):
        wynik = dni_wyniki[dzien]
        if wynik["blad"]:
            continue
        for w in sorted(wynik["pociagi"], key=lambda w: _czas(w["pociag"]["dataWyjazdu"])):
            if w["wolne_k2"] > 0:
                return dzien, w
    return None


def formatuj_najblizszy_wyjazd(dni_wyniki: dict[date, dict], dzis: date) -> str | None:
    """Linia "🚆 Najbliższy wyjazd ..." albo None, gdy nie mamy żadnych danych
    (same błędy / brak połączeń) - wtedy nie udajemy, że wiemy."""
    znaleziony = najblizszy_wyjazd(dni_wyniki)
    if znaleziony:
        dzien, w = znaleziony
        godzina = _czas(w["pociag"]["dataWyjazdu"]).strftime("%H:%M")
        za_dni = (dzien - dzis).days
        kiedy = _kiedy(za_dni) if za_dni <= 1 else _etykieta_dnia(dzien)
        # w zablokowanym wcześniejszym dniu też mogły być miejsca
        niepewny = any(d < dzien and wynik["blokada"] for d, wynik in dni_wyniki.items())
        poczatek = tr(
            f"Najbliższy{' znany' if niepewny else ''} wyjazd: {kiedy} o",
            f"Next {'known ' if niepewny else ''}ride: {kiedy} at",
        )
        return (
            f"🚆 {poczatek} {godzina} {kolor_pociagu(w)} "
            f"{_zostalo(w['wolne_k2'], udzial_pociagu(w))}"
        )
    wyniki = dni_wyniki.values()
    if any(not wynik["blad"] and not wynik["blokada"] and wynik["pociagi"] for wynik in wyniki):
        if any(wynik["blokada"] for wynik in wyniki):
            return tr(
                "🚆 Najbliższy wyjazd: brak wolnych miejsc w dniach, które udało się sprawdzić",
                "🚆 Next ride: no free seats on the days that could be checked",
            )
        return tr(
            "🚆 Najbliższy wyjazd: brak wolnych miejsc w sprawdzanych dniach",
            "🚆 Next ride: no free seats on the days checked",
        )
    return None


def werdykt_planu(trasa: dict, dzien: date, wynik: dict | None, dni_okazji: set[date],
                  dzis: date) -> tuple[str | None, str]:
    """Pierwsza linia raportu, gdy użytkownik podał termin ("/jade"): odpowiedź
    o JEGO dniu. Zwraca (rodzaj, linia); rodzaj None = nie ma czego oceniać
    (sprzedaż jeszcze nie ruszyła albo brak danych), więc nie nadpisuje
    smaczku ogólnego werdyktu. wynik None = dzień poza oknem przedsprzedaży."""
    skrot, etykieta = trasa["skrot"], _etykieta_dnia(dzien)
    if wynik is None:
        otwarcie = dzien - timedelta(days=kalendarz.OKNO_PRZEDSPRZEDAZY)
        return None, (
            f"🎯 {skrot}: {etykieta} - {tr('sprzedaż ruszy', 'sales start')} {_kiedy((otwarcie - dzis).days)} "
            f"({dzien_miesiaca(otwarcie)})"
        )
    if wynik["blokada"]:
        return "blokada", f"🚫 {skrot}: " + tr(
            f"Intercity zablokowało sprawdzanie na {etykieta}, dane są niepełne",
            f"Intercity blocked the check for {etykieta}, the data is incomplete",
        )
    if wynik["blad"]:
        return None, f"⚠️ {skrot}: {tr('brak danych na', 'no data for')} {etykieta}"
    if not wynik["pociagi"]:
        return None, f"🎯 {skrot}: {etykieta} - {tr('brak bezpośredniego połączenia', 'no direct train')}"
    najlepszy = najlepszy_pociag(wynik["pociagi"])
    kolor = kolor_pociagu(najlepszy)
    if kolor == "⬜":
        return None, f"⚠️ {skrot}: {tr('brak danych o miejscach na', 'no seat data for')} {etykieta}"
    if kolor == "🟥":
        return "wyprzedane", f"⛔ {skrot}: {etykieta} {tr('wyprzedane', 'is sold out')}"
    if kolor == "🟧" or (kolor == "🟨" and dzien in dni_okazji):
        return "kup", (
            f"🔥 {skrot}: {tr('kup bilet na', 'buy a ticket for')} {etykieta} - "
            f"{_zostalo(najlepszy['wolne_k2'], udzial_pociagu(najlepszy))}"
        )
    if kolor == "🟨":
        return "obserwuj", f"👀 {skrot}: {etykieta} - {tr('miejsc ubywa', 'seats are going')}"
    return "spokojnie", f"✅ {skrot}: " + tr(
        f"na {etykieta} miejsc dużo, nic nie goni", f"plenty of seats for {etykieta}, no rush",
    )


def formatuj_dzien(dzien: date, wynik: dict, dzis: date, swieta: dict[date, str]) -> str:
    etykieta = f"<b>{_etykieta_dnia(dzien)}</b>"
    if dzien in swieta:
        etykieta += f" 🎉 <i>{html.escape(swieto(swieta[dzien]))}</i>"
    if wynik["blokada"]:
        opisy = [opis_pociagu(w) for w in wynik["pociagi"]]
        opisy.append("🚫 <i>" + tr(
            f"blokada, {'reszty ' if opisy else ''}nie sprawdzono", f"blocked, {'the rest ' if opisy else ''}not checked",
        ) + "</i>")
        return f"{etykieta}  " + " · ".join(opisy)
    if wynik["blad"]:
        return f"{etykieta}  ⚠️ <i>{tr('brak danych', 'no data')}</i>"
    if not wynik["pociagi"]:
        komunikat = (
            tr("brak dalszych odjazdów", "no more departures") if dzien == dzis
            else tr("brak bezpośredniego", "no direct train")
        )
        return f"{etykieta}  <i>{komunikat}</i>"
    return f"{etykieta}  " + " · ".join(opis_pociagu(w) for w in wynik["pociagi"])


def formatuj_blok(klucz: str, dni_wyniki: dict[date, dict], dzis: date,
                  swieta: dict[date, str], dni_okazji: set[date],
                  termin: date | None = None) -> tuple[list[str], str]:
    """Blok jednego kierunku. Z terminem ("/jade") jego dzień idzie na górę,
    z własnym werdyktem, a reszta raportu go nie powtarza."""
    trasa = ROUTES[klucz]
    wynik_terminu = dni_wyniki.get(termin) if termin else None
    inne = {d: w for d, w in dni_wyniki.items() if d != termin}
    rodzaj, linia = werdykt(trasa, inne, dni_okazji, dzis)
    najblizsze = {d: w for d, w in inne.items() if (d - dzis).days < kalendarz.NAJBLIZSZE_DNI}
    pozostale = {d: w for d, w in inne.items() if d not in najblizsze}

    wyjazd = formatuj_najblizszy_wyjazd(dni_wyniki, dzis)
    linie = []
    if termin:
        rodzaj_terminu, linia_terminu = werdykt_planu(trasa, termin, wynik_terminu, dni_okazji, dzis)
        linie.append(f"<b>{html.escape(linia_terminu)}</b>")
        if wynik_terminu:
            linie.append(formatuj_dzien(termin, wynik_terminu, dzis, swieta))
        if wyjazd:
            linie.append(wyjazd)
        linie.extend(["", f"<b>{tr('Poza Twoim terminem', 'Apart from your date')}</b>", html.escape(linia)])
        rodzaj = rodzaj_terminu or rodzaj
    else:
        linie.append(f"<b>{html.escape(linia)}</b>")
        if wyjazd:
            linie.append(wyjazd)
    if najblizsze:
        linie.extend(["", f"<b>{tr('Najbliższe dni', 'The next days')}</b>"])
        linie.extend(formatuj_dzien(d, w, dzis, swieta) for d, w in najblizsze.items())
    if pozostale:
        linie.extend(["", f"<b>{tr('Weekendy i święta', 'Weekends and holidays')}</b>"])
        linie.extend(formatuj_dzien(d, w, dzis, swieta) for d, w in pozostale.items())
    return linie, rodzaj


def formatuj_sprzedaz(sprzedaz: list[dict]) -> list[str]:
    linie = [f"<b>🛒 {tr('Sprzedaż rusza', 'Sales start')}</b>"]
    for s in sprzedaz:
        linie.append(
            f"{_kiedy(s['za_dni'])} ({dzien_miesiaca(s['otwarcie'])}) · {html.escape(swieto(s['nazwa']))}: "
            f"{okres(s['od'], s['do'])}"
        )
    return linie


# Krótki komentarz na końcu - dobrany do werdyktu, czysty smaczek (po polsku i po angielsku).
SMACZKI = {
    "kup": [
        ("Sigma rada: kup dziś, bo jutro będziesz negocjować z konduktorem.",
         "Pro tip: buy today, or tomorrow you will be bargaining with the conductor."),
        ("Miejsca topnieją szybciej niż śnieg w marcu.", "Seats are melting faster than snow in March."),
    ],
    "wyprzedane": [
        ("Pełno jak w Twoim kalendarzu. Rozważ inny dzień albo rower.",
         "As full as your calendar. Consider another day, or a bike."),
        ("Zero miejsc, zero wymówek.", "No seats, no excuses."),
    ],
    "obserwuj": [
        ("Jeszcze luz, ale licznik już tyka.", "Still room, but the clock is ticking."),
        ("Nie panikuj, ale nie zwlekaj do ostatniej chwili.", "Do not panic, but do not leave it to the last minute."),
    ],
    "spokojnie": [
        ("Cały wagon niemal dla Ciebie - jak Cast Away, tylko z Intercity zamiast wyspy.",
         "Almost a whole carriage to yourself: Cast Away, with a train instead of an island."),
        ("Nic nie goni. Kup, kiedy zechcesz.", "No rush. Buy whenever you like."),
    ],
}
# Od najpilniejszego; "blokada" jest przed "spokojnie", żeby raport z niepełnymi
# danymi nie kończył się uspokajającym smaczkiem.
RANGA_RODZAJU = ["kup", "wyprzedane", "obserwuj", "blokada", "spokojnie", "brak"]
LEGENDA = (
    "<i>🟩 dużo · 🟨 obserwuj · 🟧 kup teraz · 🟥 brak · liczba = wolne miejsca w 2. klasie</i>",
    "<i>🟩 plenty · 🟨 watch · 🟧 buy now · 🟥 none · number = free 2nd-class seats</i>",
)


def formatuj_raport(trasy: list[str], wyniki: dict[str, dict[date, dict]], dzis: date,
                    opis_lokalizacji: str, sprzedaz: list[dict], termin: date | None = None) -> str:
    ostatni = dzis + timedelta(days=kalendarz.OKNO_PRZEDSPRZEDAZY)
    swieta = kalendarz.swieta_w_zakresie(dzis, ostatni)
    dni_okazji = kalendarz.dni_okazji(dzis, ostatni)
    if termin:  # termin może wypadać poza oknem - święta i okazje liczymy też dla niego
        swieta = swieta | kalendarz.swieta_w_zakresie(termin, termin)
        dni_okazji = dni_okazji | kalendarz.dni_okazji(termin, termin)

    linie = []
    if sprzedaz and sprzedaz[0]["za_dni"] <= 1:
        s = sprzedaz[0]  # start sprzedaży na długi weekend to najpilniejsza wiadomość ze wszystkich
        linie.extend([
            f"🛒 <b>{_kiedy(s['za_dni']).capitalize()} {tr('rusza sprzedaż na', 'sales start for')} "
            f"{html.escape(swieto(s['nazwa']))} ({okres(s['od'], s['do'])}) — {tr('kupuj od razu', 'buy right away')}</b>",
            "",
        ])

    rodzaje = []
    for numer, klucz in enumerate(trasy):
        blok, rodzaj = formatuj_blok(klucz, wyniki[klucz], dzis, swieta, dni_okazji, termin)
        rodzaje.append(rodzaj)
        if numer:
            linie.extend(["", "━━━━━━━━━━━━━━━━━━━━━━", ""])
        linie.extend(blok)

    if sprzedaz:
        linie.extend(["", *formatuj_sprzedaz(sprzedaz)])
    linie.extend(["", tr(*LEGENDA), html.escape(opis_lokalizacji)])

    najpilniejszy = min(rodzaje, key=RANGA_RODZAJU.index)
    if SMACZKI.get(najpilniejszy):
        linie.extend(["", f"<blockquote>{html.escape(tr(*random.choice(SMACZKI[najpilniejszy])))}</blockquote>"])
    return "\n".join(linie)


def wyslij_telegram(tekst: str, uzyj_html: bool = True) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    # Telegram limituje wiadomość do 4096 znaków - w razie potrzeby dzielimy
    # na kawałki po granicach linii, żeby nie przecinać sformatowanego HTML w środku.
    czesci = []
    biezaca = ""
    for linia in tekst.split("\n"):
        if len(biezaca) + len(linia) + 1 > 3900:
            czesci.append(biezaca)
            biezaca = ""
        biezaca += linia + "\n"
    if biezaca.strip():
        czesci.append(biezaca)

    for czesc in czesci:
        dane = {"chat_id": chat_id, "text": czesc}
        if uzyj_html:
            dane["parse_mode"] = "HTML"

        for proba in range(1, 4):
            try:
                resp = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data=dane,
                    timeout=20,
                    proxies={"http": None, "https": None},
                )
                resp.raise_for_status()
                break
            except requests.exceptions.RequestException:
                # przejściowy zonk sieciowy (np. DNS tuż po starcie sieci)
                # nie powinien zgubić całego powiadomienia - kilka prób z przerwą.
                if proba == 3:
                    raise
                time.sleep(5.0 * proba)


def _zamaskuj_sekrety(tekst: str) -> str:
    """Wyjątki z requests zawierają pełny URL, a w nim token bota - nie może
    on trafić ani do logów, ani do wiadomości o błędzie."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    return tekst.replace(token, "***") if token else tekst


# Rozpoznawanie najpopularniejszych błędów, żeby raport na Telegramie mówił
# ludzkim językiem zamiast tylko wypluwać surowy traceback. Nierozpoznany
# błąd i tak dostaje czytelny nagłówek + skrócony traceback w <pre> do debugowania.
def zbuduj_wiadomosc_bledu(wyjatek: Exception, pelny_traceback: str, trasy: list[str]) -> str:
    tekst_wyjatku = _zamaskuj_sekrety(str(wyjatek))

    if isinstance(wyjatek, Blokada):
        opis = tr(
            "🚫 <b>Akamai zablokował zapytanie (HTTP 418)</b>\n"
            "Nie wiadomo, czy są wolne miejsca. "
            "Ochrona antybotowa intercity.pl chwilowo odmówiła dostępu - zdarza się, "
            "zwłaszcza po wielu zapytaniach w krótkim czasie. Kolejne uruchomienie zwykle wraca do normy.",
            "🚫 <b>Akamai blocked the request (HTTP 418)</b>\n"
            "It is not known whether there are free seats. "
            "The bot protection of intercity.pl refused access for a while. It happens, "
            "especially after many requests in a short time. The next run is usually fine.",
        )
    elif isinstance(wyjatek, requests.exceptions.RequestException) or "NameResolutionError" in tekst_wyjatku or "Failed to resolve" in tekst_wyjatku:
        opis = tr(
            "📡 <b>Brak połączenia z siecią</b>\n"
            "Nie udało się połączyć z serwerem (DNS/internet na serwerze chwilowo nie działały). "
            "Raport wróci przy następnym uruchomieniu.",
            "📡 <b>No network connection</b>\n"
            "Could not reach the server (DNS or the internet on the server was down for a moment). "
            "The report will be back on the next run.",
        )
    elif "Timeout" in type(wyjatek).__name__:
        opis = tr(
            "🐢 <b>intercity.pl nie odpowiedziało na czas</b>\n"
            "Strona lub API nie zdążyły odpowiedzieć w limicie czasu - serwer może być przeciążony albo wolny.",
            "🐢 <b>intercity.pl did not answer in time</b>\n"
            "The site or the API did not answer within the time limit. The server may be overloaded or slow.",
        )
    elif isinstance(wyjatek, json.JSONDecodeError):
        opis = tr(
            "🧩 <b>Nieoczekiwana odpowiedź z API</b>\n"
            "Serwer zwrócił coś, czego nie dało się odczytać jako JSON - możliwe, że zmienił się format API.",
            "🧩 <b>Unexpected answer from the API</b>\n"
            "The server returned something that is not JSON. The API format may have changed.",
        )
    else:
        opis = f"❓ <b>{tr('Nieznany błąd', 'Unknown error')}</b>: {html.escape(type(wyjatek).__name__)}: {html.escape(tekst_wyjatku[:200])}"

    nazwy = ", ".join(ROUTES[klucz]["skrot"] for klucz in trasy)
    naglowek = tr(
        f"Sprawdzanie połączeń ({html.escape(nazwy)}) nie powiodło się", f"Checking trains ({html.escape(nazwy)}) failed",
    )
    return (
        f"⚠️ <b>{naglowek}</b>\n\n"
        f"{opis}\n\n"
        f"<pre>{html.escape(pelny_traceback[-800:])}</pre>"
    )


def _parsuj_argumenty() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=tr(
        "Raport dostępności miejsc Intercity Wrocław <-> Kielce.",
        "Report of free seats on Intercity trains, Wrocław <-> Kielce.",
    ))
    parser.add_argument(
        "--dry-run", action="store_true",
        help=tr("wypisz raport zamiast wysyłać go na Telegram; nie zmienia też stanu lokalizacji",
                "print the report instead of sending it to Telegram; does not change the saved location either"),
    )
    parser.add_argument(
        "--kierunek", type=str.upper, default=os.environ.get("INTERCITY_ROUTE") or None,
        help=tr(f"wymuś kierunek ({', '.join(ROUTES)} albo OBA) zamiast wybierać go po lokalizacji",
                f"set the direction ({', '.join(ROUTES)}, or OBA for both) instead of using your location"),
    )
    parser.add_argument(
        "--na", metavar=tr("TERMIN", "DATE"),
        help=tr("termin wyjazdu (np. 27.12, pt, jutro) zamiast zapamiętanego z /jade; do testów",
                "travel date (e.g. 27.12, fri, tomorrow) instead of the one saved with /jade or /go; for testing"),
    )
    args = parser.parse_args()
    if args.na and not plan.parsuj_termin(args.na, datetime.now(kalendarz.STREFA).date()):
        parser.error(tr(f"nie rozumiem terminu {args.na!r}; przykłady: 27.12, pt, jutro",
                        f"cannot read the date {args.na!r}; examples: 27.12, fri, tomorrow"))
    if args.kierunek and args.kierunek not in (*ROUTES, "OBA"):
        parser.error(tr(f"nieznany kierunek {args.kierunek!r}; dostępne:", f"unknown direction {args.kierunek!r}; choose from:")
                     + f" {', '.join(ROUTES)}, OBA")
    return args


def wybierz_trasy(args: argparse.Namespace) -> tuple[list[str], str]:
    """(klucze tras, opis do stopki): wymuszony kierunek albo wg lokalizacji."""
    if args.kierunek == "OBA":
        return list(ROUTES), tr("📍 kierunek wymuszony: oba", "📍 direction set by hand: both")
    if args.kierunek:
        return [args.kierunek], f"📍 {tr('kierunek wymuszony', 'direction set by hand')}: {ROUTES[args.kierunek]['skrot']}"

    stan = lokalizacja.wczytaj_stan()
    if not args.dry_run:  # dry-run nie potwierdza aktualizacji w Telegramie ani nie zapisuje stanu
        try:
            stan = lokalizacja.odswiez_z_telegrama(
                os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"], stan,
            )
            lokalizacja.zapisz_stan(stan)
        except Exception as wyjatek:  # noqa: BLE001 - brak świeżej lokalizacji nie może blokować raportu
            print(
                tr("nie udało się odświeżyć lokalizacji, używam ostatniej znanej: ",
                   "could not refresh the location, using the last known one: ") +
                f"{_zamaskuj_sekrety(repr(wyjatek))}", flush=True,
            )
    return lokalizacja.wybierz_kierunek(stan)


def wybierz_termin(args: argparse.Namespace, dzis: date) -> date | None:
    """Termin wyjazdu: --na albo zapamiętany z komendy /jade (jeśli nie minął)."""
    if args.na:
        return plan.parsuj_termin(args.na, dzis)
    return plan.aktualny(lokalizacja.wczytaj_stan(), dzis)


def main() -> None:
    args = _parsuj_argumenty()
    teraz = datetime.now(kalendarz.STREFA).replace(tzinfo=None)
    dzis = teraz.date()

    trasy = list(ROUTES)
    try:
        trasy, opis_lokalizacji = wybierz_trasy(args)
        termin = wybierz_termin(args, dzis)
        dni = kalendarz.dni_do_sprawdzenia(dzis)
        if termin and termin <= dzis + timedelta(days=kalendarz.OKNO_PRZEDSPRZEDAZY):
            dni = sorted({*dni, termin})  # dalej sprzedaż jeszcze nie ruszyła - nie ma czego pytać
        sprzedaz = kalendarz.sprzedaz_rusza(dzis)
        print(f"{tr('kierunki', 'directions')}: {', '.join(trasy)} | {tr('dni do sprawdzenia', 'days to check')}: {len(dni)}", flush=True)
        wyniki = zbierz_wyniki(trasy, dni, teraz)
        wiadomosc = formatuj_raport(trasy, wyniki, dzis, opis_lokalizacji, sprzedaz, termin)
    except Exception as wyjatek:  # noqa: BLE001 - to ma polecieć na Telegram, nie zniknąć w cronie
        pelny_traceback = _zamaskuj_sekrety(traceback.format_exc())
        print(pelny_traceback, flush=True)
        wiadomosc = zbuduj_wiadomosc_bledu(wyjatek, pelny_traceback, trasy)

    if args.dry_run:
        print(wiadomosc)
        return

    try:
        wyslij_telegram(wiadomosc)
    except requests.exceptions.RequestException as wyjatek:
        # Nawet wysyłka RAPORTU O BŁĘDZIE może chwilowo paść (np. ten sam DNS
        # blip, który spowodował błąd wyżej) - to nie może kończyć się
        # nieobsłużonym wyjątkiem, bo wtedy giniemy bez żadnego śladu poza logiem.
        print(f"❌ {tr('Nie udało się wysłać raportu na Telegram', 'Could not send the report to Telegram')}: {_zamaskuj_sekrety(str(wyjatek))}", flush=True)
        return

    print(wiadomosc)


if __name__ == "__main__":
    sys.exit(main())
