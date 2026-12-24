"""Każdy tekst dla użytkownika jest po polsku i po angielsku, a bez ustawienia bot mówi po polsku."""
import ast
import json
import random
import re
from datetime import date
from pathlib import Path

import pytest
import requests

import intercity_checker as ic
import jezyk
import kalendarz
import lokalizacja
import plan
import zapytaj_o_lokalizacje

KATALOG = Path(ic.__file__).parent
MODULY = ["intercity_checker.py", "zapytaj_o_lokalizacje.py", "lokalizacja.py", "plan.py"]
OGONKI = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
DZIS = date(2026, 12, 4)


@pytest.fixture
def angielski(monkeypatch):
    monkeypatch.setenv("INTERCITY_LANG", "en")


def bez_polskiego(tekst: str) -> None:
    assert not OGONKI.search(tekst.replace("Wrocław", "")), tekst


def pociag(godzina, wolne, wszystkie=100, wolne_k1=None):
    return {"pociag": {"dataWyjazdu": f"2026-12-05 {godzina}:00"}, "wolne_k2": wolne, "pojemnosc_k2": wszystkie, "wolne_k1": wolne_k1}


def dzien(*pociagi, blad=None, blokada=False):
    return {"pociagi": list(pociagi), "blad": blad, "blokada": blokada}


DNI = [
    dzien(pociag("09:22", 80)), dzien(pociag("09:22", 30)), dzien(pociag("09:22", 5)), dzien(pociag("09:22", 0, wolne_k1=3)),
    dzien(pociag("09:22", 0, 0)), dzien(), dzien(blad="x"), dzien(blad="x", blokada=True), dzien(pociag("09:22", 80), blokada=True),
]


def test_kod_nie_ma_polskich_tekstow_poza_tr():
    """Polski napis poza tr(...) wyszedłby po polsku także w angielskim raporcie."""
    dozwolone = {"Wrocław", "Wrocław → Kielce", "Kielce → Wrocław", "Wrocław Główny ⟶ Kielce", "Kielce ⟶ Wrocław Główny", "ąćęłńóśźż"}
    for modul in MODULY:
        drzewo = ast.parse((KATALOG / modul).read_text(encoding="utf-8"))
        pary = [n for n in ast.walk(drzewo) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr"]
        pary += [n.value for n in ast.walk(drzewo) if isinstance(n, ast.Assign) and n.targets[0].__class__ is ast.Name
                 and n.targets[0].id in ("SMACZKI", "LEGENDA")]
        opisy = [n.value for n in ast.walk(drzewo) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)]
        znane = {id(x) for korzen in pary + opisy for x in ast.walk(korzen)}
        for n in ast.walk(drzewo):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in znane and n.value not in dozwolone:
                assert not OGONKI.search(n.value), f"{modul}:{n.lineno}: {n.value!r}"


