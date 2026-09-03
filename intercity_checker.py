#!/usr/bin/env python3
"""
Sprawdza wolne miejsca na WSZYSTKICH bezpośrednich połączeniach (bez
przesiadki) dla wybranej trasy (patrz ROUTES/INTERCITY_ROUTE poniżej -
domyślnie Wrocław Główny -> Kielce), dla 7 kolejnych dni (od jutra), i
wysyła jeden zbiorczy raport na Telegram, podzielony dzień po dniu. Bez
filtrowania po godzinie ani po polu "grm" z wyszukiwarki - to pole okazało
się niewiarygodne (potwierdzone empirycznie 2026-07-28: pociąg z grm=0 miał
w pełni działającą mapę miejsc), więc próbujemy pobrać skład dla KAŻDEGO
bezpośredniego połączenia i dopiero brak odpowiedzi z /grm/sklad traktujemy
jako realny brak danych (patrz wybierz_polaczenia_dnia). Klasa 2 sprawdzana
zawsze, klasa 1 tylko awaryjnie - gdy w klasie 2 brak wolnych miejsc. Błędy
lecą na Telegram jako czytelny opis (patrz zbuduj_wiadomosc_bledu) zamiast
surowego tracebacku.

api-gateway.intercity.pl stoi za Akamai Bot Manager - zwykłe zapytania HTTP
(bez prawdziwego środowiska przeglądarki) dostają 418 "I'm a teapot", a nawet
headless Chromium (także --headless=new) jest blokowany/zawieszany na
ebilet.intercity.pl. Dlatego wszystkie zapytania do intercity.pl wykonujemy
jako fetch() z wnętrza prawdziwego, WIDOCZNEGO okna Chromium (Playwright,
headless=False) - dopiero po jednym przejściu strony mamy poprawne
ciasteczka/sensor Akamai, których używają wszystkie kolejne zapytania w tej
samej sesji. Telegram nie ma takiej ochrony, więc tam zwykłe requests.

Ten sam skrypt obsługuje dwie relacje (patrz ROUTES) - uruchomiony dwa razy
dziennie o różnych porach, dla dwóch różnych tras, pełni też rolę heartbeatu:
dwa oddzielne powiadomienia w ciągu doby potwierdzają, że automatyzacja żyje.

Konfiguracja przez zmienne środowiskowe:
    TELEGRAM_BOT_TOKEN
    TELEGRAM_CHAT_ID
    INTERCITY_ROUTE   - "WRO_KLC" (domyślnie) albo "KLC_WRO", patrz ROUTES

Użycie:
    pip install playwright requests
    playwright install chromium
    TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 intercity_checker.py
    TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... INTERCITY_ROUTE=KLC_WRO python3 intercity_checker.py
"""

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

API_BASE = "https://api-gateway.intercity.pl"

