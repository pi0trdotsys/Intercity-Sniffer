import json
import random
from argparse import Namespace
from datetime import date

import pytest
import requests

import intercity_checker as ic
import lokalizacja


def pociag(godzina="07:12", wolne_k2=0, pojemnosc_k2=0, wolne_k1=None):
    return {
        "pociag": {"dataWyjazdu": f"2026-12-05 {godzina}:00"},
        "wolne_k2": wolne_k2,
        "pojemnosc_k2": pojemnosc_k2,
        "wolne_k1": wolne_k1,
    }


def dzien(*pociagi, blad=False):
    return {"pociagi": list(pociagi), "blad": blad}


ZIELONY = pociag(wolne_k2=80, pojemnosc_k2=100)
ZOLTY = pociag(wolne_k2=30, pojemnosc_k2=100)
POMARANCZOWY = pociag(wolne_k2=5, pojemnosc_k2=100)
CZERWONY = pociag(wolne_k2=0, pojemnosc_k2=100)
BEZ_DANYCH = pociag(wolne_k2=0, pojemnosc_k2=0)


# --- trasy ---------------------------------------------------------------

def test_trasy_sa_swoim_odwroceniem():
    wro, klc = ic.ROUTES["WRO_KLC"], ic.ROUTES["KLC_WRO"]
    assert wro["stacja_wyjazdu"] == klc["stacja_przyjazdu"]
    assert wro["stacja_przyjazdu"] == klc["stacja_wyjazdu"]
    assert wro["grm_stacja_wyjazdu"] == klc["grm_stacja_przyjazdu"]
    assert wro["grm_stacja_przyjazdu"] == klc["grm_stacja_wyjazdu"]


def test_kierunki_z_lokalizacji_wskazuja_istniejace_trasy():
    assert set(lokalizacja.KIERUNKI.values()) <= set(ic.ROUTES)


# --- połączenia i parser miejsc --------------------------------------------

def test_wybierz_polaczenia_dnia_pomija_przesiadki():
    bezposredni = {"nrPociagu": 1}
    polaczenia = [
        {"pociagi": [bezposredni]},
        {"pociagi": [{"nrPociagu": 2}, {"nrPociagu": 3}]},  # przesiadka
        {"pociagi": []},
        {},
    ]
    assert ic.wybierz_polaczenia_dnia(polaczenia) == [bezposredni]


def test_seat_re_czyta_numer_klase_miejsce_i_status():
    svg = (
        '<g class="seat" aria-label="Miejsce 12 klasa 2, przy oknie, Wolne"><image status="1"/></g>'
        '<g aria-label="Miejsce 13 klasa 2, korytarz, Niedostepne dla rezerwacji" id="x">'
        '<image href="a.png" status="0"/></g>'
    )
    wynik = ic.SEAT_RE.findall(svg)
    assert wynik == [
        ("12", "2", "przy oknie", "Wolne", "1"),
        ("13", "2", "korytarz", "Niedostepne", "0"),
    ]


def test_czas_parsuje_format_api():
    assert ic._czas("2026-12-05 07:12:00").strftime("%H:%M") == "07:12"


# --- kolory i opisy ---------------------------------------------------------

@pytest.mark.parametrize(
    "udzial, kolor",
    [(1.0, "🟩"), (0.5, "🟩"), (0.49, "🟨"), (0.2, "🟨"), (0.19, "🟧"), (0.01, "🟧"), (0, "🟥")],
)
def test_kolor_zapelnienia(udzial, kolor):
    assert ic.kolor_zapelnienia(udzial) == kolor


def test_udzial_i_kolor_pociagu():
    assert ic.udzial_pociagu(pociag(wolne_k2=25, pojemnosc_k2=100)) == 0.25
    assert ic.udzial_pociagu(BEZ_DANYCH) == 0.0
    assert ic.kolor_pociagu(BEZ_DANYCH) == "⬜"
    assert ic.kolor_pociagu(ZIELONY) == "🟩"


def test_najlepszy_pociag_wybiera_najwiekszy_udzial_a_przy_remisie_wiecej_miejsc():
    maly = pociag("06:00", wolne_k2=10, pojemnosc_k2=20)  # 50%
    duzy = pociag("08:00", wolne_k2=50, pojemnosc_k2=100)  # 50%, więcej miejsc
    gorszy = pociag("09:00", wolne_k2=10, pojemnosc_k2=100)
    assert ic.najlepszy_pociag([maly, gorszy, duzy]) is duzy


