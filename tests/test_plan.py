from datetime import date, datetime

import pytest

import kalendarz
import plan

DZIS = date(2026, 12, 23)  # środa


def ts(dzien: date) -> int:
    return int(datetime(dzien.year, dzien.month, dzien.day, 12, tzinfo=kalendarz.STREFA).timestamp())


@pytest.mark.parametrize(
    "tekst, oczekiwane",
    [
        ("27.12", date(2026, 12, 27)),
        ("27.12.2026", date(2026, 12, 27)),
        ("27.12.26", date(2026, 12, 27)),
        ("2026-12-27", date(2026, 12, 27)),
        ("23.12", DZIS),                      # dziś jest ok
        ("02.01", date(2027, 1, 2)),          # bez roku: najbliższe wystąpienie
        ("22.12", date(2027, 12, 22)),        # już minęło - za rok
        ("22.12.2026", None),                 # data z rokiem w przeszłości
        ("31.02", None),
        ("pt", date(2026, 12, 25)),
        ("Piątek", date(2026, 12, 25)),
        ("sob", date(2026, 12, 26)),
        ("śr", date(2026, 12, 30)),           # dzisiejszy dzień tygodnia = za tydzień
        ("dzis", DZIS),
        ("jutro", date(2026, 12, 24)),
        ("pojutrze", date(2026, 12, 25)),
        ("kiedyś", None),
        ("", None),
    ],
)
def test_parsuj_termin(tekst, oczekiwane):
    assert plan.parsuj_termin(tekst, DZIS) == oczekiwane


def test_z_wiadomosci_ustawia_kasuje_i_ignoruje():
    wiadomosc = lambda tekst: {"text": tekst, "date": ts(DZIS)}  # noqa: E731
    assert plan.z_wiadomosci(wiadomosc("/jade 27.12")) == ("ustaw", date(2026, 12, 27))
    assert plan.z_wiadomosci(wiadomosc("/JADE@MojBot pt")) == ("ustaw", date(2026, 12, 25))
    assert plan.z_wiadomosci(wiadomosc("/jade brak")) == ("kasuj", None)
    assert plan.z_wiadomosci(wiadomosc("/jade kiedyś")) is None
    assert plan.z_wiadomosci(wiadomosc("/jade")) is None
    assert plan.z_wiadomosci(wiadomosc("cześć 27.12")) is None
    assert plan.z_wiadomosci({"location": {}}) is None


def test_z_wiadomosci_dzis_liczy_z_daty_wiadomosci_nie_z_zegara():
    napisano = {"text": "/jade jutro", "date": ts(date(2026, 1, 10))}
    assert plan.z_wiadomosci(napisano) == ("ustaw", date(2026, 1, 11))


def test_zastosuj_ustawia_kasuje_i_szanuje_kolejnosc():
    t = ts(DZIS)
    stan = {}
    plan.zastosuj(stan, {"text": "/jade 27.12", "date": t}, t)
    assert stan == {"plan": "2026-12-27", "plan_ts": t}
    plan.zastosuj(stan, {"text": "/jade 28.12", "date": t - 50}, t - 50)  # starsza - ignorujemy
    assert stan["plan"] == "2026-12-27"
    plan.zastosuj(stan, {"text": "/jade brak", "date": t + 100}, t + 100)
    assert stan == {"plan_ts": t + 100}
    plan.zastosuj(stan, {"text": "/wro", "date": t + 200}, t + 200)  # nie-/jade nic nie zmienia
    assert stan == {"plan_ts": t + 100}


def test_aktualny_wygasa_po_terminie_i_znosi_smieci():
    assert plan.aktualny({"plan": "2026-12-27"}, DZIS) == date(2026, 12, 27)
    assert plan.aktualny({"plan": "2026-12-23"}, DZIS) == DZIS
    assert plan.aktualny({"plan": "2026-12-22"}, DZIS) is None
    assert plan.aktualny({"plan": "nie data"}, DZIS) is None
    assert plan.aktualny({}, DZIS) is None