# Kody EVA/IBNR (wyszukiwarka połączeń) są ogólnodostępne i wymienne wprost
# przy odwróceniu kierunku. Kody GRM ("wbnet", podsystem rezerwacji miejsc)
# zostały pierwotnie ustalone przez przechwycenie ruchu (intercity_sniff.py)
# tylko dla relacji Wrocław Główny -> Kielce; hipoteza, że to kody per-stacja
# (nie per-relacja) i że dla KLC_WRO wystarczy zamienić je rolami, została
# potwierdzona ręcznie 2026-07-21 na pociągu IC 2606 Kielce->Wrocław (07:12,
# ED74, grm=1) - pobierz_sklad() zwrócił prawdziwy skład wagonów, a parsowanie
# SVG poprawnie wykryło 46 miejsc w wagonie 2 (wolne/zajęte, numer, okno/
# korytarz). Jeśli mimo to kiedyś pojawi się CheckError na tym torze, to
# oznacza że coś się zmieniło po stronie API - zweryfikuj ponownie przez
# sniffing wyszukiwania Kielce -> Wrocław.
# Wcześniej obie trasy miały próg "osiągalności" (np. "dopiero od 16:00" dla
# wieczornej), ale to okazało się kruche: dla KLC_WRO próg przeklejony z trasy
# wieczornej wycinał codziennie jedyny realny pociąg (IC 2606, 07:12), dając
# pozorne "0 miejsc" przez tydzień (zdiagnozowane 2026-07-27). Na życzenie
# użytkownika ("olej okno godzinowe") usunięte całkowicie dla obu tras - liczy
# się każde bezpośrednie połączenie, bez względu na porę (i bez ufania polu
# "grm" z wyszukiwarki - patrz wybierz_polaczenia_dnia).
ROUTES = {
    "WRO_KLC": {
        "nazwa": "Wrocław Główny ⟶ Kielce",
        "stacja_wyjazdu": 5100069,     # Wrocław Główny (kod EVA/IBNR)
        "stacja_przyjazdu": 5100022,   # Kielce Główne (kod EVA/IBNR)
        "grm_stacja_wyjazdu": "5100044",
        "grm_stacja_przyjazdu": "5100143",
    },
    "KLC_WRO": {
        "nazwa": "Kielce ⟶ Wrocław Główny",
        "stacja_wyjazdu": 5100022,     # Kielce Główne (kod EVA/IBNR)
        "stacja_przyjazdu": 5100069,   # Wrocław Główny (kod EVA/IBNR)
        "grm_stacja_wyjazdu": "5100143",    # zweryfikowane empirycznie 2026-07-21
        "grm_stacja_przyjazdu": "5100044",  # zweryfikowane empirycznie 2026-07-21
    },
}

_ROUTE_KEY = os.environ.get("INTERCITY_ROUTE", "WRO_KLC")
try:
    _ROUTE = ROUTES[_ROUTE_KEY]
except KeyError:
    raise ValueError(
        f"Nieznana trasa INTERCITY_ROUTE={_ROUTE_KEY!r}. Dostępne: {', '.join(ROUTES)}"
    ) from None

NAZWA_TRASY = _ROUTE["nazwa"]
STACJA_WYJAZDU = _ROUTE["stacja_wyjazdu"]
STACJA_PRZYJAZDU = _ROUTE["stacja_przyjazdu"]
GRM_STACJA_WYJAZDU = _ROUTE["grm_stacja_wyjazdu"]
GRM_STACJA_PRZYJAZDU = _ROUTE["grm_stacja_przyjazdu"]

DNI_DO_PRZODU = 7
MAX_MIEJSC_W_LINII = 12  # ile numerów miejsc pokazać zanim zwiniemy do "+N"
PAUZA_MIEDZY_ZAPYTANIAMI = 0.5  # sekundy - żeby nie walić API seriami
PAUZA_MIEDZY_DNIAMI = 2.0  # sekundy - przerwa przed startem sesji dla kolejnego dnia

# api-gateway.intercity.pl (Akamai Bot Manager) czasem odpowiada 418 na
# pierwszą próbę danego zapytania jako sensor/challenge - potwierdzone, że
# nawet oficjalny frontend intercity.pl dostaje to i po prostu automatycznie
# ponawia (patrz MAX_PROBY_418 / fetch() poniżej). Ale samo retry nie
# wystarcza: "ryzyko" narasta też w obrębie CAŁEJ sesji/ciasteczka wraz z
# liczbą zapytań - test na 7 dni w jednej sesji padał na piątym dniu mimo
# retry. Dlatego każdy dzień dostaje własny, świeży kontekst przeglądarki.

DNI_TYGODNIA = ["PON", "WT", "ŚR", "CZW", "PT", "SOB", "NDZ"]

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


MAX_PROBY_418 = 4  # nawet oficjalny frontend intercity.pl dostaje czasem 418
                    # (sensor/challenge Akamai) przy pierwszej próbie i po prostu ponawia


def fetch(page, url: str, method: str = "GET", body: dict | None = None) -> str:
    for proba in range(1, MAX_PROBY_418 + 1):
        result = page.evaluate(FETCH_JS, {"url": url, "method": method, "body": body})
        if result["status"] == 418 and proba < MAX_PROBY_418:
            time.sleep(1.0 * proba)
            continue
        if result["status"] >= 400:
            raise CheckError(f"{method} {url} -> HTTP {result['status']}: {result['text'][:300]}")
        time.sleep(PAUZA_MIEDZY_ZAPYTANIAMI)
        return result["text"]