def test_opis_pociagu():
    assert ic.opis_pociagu(pociag("07:12", 30, 100)) == "07:12 🟨 30"
    assert ic.opis_pociagu(pociag("07:12", 0, 100, wolne_k1=4)) == "07:12 🟥 <i>tylko 1 kl.: 4</i>"
    assert ic.opis_pociagu(pociag("07:12", 0, 100, wolne_k1=0)) == "07:12 🟥 0"


@pytest.mark.parametrize(
    "wolne, oczekiwane",
    [
        (1, "zostało 1 miejsce"),
        (2, "zostały 2 miejsca"),
        (4, "zostały 4 miejsca"),
        (5, "zostało 5 miejsc"),
        (12, "zostało 12 miejsc"),
        (22, "zostały 22 miejsca"),
        (25, "zostało 25 miejsc"),
    ],
)
def test_zostalo_odmiana(wolne, oczekiwane):
    assert ic._zostalo(wolne, 0.1).startswith(oczekiwane)
    assert ic._zostalo(wolne, 0.1).endswith("(10% wolnych)")


def test_kiedy():
    assert ic._kiedy(0) == "dziś"
    assert ic._kiedy(1) == "jutro"
    assert ic._kiedy(5) == "za 5 dni"


def test_etykieta_dnia():
    assert ic._etykieta_dnia(date(2026, 12, 5)) == "SOB 05.12"
    assert ic._etykieta_dnia(date(2026, 12, 6)) == "NDZ 06.12"


# --- werdykt ---------------------------------------------------------------

DZIS = date(2026, 12, 2)
TRASA = ic.ROUTES["WRO_KLC"]
SOBOTA = date(2026, 12, 5)


def test_werdykt_kup_gdy_pomaranczowo():
    rodzaj, linia = ic.werdykt(TRASA, {SOBOTA: dzien(POMARANCZOWY)}, set(), DZIS)
    assert rodzaj == "kup"
    assert "SOB 05.12" in linia and "zostało 5 miejsc" in linia


def test_werdykt_zolty_to_kup_tylko_w_dniu_okazji():
    wyniki = {SOBOTA: dzien(ZOLTY)}
    assert ic.werdykt(TRASA, wyniki, {SOBOTA}, DZIS)[0] == "kup"
    assert ic.werdykt(TRASA, wyniki, set(), DZIS)[0] == "obserwuj"


def test_werdykt_wyprzedane_spokojnie_i_brak():
    assert ic.werdykt(TRASA, {SOBOTA: dzien(CZERWONY)}, set(), DZIS)[0] == "wyprzedane"
    assert ic.werdykt(TRASA, {SOBOTA: dzien(ZIELONY)}, set(), DZIS)[0] == "spokojnie"
    assert ic.werdykt(TRASA, {SOBOTA: dzien(BEZ_DANYCH)}, set(), DZIS)[0] == "brak"
    assert ic.werdykt(TRASA, {}, set(), DZIS)[0] == "brak"


def test_werdykt_pomija_dzis_bledy_i_dni_bez_pociagow():
    wyniki = {
        DZIS: dzien(POMARANCZOWY),  # dziś pomijamy
        date(2026, 12, 3): dzien(POMARANCZOWY, blad=True),
        date(2026, 12, 4): dzien(),
    }
    assert ic.werdykt(TRASA, wyniki, set(), DZIS)[0] == "brak"


def test_werdykt_kup_ma_pierwszenstwo_przed_wyprzedanym():
    wyniki = {SOBOTA: dzien(CZERWONY), date(2026, 12, 6): dzien(POMARANCZOWY)}
    rodzaj, linia = ic.werdykt(TRASA, wyniki, set(), DZIS)
    assert rodzaj == "kup" and "NDZ 06.12" in linia


# --- formatowanie -----------------------------------------------------------

def test_formatuj_dzien_warianty():
    swieta = {date(2026, 12, 24): "Wigilia"}
    assert "brak danych" in ic.formatuj_dzien(SOBOTA, dzien(blad=True), DZIS, {})
    assert "brak bezpośredniego" in ic.formatuj_dzien(SOBOTA, dzien(), DZIS, {})
    assert "brak dalszych odjazdów" in ic.formatuj_dzien(DZIS, dzien(), DZIS, {})
    wiersz = ic.formatuj_dzien(date(2026, 12, 24), dzien(ZIELONY, CZERWONY), DZIS, swieta)
    assert "<b>CZW 24.12</b>" in wiersz and "🎉 <i>Wigilia</i>" in wiersz
    assert "07:12 🟩 80 · 07:12 🟥 0" in wiersz


