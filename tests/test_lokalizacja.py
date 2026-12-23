import pytest

import lokalizacja

WRO = lokalizacja.MIASTA["WRO"][1:]
KLC = lokalizacja.MIASTA["KLC"][1:]
CHAT = "42"


def test_odleglosc_km_zero_symetria_i_rzad_wielkosci():
    assert lokalizacja.odleglosc_km(*WRO, *WRO) == pytest.approx(0)
    d = lokalizacja.odleglosc_km(*WRO, *KLC)
    assert d == pytest.approx(lokalizacja.odleglosc_km(*KLC, *WRO))
    assert 240 < d < 265  # Wrocław - Kielce w linii prostej


def test_miasto_dla():
    assert lokalizacja.miasto_dla(*WRO) == "WRO"
    assert lokalizacja.miasto_dla(*KLC) == "KLC"
    assert lokalizacja.miasto_dla(WRO[0] + 0.1, WRO[1]) == "WRO"  # ok. 11 km od centrum
    assert lokalizacja.miasto_dla(52.2297, 21.0122) is None  # Warszawa: w drodze
    assert lokalizacja.miasto_dla(50.0647, 19.9450) is None  # Kraków


@pytest.fixture
def plik_stanu(tmp_path, monkeypatch):
    sciezka = tmp_path / "state.json"
    monkeypatch.setattr(lokalizacja, "PLIK_STANU", sciezka)
    return sciezka


def test_stan_zapis_i_odczyt(plik_stanu):
    lokalizacja.zapisz_stan({"miasto": "KLC", "ts": 123, "offset": 7})
    assert lokalizacja.wczytaj_stan() == {"miasto": "KLC", "ts": 123, "offset": 7}
    assert not plik_stanu.with_suffix(".tmp").exists()  # zapis atomowy sprząta po sobie


def test_stan_brak_pliku_lub_uszkodzony_daje_pusty_slownik(plik_stanu):
    assert lokalizacja.wczytaj_stan() == {}
    plik_stanu.write_text("{nie json", encoding="utf-8")
    assert lokalizacja.wczytaj_stan() == {}


@pytest.mark.parametrize(
    "wiadomosc, oczekiwane",
    [
        ({"location": {"latitude": KLC[0], "longitude": KLC[1]}}, ("KLC", "lokalizacja")),
        ({"location": {"latitude": 52.2297, "longitude": 21.0122}}, None),
        ({"text": "/wro"}, ("WRO", "komenda")),
        ({"text": "  /KLC@MojBot "}, ("KLC", "komenda")),
        ({"text": "/kielce"}, ("KLC", "komenda")),
        ({"text": "cześć"}, None),
        ({}, None),
    ],
)
def test_miasto_z_wiadomosci(wiadomosc, oczekiwane):
    assert lokalizacja._miasto_z_wiadomosci(wiadomosc) == oczekiwane


def _wiadomosc(update_id, *, chat=CHAT, edytowana=False, **pola):
    klucz = "edited_message" if edytowana else "message"
    return {"update_id": update_id, klucz: {"chat": {"id": int(chat)}, **pola}}


def _pobierz_z_listy(*strony):
    kolejka = list(strony)
    wywolania = []

    def pobierz(token, offset):
        wywolania.append((token, offset))
        return kolejka.pop(0) if kolejka else []

    pobierz.wywolania = wywolania
    return pobierz


def test_odswiez_zapamietuje_miasto_czas_i_offset():
    pobierz = _pobierz_z_listy(
        [_wiadomosc(10, text="/wro", date=1000), _wiadomosc(11, text="/klc", date=2000)],
    )
    stan = lokalizacja.odswiez_z_telegrama("TOKEN", CHAT, {}, pobierz=pobierz)
    assert stan == {"miasto": "KLC", "ts": 2000, "zrodlo": "komenda", "offset": 12}
    assert pobierz.wywolania[0] == ("TOKEN", 0)
    assert pobierz.wywolania[1] == ("TOKEN", 12)  # potwierdza już odebrane


def test_odswiez_nie_modyfikuje_przekazanego_stanu():
    wejscie = {"miasto": "WRO", "ts": 1, "offset": 3}
    lokalizacja.odswiez_z_telegrama("T", CHAT, wejscie, pobierz=_pobierz_z_listy([]))
    assert wejscie == {"miasto": "WRO", "ts": 1, "offset": 3}