def search_connections(page, dzien: date) -> list[dict]:
    dzien_str = dzien.isoformat()
    body = {
        "metoda": "wyszukajPolaczenia",
        "wersja": "1.5.20_desktop",
        "url": (
            f"https://ebilet.intercity.pl/wyszukiwanie?dwyj={dzien_str}"
            f"&swyj={STACJA_WYJAZDU}&sprzy={STACJA_PRZYJAZDU}&time=00%3A00"
            "&przy=0&sprzez=&ticket100=1990&ticket50=&polbez=0"
        ),  # "time" w url to tylko metadana (jak URL frontendu) - dataWyjazdu/dataPrzyjazdu
            # poniżej i tak obejmują całą dobę, nic tu realnie nie filtruje wyników
        "dataWyjazdu": f"{dzien_str} 00:00:00",
        "dataPrzyjazdu": f"{dzien_str} 23:59:59",
        "stacjaWyjazdu": STACJA_WYJAZDU,
        "stacjaPrzyjazdu": STACJA_PRZYJAZDU,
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
        raise CheckError(f"Błąd wyszukiwania połączeń: {data['bledy']}")
    return data.get("polaczenia", [])


def wybierz_polaczenia_dnia(polaczenia: list[dict]) -> list[dict]:
    """Wszystkie bezpośrednie połączenia (bez przesiadki), bez względu na porę.

    Pole "grm" z wyszukiwarki NIE jest wiarygodnym sygnałem, czy mapa miejsc
    faktycznie istnieje - potwierdzone empirycznie 2026-07-28: IC 2600 miał
    grm=0, a /grm/sklad zwrócił dla niego pełne, poprawne dane (i realna
    strona intercity.pl pokazuje dla niego działającą mapę miejsc). Wcześniejsze
    filtrowanie po grm==1 po cichu gubiło realne połączenia. Zamiast ufać temu
    polu, próbujemy pobrać skład dla KAŻDEGO bezpośredniego połączenia - jeśli
    się nie uda (patrz sprawdz_pociag w main()), traktujemy to jako brak danych
    dla tego konkretnego pociągu, a nie odsiewamy z góry.
    """
    return [
        p["pociagi"][0]
        for p in polaczenia
        if len(p.get("pociagi", [])) == 1  # pomijamy połączenia z przesiadką
    ]


def pobierz_sklad(page, pociag: dict) -> dict:
    odjazd = datetime.strptime(pociag["dataWyjazdu"], "%Y-%m-%d %H:%M:%S")
    przyjazd = datetime.strptime(pociag["dataPrzyjazdu"], "%Y-%m-%d %H:%M:%S")
    url = (
        f"{API_BASE}/grm/sklad/wbnet/{pociag['kategoriaPociagu']}/{pociag['nrPociagu']}/"
        f"{przyjazd:%Y%m%d%H%M}/{GRM_STACJA_PRZYJAZDU}/"
        f"{odjazd:%Y%m%d%H%M}/{GRM_STACJA_WYJAZDU}"
    )
    return json.loads(fetch(page, url))


def pobierz_miejsca_wagonu(page, pociag: dict, nr_wagonu: int, schemat: str) -> tuple[list[dict], str]:
    odjazd = datetime.strptime(pociag["dataWyjazdu"], "%Y-%m-%d %H:%M:%S")
    przyjazd = datetime.strptime(pociag["dataPrzyjazdu"], "%Y-%m-%d %H:%M:%S")
    url = (
        f"{API_BASE}/grm/wagon/svg/wbnet/{pociag['kategoriaPociagu']}/{pociag['nrPociagu']}/"
        f"{nr_wagonu}/{schemat}/{odjazd:%Y%m%d%H%M}/{przyjazd:%Y%m%d%H%M}/"
        f"{GRM_STACJA_PRZYJAZDU}/{GRM_STACJA_WYJAZDU}"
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
    return miejsca, svg_text


def pobierz_wolne_dla_wagonow(page, pociag: dict, numery_wagonow: list[int],
                              wagony_schemat: dict, niedostepne: set) -> list[dict]:
    wynik = []
    for nr_wagonu in numery_wagonow:
        if nr_wagonu in niedostepne:
            continue
        schemat = wagony_schemat.get(str(nr_wagonu))
        if not schemat:
            continue
        miejsca, svg_text = pobierz_miejsca_wagonu(page, pociag, nr_wagonu, schemat)
        wolne = [m["numer"] for m in miejsca if m["wolne"]]
        if wolne:
            wynik.append({
                "wagon": nr_wagonu,
                "klasa": miejsca[0]["klasa"] if miejsca else "?",
                "wolne_miejsca": wolne,
                "svg": svg_text,  # do wizualnej mapy miejsc, patrz renderuj_mape_pociagu()
            })
    return wynik


def sprawdz_pociag(page, pociag: dict) -> dict:
    sklad = pobierz_sklad(page, pociag)
    niedostepne = set(sklad.get("wagonyNiedostepne", []))
    wagony_schemat = sklad.get("wagonySchemat", {})

    wagony_klasa2 = pobierz_wolne_dla_wagonow(
        page, pociag, sklad.get("klasa2", []), wagony_schemat, niedostepne,
    )
    total_klasa2 = sum(len(w["wolne_miejsca"]) for w in wagony_klasa2)

    # klasa 1 sprawdzana tylko awaryjnie - gdy w klasie 2 zero wolnych miejsc
    wagony_klasa1 = []
    if total_klasa2 == 0:
        wagony_klasa1 = pobierz_wolne_dla_wagonow(
            page, pociag, sklad.get("klasa1", []), wagony_schemat, niedostepne,
        )

    return {
        "pociag": pociag,
        # "pojazdNazwa" bywa nieobecne (np. jednostki ED74 zwracają tylko
        # "pojazdTyp") - stąd fallback, żeby raport nie pokazywał pustki.
        "pojazd": sklad.get("pojazdNazwa") or sklad.get("pojazdTyp", ""),
        "klasa2": wagony_klasa2,
        "klasa1_awaryjnie": wagony_klasa1,
    }


def wskaznik(total: int) -> str:
    if total == 0:
        return "🔴"
    if total < 5:
        return "🟡"
    return "🟢"


def skroc_miejsca(numery: list[str]) -> str:
    if len(numery) > MAX_MIEJSC_W_LINII:
        pokazane = ", ".join(numery[:MAX_MIEJSC_W_LINII])
        return f"{pokazane} <i>+{len(numery) - MAX_MIEJSC_W_LINII}</i>"
    return ", ".join(numery)


def formatuj_dzien(dzien: date, wyniki: list[dict]) -> list[str]:
    nazwa_dnia = DNI_TYGODNIA[dzien.weekday()]
    naglowek = f"📅 <b>{nazwa_dnia} {dzien:%d.%m}</b>"

    if not wyniki:
        return [naglowek, "   <i>— brak bezpośrednich połączeń z mapą miejsc —</i>"]

    linie = [naglowek]
    for w in wyniki:
        p = w["pociag"]
        odjazd = datetime.strptime(p["dataWyjazdu"], "%Y-%m-%d %H:%M:%S")
        przyjazd = datetime.strptime(p["dataPrzyjazdu"], "%Y-%m-%d %H:%M:%S")
        linie.append(
            f"   🚄 <b>{p['kategoriaPociagu']} {p['nrPociagu']}</b> {w['pojazd']}"
            f"  <code>{odjazd:%H:%M}→{przyjazd:%H:%M}</code>"
        )

        total_k2 = sum(len(x["wolne_miejsca"]) for x in w["klasa2"])
        linie.append(f"      {wskaznik(total_k2)} klasa 2: <b>{total_k2}</b> wolnych")
        for wg in w["klasa2"]:
            linie.append(f"        ↳ wagon {wg['wagon']}: <code>{skroc_miejsca(wg['wolne_miejsca'])}</code>")

        if w["klasa1_awaryjnie"]:
            total_k1 = sum(len(x["wolne_miejsca"]) for x in w["klasa1_awaryjnie"])
            linie.append(f"      ⚠️ <i>klasa 1 (awaryjnie)</i>: <b>{total_k1}</b> wolnych")
            for wg in w["klasa1_awaryjnie"]:
                linie.append(f"        ↳ wagon {wg['wagon']}: <code>{skroc_miejsca(wg['wolne_miejsca'])}</code>")
    return linie


def _wolne_w_wyniku(w: dict) -> int:
    total_k2 = sum(len(x["wolne_miejsca"]) for x in w["klasa2"])
    total_k1 = sum(len(x["wolne_miejsca"]) for x in w["klasa1_awaryjnie"])
    return total_k2 + total_k1


# "Sigma" porady i złośliwe komentarze do liczby wolnych miejsc w tygodniu -
# czysty smaczek, dobierany losowo w zależności od tego, jak nisko/wysoko
# wypadła pula (patrz smaczek() poniżej).
SMACZKI_ZERO = [
    "0 wolnych miejsc w całym tygodniu. Sigma rada: kup bilet stojący i przeżyj to jak twardziel.",
    "Pociąg pełny jak Twój kalendarz. Powodzenia w negocjacjach z konduktorem.",
    "Zero miejsc, zero wymówek - czas rozważyć rower.",
]
SMACZKI_MALO = [
    "Kilka miejsc jest, ale to nie znaczy, że będzie wygodnie. Sigma rada: usiądź plecami do kierunku jazdy, to loteria życia.",
    "Miejsce się znajdzie, ale nie licz na komfort - to nie salonka.",
    "Jest miejsce. Nie pytaj sąsiada o zgodę na okno, po prostu usiądź pierwszy.",
]
SMACZKI_DUZO = [
    "Cały wagon niemal dla Ciebie - jak Cast Away, tylko z Intercity zamiast wyspy.",
    "Tyle wolnych miejsc, że nawet Twoja niezdecydowanie może w końcu wygrać.",
    "Sigma rada: usiądź przy oknie, patrz w dal i udawaj, że masz plany na życie.",
]


def smaczek(total_tygodniowo: int) -> str:
    if total_tygodniowo == 0:
        pula = SMACZKI_ZERO
    elif total_tygodniowo < 30:
        pula = SMACZKI_MALO
    else:
        pula = SMACZKI_DUZO
    return random.choice(pula)


def formatuj_raport(dni_wyniki: list[tuple[date, list[dict]]]) -> str:
    total_tygodniowo = sum(_wolne_w_wyniku(w) for _, wyniki in dni_wyniki for w in wyniki)

    linie = [
        "━━━━━━━━━━━━━━━━━━━━━━",
        "🚄 <b>INTERCITY SNIFFER</b> · raport 7-dniowy",
        NAZWA_TRASY,
        f"🎯 W tym tygodniu łącznie: <b>{total_tygodniowo}</b> wolnych miejsc",
        "━━━━━━━━━━━━━━━━━━━━━━",
        "",
    ]
    for dzien, wyniki in dni_wyniki:
        linie.extend(formatuj_dzien(dzien, wyniki))
        linie.append("")
    linie.append(f"<blockquote>{smaczek(total_tygodniowo)}</blockquote>")
    return "\n".join(linie).rstrip()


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
                # przejściowy zonk sieciowy (np. DNS tuż po przebudzeniu Maca)
                # nie powinien zgubić całego powiadomienia - kilka prób z przerwą.
                if proba == 3:
                    raise
                time.sleep(5.0 * proba)


def wyslij_zdjecie_telegram(dane_obrazu: bytes, podpis: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    for proba in range(1, 4):
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": chat_id, "caption": podpis[:1024]},
                files={"photo": ("mapa_miejsc.png", dane_obrazu, "image/png")},
                timeout=30,
                proxies={"http": None, "https": None},
            )
            resp.raise_for_status()
            return
        except requests.exceptions.RequestException:
            if proba == 3:
                raise
            time.sleep(5.0 * proba)


def renderuj_mape_pociagu(context, wagony: list[dict], tytul: str) -> bytes:
    """Składa surowe SVG mapy miejsc (dokładnie te, które pokazuje prawdziwa
    strona intercity.pl - okna, korytarz, WC, bagaż/rowery) z kilku wagonów
    w jeden obrazek PNG, renderując je w tej samej (już zalogowanej sesją
    Akamai) przeglądarce. SVG odwołuje się do zewnętrznych ikon miejsc
    (img.intercity.pl/grm/*.png) - stąd wait_for_load_state, żeby zdążyły
    się doładować przed zrzutem ekranu."""
    czesci = [
        "<!DOCTYPE html><html><head><style>",
        "body{margin:0;padding:14px;font-family:sans-serif;background:#fff}",
        "svg{display:block;margin-bottom:14px}",
        ".tytul{font-size:16px;font-weight:700;margin-bottom:12px;color:#111}",
        ".etykieta{font-size:12px;color:#555;margin:4px 0}",
        "</style></head><body>",
        f'<div class="tytul">{html.escape(tytul)}</div>',
    ]
    for wg in wagony:
        czesci.append(f'<div class="etykieta">Wagon {wg["wagon"]} (kl. {wg["klasa"]})</div>')
        czesci.append(wg["svg"])
    czesci.append("</body></html>")

    strona = context.new_page()
    try:
        strona.set_content("".join(czesci))
        strona.wait_for_load_state("networkidle", timeout=15000)
        return strona.screenshot(full_page=True)
    finally:
        strona.close()


def wyslij_mape_pociagu(context, wynik: dict, dzien: date) -> None:
    """Renderuje i wysyła obrazek mapy miejsc dla jednego pociągu (klasa 2,
    a jeśli tam pusto - klasa 1 awaryjnie, zgodnie z tym co i tak pokazuje
    tekstowy raport). Nic nie wysyła, jeśli oba są puste (brak wolnych miejsc
    w ogóle) - nie ma czego pokazywać."""
    wagony = wynik["klasa2"] or wynik["klasa1_awaryjnie"]
    if not wagony:
        return

    p = wynik["pociag"]
    odjazd = datetime.strptime(p["dataWyjazdu"], "%Y-%m-%d %H:%M:%S")
    przyjazd = datetime.strptime(p["dataPrzyjazdu"], "%Y-%m-%d %H:%M:%S")
    nazwa_dnia = DNI_TYGODNIA[dzien.weekday()]
    tytul = (
        f"{nazwa_dnia} {dzien:%d.%m} · {p['kategoriaPociagu']} {p['nrPociagu']} {wynik['pojazd']} "
        f"· {odjazd:%H:%M}→{przyjazd:%H:%M}"
    )
    png = renderuj_mape_pociagu(context, wagony, tytul)
    wyslij_zdjecie_telegram(png, tytul)


# Rozpoznawanie najpopularniejszych błędów, żeby raport na Telegramie mówił
# ludzkim językiem zamiast tylko wypluwać surowy traceback. Nierozpoznany
# błąd i tak dostaje czytelny nagłówek + skrócony traceback w <pre> do debugowania.
def zbuduj_wiadomosc_bledu(wyjatek: Exception, pelny_traceback: str) -> str:
    tekst_wyjatku = str(wyjatek)

    if isinstance(wyjatek, CheckError) and "418" in tekst_wyjatku:
        opis = (
            "🚫 <b>Akamai zablokował zapytanie (HTTP 418)</b>\n"
            "Ochrona antybotowa intercity.pl chwilowo odmówiła dostępu - zdarza się, "
            "zwłaszcza po wielu zapytaniach w krótkim czasie. Kolejne uruchomienie zwykle wraca do normy."
        )
    elif isinstance(wyjatek, requests.exceptions.RequestException) or "NameResolutionError" in tekst_wyjatku or "Failed to resolve" in tekst_wyjatku:
        opis = (
            "📡 <b>Brak połączenia z siecią</b>\n"
            "Nie udało się połączyć z serwerem (DNS/internet na tym Macu chwilowo nie działały). "
            "Sprawdź Wi-Fi - raport wróci przy następnym uruchomieniu."
        )
    elif "Timeout" in type(wyjatek).__name__:
        opis = (
            "🐢 <b>intercity.pl nie odpowiedziało na czas</b>\n"
            "Strona lub API nie zdążyły odpowiedzieć w limicie czasu - serwer może być przeciążony albo wolny."
        )
    elif isinstance(wyjatek, json.JSONDecodeError):
        opis = (
            "🧩 <b>Nieoczekiwana odpowiedź z API</b>\n"
            "Serwer zwrócił coś, czego nie dało się odczytać jako JSON - możliwe, że zmienił się format API."
        )
    else:
        opis = f"❓ <b>Nieznany błąd</b>: {html.escape(type(wyjatek).__name__)}: {html.escape(tekst_wyjatku[:200])}"

    return (
        f"⚠️ <b>Sprawdzanie połączeń {html.escape(NAZWA_TRASY)} nie powiodło się</b>\n\n"
        f"{opis}\n\n"
        f"<pre>{html.escape(pelny_traceback[-800:])}</pre>"
    )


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


def main() -> None:
    try:
        with sync_playwright() as p:
            # headless=False: ebilet.intercity.pl blokuje/zawiesza połączenia
            # z headless Chromium (sprawdzone - także z --headless=new), więc
            # potrzebne jest widoczne okno przeglądarki.
            browser = p.chromium.launch(headless=False, args=["--no-proxy-server"])

            dni_wyniki = []
            for offset in range(1, DNI_DO_PRZODU + 1):
                dzien = date.today() + timedelta(days=offset)
                print(f"[{offset}/{DNI_DO_PRZODU}] sprawdzam {dzien.isoformat()}...", flush=True)
                if offset > 1:
                    time.sleep(PAUZA_MIEDZY_DNIAMI)

                context = browser.new_context()
                # Ładujemy prawdziwą stronę, żeby przejść wyzwanie JS Akamai
                # i dostać świeże, poprawne ciasteczka sensor dla tego dnia.
                page = zaladuj_strone(context)

                polaczenia = search_connections(page, dzien)
                kandydaci = wybierz_polaczenia_dnia(polaczenia)
                print(f"    -> {len(kandydaci)} bezpośrednich połączeń do sprawdzenia", flush=True)
                wyniki = []
                for pociag in kandydaci:
                    try:
                        wynik = sprawdz_pociag(page, pociag)
                    except CheckError as wyjatek:
                        # "grm" z wyszukiwarki nie jest wiarygodne (patrz
                        # wybierz_polaczenia_dnia), więc próbujemy każde
                        # bezpośrednie połączenie - to konkretne faktycznie
                        # nie ma danych o miejscach, pomijamy TYLKO jego,
                        # zamiast wywalać cały raport na resztę dni.
                        print(f"    -> pociąg {pociag['nrPociagu']} bez danych o miejscach: {wyjatek}", flush=True)
                        continue
                    wyniki.append(wynik)
                    try:
                        wyslij_mape_pociagu(context, wynik, dzien)
                    except Exception as wyjatek:  # noqa: BLE001 - obrazek to dodatek, brak jednego nie może zepsuć raportu
                        print(f"    -> nie udało się wysłać mapy miejsc dla pociągu {pociag['nrPociagu']}: {wyjatek}", flush=True)
                dni_wyniki.append((dzien, wyniki))
                context.close()

            browser.close()
        wiadomosc = formatuj_raport(dni_wyniki)
    except Exception as wyjatek:  # noqa: BLE001 - to ma polecieć na Telegram, nie zniknąć w cronie
        pelny_traceback = traceback.format_exc()
        print(pelny_traceback, flush=True)
        wiadomosc = zbuduj_wiadomosc_bledu(wyjatek, pelny_traceback)

    try:
        wyslij_telegram(wiadomosc)
    except requests.exceptions.RequestException as wyjatek:
        # Nawet wysyłka RAPORTU O BŁĘDZIE może chwilowo paść (np. ten sam DNS
        # blip, który spowodował błąd wyżej) - to nie może kończyć się
        # nieobsłużonym wyjątkiem, bo wtedy giniemy bez żadnego śladu poza logiem.
        print(f"❌ Nie udało się wysłać raportu na Telegram: {wyjatek}", flush=True)
        return

    print(wiadomosc)


if __name__ == "__main__":
    sys.exit(main())