def test_formatuj_dzien_escapuje_html_w_nazwie_swieta():
    wiersz = ic.formatuj_dzien(SOBOTA, dzien(ZIELONY), DZIS, {SOBOTA: "<script>"})
    assert "<script>" not in wiersz and "&lt;script&gt;" in wiersz


def test_formatuj_sprzedaz():
    linie = ic.formatuj_sprzedaz([
        {"za_dni": 0, "otwarcie": date(2026, 11, 23), "nazwa": "Boże Narodzenie",
         "od": date(2026, 12, 23), "do": date(2026, 12, 27)},
    ])
    assert linie[0] == "<b>🛒 Sprzedaż rusza</b>"
    assert linie[1] == "dziś (23.11) · Boże Narodzenie: 23.12–27.12"


# --- najbliższy wyjazd ------------------------------------------------------

def test_najblizszy_wyjazd_pierwszy_pociag_z_miejscami_chronologicznie():
    wyniki = {
        SOBOTA: dzien(ZIELONY),
        DZIS: dzien(pociag("06:00", wolne_k2=0, pojemnosc_k2=100), pociag("18:04", wolne_k2=7, pojemnosc_k2=100),
                    pociag("20:39", wolne_k2=90, pojemnosc_k2=100)),
    }
    data, w = ic.najblizszy_wyjazd(wyniki)
    assert data == DZIS and w["wolne_k2"] == 7  # kolejność dni i godzin, nie "najlepszy" pociąg


def test_najblizszy_wyjazd_pomija_dni_z_bledem_i_bez_miejsc():
    wyniki = {
        DZIS: dzien(blad=True),
        date(2026, 12, 3): dzien(CZERWONY),
        SOBOTA: dzien(ZOLTY),
    }
    assert ic.najblizszy_wyjazd(wyniki)[0] == SOBOTA
    assert ic.najblizszy_wyjazd({DZIS: dzien(CZERWONY)}) is None


def test_formatuj_najblizszy_wyjazd_dzis_jutro_i_dalej():
    assert ic.formatuj_najblizszy_wyjazd({DZIS: dzien(pociag("18:04", 7, 100))}, DZIS) == (
        "🚆 Najbliższy wyjazd: dziś o 18:04 🟧 zostało 7 miejsc (7% wolnych)"
    )
    jutro = date(2026, 12, 3)
    assert "jutro o 07:12 🟩" in ic.formatuj_najblizszy_wyjazd({jutro: dzien(ZIELONY)}, DZIS)
    assert "SOB 05.12 o 07:12 🟨" in ic.formatuj_najblizszy_wyjazd({SOBOTA: dzien(ZOLTY)}, DZIS)


def test_formatuj_najblizszy_wyjazd_brak_miejsc_albo_brak_danych():
    assert "brak wolnych miejsc" in ic.formatuj_najblizszy_wyjazd({SOBOTA: dzien(CZERWONY)}, DZIS)
    assert ic.formatuj_najblizszy_wyjazd({SOBOTA: dzien(blad=True)}, DZIS) is None
    assert ic.formatuj_najblizszy_wyjazd({SOBOTA: dzien()}, DZIS) is None


def test_formatuj_raport_pelny(monkeypatch):
    monkeypatch.setattr(random, "choice", lambda opcje: opcje[0])
    wyniki = {"WRO_KLC": {SOBOTA: dzien(POMARANCZOWY), DZIS: dzien(ZIELONY)}}
    sprzedaz = [{"za_dni": 0, "otwarcie": DZIS, "nazwa": "Boże Narodzenie",
                 "od": date(2026, 12, 23), "do": date(2026, 12, 27)}]
    raport = ic.formatuj_raport(["WRO_KLC"], wyniki, DZIS, "📍 Wrocław <test>", sprzedaz)
    assert raport.startswith("🛒 <b>Dziś rusza sprzedaż na Boże Narodzenie")
    assert "Wrocław → Kielce: kup bilet na SOB 05.12" in raport
    assert "<b>Najbliższe dni</b>" in raport and "<b>Weekendy i święta</b>" in raport
    assert "🚆 Najbliższy wyjazd: dziś o 07:12 🟩" in raport  # DZIS jest przed SOBOTA
    assert ic.LEGENDA in raport
    assert "📍 Wrocław &lt;test&gt;" in raport  # opis lokalizacji jest escapowany
    assert f"<blockquote>{ic.SMACZKI['kup'][0]}</blockquote>" in raport


# --- termin wyjazdu (/jade) ---------------------------------------------------