def test_odswiez_ignoruje_obcy_czat_ale_przesuwa_offset():
    pobierz = _pobierz_z_listy([_wiadomosc(5, chat="999", text="/klc", date=500)])
    stan = lokalizacja.odswiez_z_telegrama("T", CHAT, {}, pobierz=pobierz)
    assert "miasto" not in stan
    assert stan["offset"] == 6


def test_odswiez_starsza_wiadomosc_nie_nadpisuje_nowszej():
    pobierz = _pobierz_z_listy([_wiadomosc(1, text="/wro", date=100)])
    stan = lokalizacja.odswiez_z_telegrama(
        "T", CHAT, {"miasto": "KLC", "ts": 500, "offset": 0}, pobierz=pobierz,
    )
    assert stan["miasto"] == "KLC"
    assert stan["ts"] == 500


def test_odswiez_zywa_lokalizacja_uzywa_edit_date():
    edytowana = _wiadomosc(
        3, edytowana=True, date=100, edit_date=900,
        location={"latitude": KLC[0], "longitude": KLC[1]},
    )
    stan = lokalizacja.odswiez_z_telegrama("T", CHAT, {}, pobierz=_pobierz_z_listy([edytowana]))
    assert (stan["miasto"], stan["ts"], stan["zrodlo"]) == ("KLC", 900, "lokalizacja")


def test_odswiez_w_drodze_nie_zmienia_ostatniego_miasta():
    w_drodze = _wiadomosc(2, date=800, location={"latitude": 52.2297, "longitude": 21.0122})
    stan = lokalizacja.odswiez_z_telegrama(
        "T", CHAT, {"miasto": "WRO", "ts": 100, "offset": 0}, pobierz=_pobierz_z_listy([w_drodze]),
    )
    assert stan["miasto"] == "WRO"
    assert stan["ts"] == 100


def test_odswiez_przerywa_po_maks_stron():
    wywolania = []

    def bez_konca(token, offset):
        wywolania.append(offset)
        return [{"update_id": offset}]  # zawsze coś nowego

    lokalizacja.odswiez_z_telegrama("T", CHAT, {}, pobierz=bez_konca)
    assert len(wywolania) == lokalizacja.MAKS_STRON


@pytest.mark.parametrize(
    "sekundy, oczekiwane",
    [(10, "przed chwilą"), (3600, "1 godz. temu"), (47 * 3600, "47 godz. temu"), (3 * 24 * 3600, "3 dni temu")],
)
def test_wiek(sekundy, oczekiwane):
    assert lokalizacja._wiek(sekundy) == oczekiwane


def test_wybierz_kierunek_swieza_lokalizacja():
    klucze, opis = lokalizacja.wybierz_kierunek({"miasto": "WRO", "ts": 1000}, teraz=1000 + 7200)
    assert klucze == ["WRO_KLC"]
    assert "Wrocław" in opis and "2 godz. temu" in opis
    klucze, opis = lokalizacja.wybierz_kierunek({"miasto": "KLC", "ts": 1000}, teraz=1000)
    assert klucze == ["KLC_WRO"]
    assert "Kielce" in opis


def test_wybierz_kierunek_bez_swiezej_lokalizacji_pokazuje_oba():
    za_stara = 1000 + lokalizacja.MAKS_WIEK_S + 1
    for stan, teraz in [({}, 5000), ({"miasto": "WRO", "ts": 1000}, za_stara), ({"miasto": "XXX", "ts": 1000}, 1000)]:
        klucze, opis = lokalizacja.wybierz_kierunek(stan, teraz=teraz)
        assert klucze == ["WRO_KLC", "KLC_WRO"]
        assert "/wro" in opis and "/klc" in opis


def test_odswiez_zapamietuje_plan_z_komendy_jade():
    pobierz = _pobierz_z_listy([
        _wiadomosc(1, text="/wro", date=1000),
        _wiadomosc(2, text="/jade 27.12", date=1798000000),
    ])
    stan = lokalizacja.odswiez_z_telegrama("T", CHAT, {}, pobierz=pobierz)
    assert stan["miasto"] == "WRO"
    assert stan["plan"].endswith("-12-27") and stan["plan_ts"] == 1798000000
