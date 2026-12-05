from datetime import date, timedelta

import pytest

import kalendarz


@pytest.mark.parametrize(
    "rok, oczekiwana",
    [
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
    ],
)
def test_wielkanoc(rok, oczekiwana):
    assert kalendarz.wielkanoc(rok) == oczekiwana


def test_swieta_ruchome_licza_sie_od_wielkanocy():
    s = kalendarz.swieta(2026)
    assert s[date(2026, 4, 5)] == "Wielkanoc"
    assert s[date(2026, 4, 6)] == "Poniedziałek Wielkanocny"
    assert s[date(2026, 5, 24)] == "Zielone Świątki"
    assert s[date(2026, 6, 4)] == "Boże Ciało"


def test_wigilia_jest_swietem_dopiero_od_2025():
    assert date(2024, 12, 24) not in kalendarz.swieta(2024)
    assert kalendarz.swieta(2025)[date(2025, 12, 24)] == "Wigilia"
    assert len(kalendarz.swieta(2024)) == 13
    assert len(kalendarz.swieta(2025)) == 14


def test_swieta_w_zakresie_obejmuje_przelom_roku():
    s = kalendarz.swieta_w_zakresie(date(2026, 12, 20), date(2027, 1, 7))
    assert set(s.values()) == {
        "Wigilia", "Boże Narodzenie", "Drugi dzień świąt", "Nowy Rok", "Trzech Króli",
    }
    assert all(date(2026, 12, 20) <= d <= date(2027, 1, 7) for d in s)


def test_wolny_weekend_swieto_i_dni_mostowe():
    # 2026-06-02 wtorek (święto w tym teście), 06-04 czwartek
    swieta_dni = {date(2026, 6, 2): "wtorek", date(2026, 6, 4): "czwartek"}
    assert kalendarz._wolny(date(2026, 6, 2), swieta_dni)  # samo święto
    assert kalendarz._wolny(date(2026, 6, 1), swieta_dni)  # poniedziałek przed wtorkiem
    assert kalendarz._wolny(date(2026, 6, 5), swieta_dni)  # piątek po czwartku
    assert kalendarz._wolny(date(2026, 6, 6), swieta_dni)  # sobota
    assert kalendarz._wolny(date(2026, 6, 7), swieta_dni)  # niedziela
    assert not kalendarz._wolny(date(2026, 6, 3), swieta_dni)  # zwykła środa


def test_okazje_boze_cialo_2026_to_czterodniowy_weekend():
    wynik = kalendarz.okazje(date(2026, 6, 1), date(2026, 6, 10))
    assert len(wynik) == 1
    okazja = wynik[0]
    assert okazja["nazwa"] == "Boże Ciało"
    assert okazja["start"] == date(2026, 6, 4)
    assert okazja["koniec"] == date(2026, 6, 7)
    # wyjazd w przeddzień + cały ciąg
    assert okazja["dni_podrozy"] == [date(2026, 6, 3), *[date(2026, 6, d) for d in (4, 5, 6, 7)]]


def test_okazje_boze_narodzenie_ma_wspolna_nazwe():
    wynik = kalendarz.okazje(date(2026, 12, 20), date(2026, 12, 30))
    assert [o["nazwa"] for o in wynik] == ["Boże Narodzenie"]
    assert wynik[0]["start"] == date(2026, 12, 24)
    assert wynik[0]["koniec"] == date(2026, 12, 27)


def test_okazje_zwykly_weekend_bez_swieta_nie_jest_okazja():
    # 2026-06-13 sobota, 06-14 niedziela - ciąg krótszy niż 3 dni i bez święta
    assert kalendarz.okazje(date(2026, 6, 11), date(2026, 6, 16)) == []


def test_dni_okazji_zawiera_swieta_i_dzien_przed():
    dni = kalendarz.dni_okazji(date(2026, 12, 20), date(2026, 12, 30))
    assert date(2026, 12, 23) in dni  # dzień poprzedzający ciąg
    assert {date(2026, 12, d) for d in (24, 25, 26, 27)} <= dni
    assert date(2026, 12, 29) not in dni
    assert all(date(2026, 12, 20) <= d <= date(2026, 12, 30) for d in dni)


def test_dni_do_sprawdzenia_najblizsze_weekendy_i_okazje():
    dzis = date(2026, 12, 2)  # środa
    dni = kalendarz.dni_do_sprawdzenia(dzis)
    assert dni == sorted(dni)
    assert dni[0] == dzis
    assert {dzis, dzis + timedelta(days=1), dzis + timedelta(days=2)} <= set(dni)
    assert date(2026, 12, 5) in dni  # sobota
    assert date(2026, 12, 9) not in dni  # zwykła środa poza najbliższymi dniami
    assert date(2026, 12, 24) in dni  # Wigilia w oknie przedsprzedaży
    assert max(dni) <= dzis + timedelta(days=kalendarz.OKNO_PRZEDSPRZEDAZY)


def test_dni_do_sprawdzenia_nie_wychodzi_poza_horyzont():
    dzis = date(2026, 12, 2)
    dni = kalendarz.dni_do_sprawdzenia(dzis, horyzont=5, najblizsze=1)
    assert max(dni) <= dzis + timedelta(days=5)
    assert dni[0] == dzis


def test_sprzedaz_rusza_w_dniu_otwarcia_na_boze_narodzenie():
    # pierwszy dzień podróży to 23.12, sprzedaż otwiera się 30 dni wcześniej: 23.11
    wynik = kalendarz.sprzedaz_rusza(date(2026, 11, 23))
    assert wynik, "powinna być co najmniej jedna okazja"
    pierwsza = wynik[0]
    assert pierwsza["nazwa"] == "Boże Narodzenie"
    assert pierwsza["otwarcie"] == date(2026, 11, 23)
    assert pierwsza["za_dni"] == 0
    assert pierwsza["od"] == date(2026, 12, 23)
    assert pierwsza["do"] == date(2026, 12, 27)
    assert [s["otwarcie"] for s in wynik] == sorted(s["otwarcie"] for s in wynik)


def test_sprzedaz_rusza_nic_gdy_najblizsza_okazja_poza_oknem():
    # od 2026-06-10 nie ma okazji, której sprzedaż rusza w ciągu 14 dni
    assert kalendarz.sprzedaz_rusza(date(2026, 6, 10), w_ciagu_dni=3) == []