def test_werdykt_planu_kolory_i_okazje():
    plan_dzien = date(2026, 12, 6)
    ocena = lambda p, okazje=(): ic.werdykt_planu(TRASA, plan_dzien, dzien(p), set(okazje), DZIS)  # noqa: E731
    assert ocena(POMARANCZOWY)[0] == "kup" and "zostało 5 miejsc" in ocena(POMARANCZOWY)[1]
    assert ocena(ZOLTY)[0] == "obserwuj"
    assert ocena(ZOLTY, {plan_dzien})[0] == "kup"  # w święta żółte = kupuj
    assert ocena(ZIELONY)[0] == "spokojnie"
    assert ocena(CZERWONY)[0] == "wyprzedane"
    assert ocena(BEZ_DANYCH)[0] is None


def test_werdykt_planu_brak_polaczenia_blad_i_sprzedaz_jeszcze_nie_ruszyla():
    d = date(2026, 12, 6)
    assert "brak bezpośredniego" in ic.werdykt_planu(TRASA, d, dzien(), set(), DZIS)[1]
    assert ic.werdykt_planu(TRASA, d, dzien(blad=True), set(), DZIS)[0] is None
    rodzaj, linia = ic.werdykt_planu(TRASA, date(2027, 2, 1), None, set(), DZIS)
    assert rodzaj is None and "sprzedaż ruszy za 31 dni (02.01)" in linia


def test_raport_z_terminem_ma_go_na_gorze_i_nie_powtarza_w_sekcjach(monkeypatch):
    monkeypatch.setattr(random, "choice", lambda opcje: opcje[0])
    wyniki = {"WRO_KLC": {DZIS: dzien(ZIELONY), SOBOTA: dzien(ZIELONY), date(2026, 12, 8): dzien(POMARANCZOWY)}}
    raport = ic.formatuj_raport(["WRO_KLC"], wyniki, DZIS, "x", [], termin=date(2026, 12, 8))
    linie = raport.splitlines()
    assert "kup bilet na WT 08.12" in linie[0]
    assert raport.count("WT 08.12") == 2  # werdykt + linia dnia, bez dubla w "Weekendy i święta"
    assert "<b>Poza Twoim terminem</b>" in raport
    assert ic.SMACZKI["kup"][0] in raport  # smaczek wg terminu, nie wg reszty dni


def test_raport_bez_terminu_bez_zmian():
    wyniki = {"WRO_KLC": {SOBOTA: dzien(ZIELONY)}}
    assert "Poza Twoim terminem" not in ic.formatuj_raport(["WRO_KLC"], wyniki, DZIS, "x", [])


def test_formatuj_raport_dwie_trasy_rozdzielone_i_najpilniejszy_smaczek(monkeypatch):
    monkeypatch.setattr(random, "choice", lambda opcje: opcje[0])
    wyniki = {
        "WRO_KLC": {SOBOTA: dzien(ZIELONY)},
        "KLC_WRO": {SOBOTA: dzien(CZERWONY)},
    }
    raport = ic.formatuj_raport(["WRO_KLC", "KLC_WRO"], wyniki, DZIS, "stopka", [])
    assert "━━━━━━━━━━━━━━━━━━━━━━" in raport
    assert "Sprzedaż rusza" not in raport
    assert ic.SMACZKI["wyprzedane"][0] in raport  # wyprzedane pilniejsze niż spokojnie


def test_formatuj_raport_bez_smaczka_dla_braku_danych():
    wyniki = {"WRO_KLC": {SOBOTA: dzien(BEZ_DANYCH)}}
    assert "<blockquote>" not in ic.formatuj_raport(["WRO_KLC"], wyniki, DZIS, "x", [])


# --- sekrety i błędy --------------------------------------------------------