def test_angielskie_czesci_tr_sa_po_angielsku():
    for modul in MODULY:
        for n in ast.walk(ast.parse((KATALOG / modul).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and len(n.args) == 2:
                for x in ast.walk(n.args[1]):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str):
                        bez_polskiego(x.value)
    for pl, en in [ic.LEGENDA, *(para for pary in ic.SMACZKI.values() for para in pary)]:
        assert pl != en
        bez_polskiego(en)


def test_kazde_swieto_ma_angielska_nazwe():
    nazwy = set(kalendarz.swieta(2026).values()) | set(kalendarz.NAZWY_OKAZJI.values())
    assert nazwy == set(jezyk.SWIETA_EN)


@pytest.mark.parametrize("wartosc, spodziewane", [("", "dziś"), ("pl", "dziś"), ("de", "dziś"), ("en", "today"), ("en_GB.UTF-8", "today")])
def test_wybor_jezyka(monkeypatch, wartosc, spodziewane):
    monkeypatch.setenv("INTERCITY_LANG", wartosc)
    assert ic._kiedy(0) == spodziewane


@pytest.mark.usefixtures("angielski")
def test_angielski_raport(monkeypatch):
    monkeypatch.setattr(random, "choice", lambda opcje: opcje[0])
    dni = dict(zip(kalendarz.dni_do_sprawdzenia(DZIS), DNI * 3, strict=False))
    sprzedaz = [{"nazwa": "Nowy Rok", "otwarcie": date(2026, 12, 5), "za_dni": 1, "od": date(2026, 12, 31), "do": date(2027, 1, 3)}]
    raport = ic.formatuj_raport(list(ic.ROUTES), dict.fromkeys(ic.ROUTES, dni), DZIS, lokalizacja.wybierz_kierunek({})[1], sprzedaz, date(2026, 12, 6))
    bez_polskiego(raport)
    assert "buy a ticket for SUN 6 Dec - 5 seats left (5% free)" in raport
    assert "Next ride: today at 09:22 🟩 80 seats left (80% free)" in raport
    assert "Tomorrow sales start for New Year&#x27;s Day (31 Dec–3 Jan)" in raport


@pytest.mark.usefixtures("angielski")
@pytest.mark.parametrize("wynik", [None, *DNI])
def test_angielskie_werdykty(wynik):
    trasa, dni = ic.ROUTES["WRO_KLC"], {date(2026, 12, 6): wynik} if wynik else {}
    bez_polskiego(ic.werdykt_planu(trasa, date(2027, 1, 10), wynik, set(), DZIS)[1])
    bez_polskiego(ic.werdykt(trasa, dni, set(), DZIS)[1])
    bez_polskiego(ic.formatuj_najblizszy_wyjazd(dni, DZIS) or "")


@pytest.mark.usefixtures("angielski")
@pytest.mark.parametrize("wyjatek", [
    ic.Blokada("418"), requests.exceptions.ConnectionError("x"), type("TimeoutError", (Exception,), {})("x"),
    json.JSONDecodeError("x", "", 0), ValueError("x"),
])
def test_angielskie_bledy(wyjatek):
    bez_polskiego(ic.zbuduj_wiadomosc_bledu(wyjatek, "traceback", ["WRO_KLC"]))


@pytest.mark.parametrize("wiek", [10, 5 * 3600, 5 * 24 * 3600])
@pytest.mark.usefixtures("angielski")
def test_angielski_opis_lokalizacji(wiek):
    bez_polskiego(lokalizacja.wybierz_kierunek({"miasto": "WRO", "ts": 0}, teraz=wiek)[1])


@pytest.mark.parametrize("jezyk_bota, komendy", [("pl", ["/jade pt", "/jade sob", "/jade nd", "/jade brak"]), ("en", ["/go fri", "/go sat", "/go sun", "/go none"])])
def test_pytanie_i_przyciski_w_jezyku_bota(monkeypatch, jezyk_bota, komendy):
    monkeypatch.setenv("INTERCITY_LANG", jezyk_bota)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(lokalizacja, "wczytaj_stan", dict)
    wyslane = {}
    odpowiedz = type("R", (), {"raise_for_status": lambda self: None})()
    monkeypatch.setattr(requests, "post", lambda url, data, **_: wyslane.update(data) or odpowiedz)
    zapytaj_o_lokalizacje.main()
    klawisze = [k["text"] for rzad in json.loads(wyslane["reply_markup"])["keyboard"] for k in rzad]
    assert klawisze[3:] == komendy
    if jezyk_bota == "en":
        bez_polskiego(wyslane["text"] + klawisze[0])
    # bot rozumie własne przyciski
    assert [plan.z_wiadomosci({"text": k, "date": 1764850000})[0] for k in komendy] == ["ustaw"] * 3 + ["kasuj"]


def test_angielskie_terminy():
    assert plan.parsuj_termin("Fri", DZIS) == plan.parsuj_termin("pt", DZIS)
    assert plan.parsuj_termin("tomorrow", DZIS) == plan.parsuj_termin("jutro", DZIS)
