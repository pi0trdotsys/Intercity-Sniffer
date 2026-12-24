<div align="center">

# Intercity Sniffer

**Jedna wiadomość na Telegramie dziennie: czy są wolne miejsca w pociągu Wrocław–Kielce i czy pora kupić bilet?**

[🇬🇧 English](README.md) · 🇵🇱 Polski

[![Tests](https://github.com/pi0trdotsys/Intercity-Sniffer/actions/workflows/tests.yml/badge.svg)](https://github.com/pi0trdotsys/Intercity-Sniffer/actions/workflows/tests.yml)
![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
[![License](https://img.shields.io/github/license/pi0trdotsys/Intercity-Sniffer)](LICENSE)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/pi0trdotsys/Intercity-Sniffer)](https://scorecard.dev/viewer/?uri=github.com/pi0trdotsys/Intercity-Sniffer)

[Zgłoś problem](https://github.com/pi0trdotsys/Intercity-Sniffer/issues)

</div>

W weekendy i święta jadą wszyscy, więc miejsca i tanie bilety znikają od pierwszego dnia sprzedaży. Intercity Sniffer codziennie rano sprawdza wolne miejsca w bezpośrednich pociągach na [intercity.pl](https://www.intercity.pl) i wysyła jedną wiadomość, w której pierwsza linia jest odpowiedzią. To projekt nieoficjalny, który tylko odczytuje dane: niczego nie rezerwuje i nie kupuje.

## Zrzuty ekranu

<img src="docs/screenshots/report.png" width="440" alt="Raport dzienny ze zmyślonymi liczbami. Pierwsza linia mówi, żeby kupić bilet na środę 23 grudnia, bo zostało 14 miejsc. Niżej są najbliższy wyjazd, najbliższe dni, weekendy i święta z liczbą wolnych miejsc w każdym pociągu oraz start sprzedaży na Nowy Rok">

To raport dla wyjazdu 23 grudnia, wypisany przez program ze zmyślonymi liczbami. Na Telegram przychodzi ta sama treść.

Liczba przy pociągu to wolne miejsca w 2. klasie. Kolor mówi, ile miejsc jest jeszcze wolnych: 🟩 co najmniej 50%, 🟨 co najmniej 20%, 🟧 ostatnie sztuki, kup teraz, 🟥 brak.

## Funkcje

- **Najpierw odpowiedź:** pierwsza linia mówi, czy kupować już teraz, i widać ją w podglądzie powiadomienia. Dzień jest w porządku, jeśli miejsca są choć w jednym pociągu.
- **Najbliższy wyjazd:** druga linia pokazuje pierwszy pociąg z wolnym miejscem w 2. klasie.
- **Właściwy kierunek:** we Wrocławiu dostajesz pociągi do Kielc, a w Kielcach powrotne. Udostępniasz botowi lokalizację albo wysyłasz `/wro` lub `/klc`.
- **Twój termin:** wyślij `/jade 27.12`, a ten dzień przejdzie na górę z własnym werdyktem i zostanie tam, aż minie. Jeśli sprzedaż jeszcze nie ruszyła, wiadomość powie, kiedy ruszy.
- **Całe okno sprzedaży:** bilety są w sprzedaży od 30 dni przed odjazdem. Bot sprawdza dziś, dwa następne dni oraz każdy piątek, sobotę, niedzielę i święto w tym czasie.
- **Polskie święta:** zna dni wolne i długie weekendy z dniami mostowymi, każe wtedy kupować wcześniej i zapowiada, kiedy rusza sprzedaż na następny.
- **Przypomnienie:** w czwartek wieczorem i w niedzielę w południe bot pyta, gdzie jesteś i kiedy chcesz jechać. Wystarczy dotknąć przycisku.
- **Nie udaje, że wie:** dzień, którego nie udało się sprawdzić, ma dopisek „brak danych” albo „🚫 blokada” i nigdy nie jest pokazany jako wyprzedany ani wolny. Błędy przychodzą na Telegram prostym językiem, bez tokena bota.

## Jak zacząć

### Wypróbuj na swoim komputerze

Potrzebujesz Pythona 3.12 lub nowszego. Te polecenia wypiszą raport dla obu kierunków i niczego nie wyślą, więc bot na Telegramie nie jest jeszcze potrzebny:

```bash
git clone https://github.com/pi0trdotsys/Intercity-Sniffer.git
cd Intercity-Sniffer
pip install -r requirements.txt
playwright install chromium
python3 intercity_checker.py --dry-run --kierunek OBA
```

W trakcie sprawdzania otwiera się okno Chromium. Musi być widoczne, bo strona blokuje ukrytą przeglądarkę (headless). Na serwerze bez ekranu wirtualny ekran daje `xvfb-run`.

### Instalacja na serwerze

Timery z katalogu `deploy/` zakładają, że projekt jest w `~/intercity-sniffer`. Na Debianie lub Ubuntu:

```bash
git clone https://github.com/pi0trdotsys/Intercity-Sniffer.git ~/intercity-sniffer
cd ~/intercity-sniffer
sudo apt install xvfb
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/playwright install --with-deps chromium
```

Utwórz bota przez [@BotFather](https://t.me/BotFather) i wyślij mu jedną wiadomość. Jego token i identyfikator czatu wpisz do pliku `telegram.env` w tym samym folderze. Nigdy nie dodawaj tego pliku do gita:

```
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

Bot pisze po polsku. Jeśli wolisz angielski, dopisz w tym samym pliku `INTERCITY_LANG=en`.

Potem włącz timery:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/intercity-*.{service,timer} ~/.config/systemd/user/
systemctl --user enable --now intercity-sniffer.timer intercity-pytanie.timer
sudo loginctl enable-linger $USER   # timery działają także wtedy, gdy nie jesteś zalogowany
```

Raport przychodzi codziennie o 8:00, a pytanie w czwartek o 19:00 i w niedzielę o 12:00, zawsze czasu polskiego. Użyj domowego łącza: intercity.pl blokuje adresy serwerów w chmurze.

### Aktualizacja

Na serwerze wykonaj `git pull` albo skopiuj wszystkie moduły ze swojego komputera. Potem sprawdź wynik bez wysyłania. Timery za każdym razem uruchamiają nowy proces, więc niczego nie trzeba restartować.

```bash
rsync -av *.py user@host:intercity-sniffer/
ssh user@host 'cd ~/intercity-sniffer && xvfb-run -a venv/bin/python3 intercity_checker.py --dry-run'
```

## Obsługa

**Gdzie jesteś:** w czacie z botem wybierz 📎 → **Lokalizacja** (jednorazowo albo na żywo) lub wpisz `/wro` albo `/klc`. Bot zapamiętuje miasto, więc wystarczy jedno dotknięcie po przyjeździe. Gdy nie ma nic nowszego niż 14 dni, pokazuje oba kierunki.

**Kiedy chcesz jechać:** wyślij `/jade` z terminem.

| Wpisujesz | Znaczenie |
|---|---|
| `/jade 27.12`, `/jade 27.12.2026`, `/jade 2026-12-27` | ta data; bez roku najbliższa taka |
| `/jade pt` (`pn` `wt` `sr` `czw` `pt` `sob` `nd`) | najbliższy piątek (od poniedziałku do niedzieli), nigdy dzisiaj |
| `/jade dzis`, `/jade jutro`, `/jade pojutrze` | dziś, jutro, pojutrze |
| `/jade brak` | zapomnij termin |

Bot nie odpowiada od razu: czyta wiadomości, gdy przygotowuje następny raport. Terminu, którego nie rozumie, nie bierze pod uwagę i zostaje przy poprzednim.

### Język

Raporty, pytania i komunikaty o błędach są po polsku, a z ustawieniem `INTERCITY_LANG=en` po angielsku. Na serwerze wpisz je do `telegram.env`, a przy ręcznym uruchamianiu przed poleceniem. Komenda `/go` znaczy to samo co `/jade`, a obie rozumieją też angielskie słowa (`fri`, `tomorrow`, `none`).

**Opcje przy ręcznym uruchamianiu:**

| Opcja | Co robi |
|---|---|
| `--dry-run` | wypisuje raport zamiast go wysyłać i niczego nie zapisuje |
| `--kierunek OBA` | ustawia kierunek: `WRO_KLC`, `KLC_WRO` albo `OBA` |
| `--na 27.12` | bierze ten termin zamiast podanego przez `/jade` |

## Jak to działa

```
Twój telefon ──lokalizacja, /jade──▶ Telegram ◀──raport── intercity_checker.py ◀── widoczne Chromium ◀── ebilet.intercity.pl
                                                              (kierunek)            (Playwright)      (nieudokumentowane API)
```

Stronę chroni Akamai Bot Manager i to z tego wynika większość rozwiązań:

- **Prawdziwe okno przeglądarki:** zwykłe zapytania HTTP dostają błąd 418, a Chromium bez okna jest blokowane nawet z `--headless=new`. Każde zapytanie to `fetch()` wykonany w widocznej karcie Chromium.
- **Nowa sesja na każdy dzień:** ocena ryzyka rośnie z liczbą zapytań w jednej sesji. Jedna długa sesja została zablokowana na piątym z siedmiu dni, więc każdy sprawdzany dzień zaczyna z czystymi ciasteczkami.
- **Pole `grm` jest pomijane:** miało mówić, czy pociąg ma mapę miejsc, ale pociąg z `grm=0` miał działającą. Program próbuje każdego bezpośredniego pociągu.
- **Bez serwerów w chmurze:** maszyny GitHub Actions są blokowane na poziomie sieci. Workflow `daily-check.yml` nie ma harmonogramu i służy tylko do ręcznych testów.
- **Mało zapytań:** zwykłe dni robocze są pomijane, a między zapytaniami są przerwy. Jeden nieudany dzień nie psuje raportu. Wiadomość o błędzie przychodzi tylko wtedy, gdy nie udało się sprawdzić żadnego dnia.

## Własna trasa

Bot jest dla jednej osoby: jeden bot, jeden czat, jedna lokalizacja. Jeśli chcesz inną trasę, zrób fork repozytorium i zmień `ROUTES` w `intercity_checker.py` oraz miasta w `lokalizacja.py`.

Kody stacji (EVA/IBNR) są publiczne. Kody rezerwacji miejsc (GRM) trzeba odczytać z ruchu strony za pomocą `intercity_sniff.py` i mitmproxy; instrukcja jest na początku tego pliku. Log, który powstaje, zawiera ciasteczka z Twojej przeglądarki, więc nikomu go nie przekazuj.

## Prywatność

- Program łączy się tylko z intercity.pl i z API botów Telegrama.
- Z lokalizacji zapisuje tylko miasto i czas, nigdy współrzędne. Są w pliku `state.json` obok programu, razem z Twoim terminem.
- Wiadomości z innych czatów są ignorowane.

## Technologie

- Python 3.12+
- [Playwright](https://playwright.dev/python/) z widocznym oknem Chromium
- requests i API botów Telegrama
- tzdata (strefy czasowe)
- timery użytkownika systemd (`deploy/`)

## Dla deweloperów

```bash
pip install -r requirements-dev.txt
pytest
```

Testy obejmują kalendarz świąt, lokalizację i terminy, werdykty, raport, komunikaty błędów i ukrywanie tokena. Nie potrzebują sieci, przeglądarki ani bota. GitHub Actions uruchamia je w każdym pull requeście.

## Status projektu

Aktywny. Znane ograniczenia:

- Korzysta z wewnętrznego API bez dokumentacji, które może się zmienić bez uprzedzenia.
- Sprawdza tylko bezpośrednie pociągi między stacjami Wrocław Główny i Kielce.

## Licencja

MIT, zobacz [LICENSE](LICENSE).

To nieoficjalny projekt, niezwiązany z PKP Intercity S.A.