def test_zamaskuj_sekrety(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:SEKRET")
    assert ic._zamaskuj_sekrety("GET https://api.telegram.org/bot123:SEKRET/getUpdates") == (
        "GET https://api.telegram.org/bot***/getUpdates"
    )
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    assert ic._zamaskuj_sekrety("bez zmian") == "bez zmian"


def test_wiadomosc_bledu_418():
    tekst = ic.zbuduj_wiadomosc_bledu(ic.CheckError("HTTP 418"), "Traceback...", ["WRO_KLC"])
    assert "Akamai" in tekst and "Wrocław → Kielce" in tekst and "<pre>Traceback...</pre>" in tekst


def test_wiadomosc_bledu_siec_timeout_i_json():
    siec = ic.zbuduj_wiadomosc_bledu(requests.exceptions.ConnectionError("x"), "tb", ["KLC_WRO"])
    assert "Brak połączenia z siecią" in siec
    dns = ic.zbuduj_wiadomosc_bledu(RuntimeError("NameResolutionError: ..."), "tb", ["KLC_WRO"])
    assert "Brak połączenia z siecią" in dns

    class TimeoutError_(Exception):
        pass

    TimeoutError_.__name__ = "PlaywrightTimeoutError"
    assert "nie odpowiedziało na czas" in ic.zbuduj_wiadomosc_bledu(TimeoutError_("t"), "tb", ["WRO_KLC"])

    blad_json = json.JSONDecodeError("zly", "doc", 0)
    assert "Nieoczekiwana odpowiedź z API" in ic.zbuduj_wiadomosc_bledu(blad_json, "tb", ["WRO_KLC"])


def test_wiadomosc_bledu_nieznany_escapuje_i_ucina_i_maskuje_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "TAJNY")
    wyjatek = ValueError("<b>TAJNY</b> " + "x" * 500)
    tekst = ic.zbuduj_wiadomosc_bledu(wyjatek, "tb", ["WRO_KLC", "KLC_WRO"])
    assert "Nieznany błąd" in tekst and "ValueError" in tekst
    assert "TAJNY" not in tekst
    assert "&lt;b&gt;***&lt;/b&gt;" in tekst
    assert "Wrocław → Kielce, Kielce → Wrocław" in tekst
    assert "x" * 201 not in tekst  # komunikat ucięty do 200 znaków


def test_traceback_w_wiadomosci_bledu_jest_ucinany_do_800_znakow():
    tekst = ic.zbuduj_wiadomosc_bledu(ValueError("a"), "A" * 2000 + "KONIEC", ["WRO_KLC"])
    pre = tekst.split("<pre>")[1].split("</pre>")[0]
    assert len(pre) == 800 and pre.endswith("KONIEC")


# --- wybór tras -------------------------------------------------------------

def args(kierunek=None, dry_run=True):
    return Namespace(kierunek=kierunek, dry_run=dry_run)


def test_wybierz_trasy_wymuszone():
    assert ic.wybierz_trasy(args("OBA")) == (list(ic.ROUTES), "📍 kierunek wymuszony: oba")
    assert ic.wybierz_trasy(args("KLC_WRO")) == (["KLC_WRO"], "📍 kierunek wymuszony: Kielce → Wrocław")


def test_wybierz_trasy_dry_run_nie_dotyka_telegrama(monkeypatch):
    def nie_wolno(*_a, **_k):
        raise AssertionError("dry-run nie powinien odświeżać ani zapisywać stanu")

    monkeypatch.setattr(lokalizacja, "wczytaj_stan", lambda: {"miasto": "KLC", "ts": 10**12})
    monkeypatch.setattr(lokalizacja, "odswiez_z_telegrama", nie_wolno)
    monkeypatch.setattr(lokalizacja, "zapisz_stan", nie_wolno)
    klucze, _opis = ic.wybierz_trasy(args())
    assert klucze == ["KLC_WRO"]


def test_wybierz_trasy_odswieza_i_zapisuje_stan(monkeypatch):
    zapisane = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(lokalizacja, "wczytaj_stan", lambda: {})
    monkeypatch.setattr(
        lokalizacja, "odswiez_z_telegrama",
        lambda token, chat, stan: {"miasto": "WRO", "ts": 10**12, "offset": 1},
    )
    monkeypatch.setattr(lokalizacja, "zapisz_stan", zapisane.append)
    klucze, _ = ic.wybierz_trasy(args(dry_run=False))
    assert klucze == ["WRO_KLC"]
    assert zapisane == [{"miasto": "WRO", "ts": 10**12, "offset": 1}]


def test_wybierz_trasy_blad_telegrama_nie_blokuje_raportu(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "SEKRET")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(lokalizacja, "wczytaj_stan", lambda: {})

    def pada(*_a, **_k):
        raise requests.exceptions.ConnectionError("https://api.telegram.org/botSEKRET/getUpdates")

    monkeypatch.setattr(lokalizacja, "odswiez_z_telegrama", pada)
    klucze, _ = ic.wybierz_trasy(args(dry_run=False))
    assert klucze == list(ic.ROUTES)  # bez lokalizacji: oba kierunki
    wyjscie = capsys.readouterr().out
    assert "nie udało się odświeżyć lokalizacji" in wyjscie
    assert "SEKRET" not in wyjscie  # token zamaskowany w logu
