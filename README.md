<div align="center">

# Intercity Sniffer

**One Telegram message a day: are there free seats on the Wrocław–Kielce train, and is it time to buy a ticket?**

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

[![Tests](https://github.com/pi0trdotsys/Intercity-Sniffer/actions/workflows/tests.yml/badge.svg)](https://github.com/pi0trdotsys/Intercity-Sniffer/actions/workflows/tests.yml)
![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
[![License](https://img.shields.io/github/license/pi0trdotsys/Intercity-Sniffer)](LICENSE)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/pi0trdotsys/Intercity-Sniffer)](https://scorecard.dev/viewer/?uri=github.com/pi0trdotsys/Intercity-Sniffer)

[Report a problem](https://github.com/pi0trdotsys/Intercity-Sniffer/issues)

</div>

Everyone travels on weekends and holidays, so seats and cheap fares disappear from the first day of sales. Intercity Sniffer checks the free seats on direct trains at [intercity.pl](https://www.intercity.pl) every morning and sends you one message in which the first line is the answer. It is unofficial and only reads data: it never books or buys a ticket.

## Screenshots

<img src="docs/screenshots/report-en.png" width="440" alt="Daily report with made-up numbers. The first line says to buy a ticket for Wednesday 23 December because 14 seats are left. Below are the nearest ride, the next days, weekends and holidays with the free seats on each train, and the start of sales for New Year">

This is the report for a trip on 23 December, printed by the program with made-up numbers. The bot writes in Polish or English; see [Language](#language).

The number next to a train is the count of its free 2nd-class seats. The colour shows how many seats are still free: 🟩 at least 50%, 🟨 at least 20%, 🟧 the last ones, buy now, 🟥 none.

## Features

- **The answer comes first:** the first line says whether to buy now, and it is visible in the notification preview. A day is fine if at least one train has room.
- **Nearest ride:** the second line shows the first train with a free 2nd-class seat.
- **The right direction:** in Wrocław you get trains to Kielce, in Kielce the way back. You share your location with the bot or send `/wro` or `/klc`.
- **Your travel date:** send `/go 27.12` and that day moves to the top with its own verdict until it passes. If sales have not started yet, the message says when they will.
- **The whole sales window:** tickets go on sale 30 days before departure. The bot checks today, the next two days, and every Friday, Saturday, Sunday and holiday in that window.
- **Polish holidays:** it knows public holidays and long weekends with bridge days, tells you to buy earlier for them and announces when sales start for the next one.
- **Reminder:** on Thursday evening and Sunday at noon the bot asks where you are and when you want to go. One tap on a button is enough.
- **Honest about gaps:** a day that could not be checked is marked as `no data` or `🚫 blocked`, never as sold out or free. Errors arrive on Telegram in plain language, without the bot token.

## Getting started

### Try it on your computer

You need Python 3.12 or newer. This prints a report for both directions and sends nothing, so you do not need a Telegram bot yet:

```bash
git clone https://github.com/pi0trdotsys/Intercity-Sniffer.git
cd Intercity-Sniffer
pip install -r requirements.txt
playwright install chromium
INTERCITY_LANG=en python3 intercity_checker.py --dry-run --kierunek OBA
```

A Chromium window opens during the check. It has to be visible, because the site blocks a hidden (headless) browser. On a server without a screen, `xvfb-run` gives it a virtual one.

### Install on a server

The timers in `deploy/` expect the project in `~/intercity-sniffer`. On Debian or Ubuntu:

```bash
git clone https://github.com/pi0trdotsys/Intercity-Sniffer.git ~/intercity-sniffer
cd ~/intercity-sniffer
sudo apt install xvfb
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/playwright install --with-deps chromium
```

Create a bot with [@BotFather](https://t.me/BotFather) and send it one message. Put its token and your chat id in the file `telegram.env` in the same folder. Never add this file to git:

```
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

The bot writes in Polish. For English add the line `INTERCITY_LANG=en` to the same file.

Then turn the timers on:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/intercity-*.{service,timer} ~/.config/systemd/user/
systemctl --user enable --now intercity-sniffer.timer intercity-pytanie.timer
sudo loginctl enable-linger $USER   # keeps the timers running when you are not logged in
```

The report comes daily at 08:00 and the question on Thursday at 19:00 and Sunday at 12:00, always in Polish time. Use a home connection: intercity.pl blocks the addresses of cloud servers.

### Update

Run `git pull` on the server, or copy all the modules from your computer. Then check the result without sending anything. The timers start a new process each time, so there is nothing to restart.

```bash
rsync -av *.py user@host:intercity-sniffer/
ssh user@host 'cd ~/intercity-sniffer && xvfb-run -a venv/bin/python3 intercity_checker.py --dry-run'
```

## Usage

**Where you are:** in the chat with the bot choose 📎 → **Location** (once or live), or type `/wro` or `/klc`. The bot remembers the city, so one tap on arrival is enough. If it knows nothing newer than 14 days, it shows both directions.

**When you want to go:** send `/go` with a date. `/jade` means the same, and both understand Polish and English words, whatever language the bot writes in.

| You type | It means |
|---|---|
| `/go 27.12`, `/go 27.12.2026`, `/go 2026-12-27` | that date (day, then month); without a year, the next time it comes |
| `/go fri` (`mon` `tue` `wed` `thu` `fri` `sat` `sun`) | the next Friday (Monday to Sunday), never today |
| `/go today`, `/go tomorrow` | today, tomorrow |
| `/go none` | forget the date |

The bot does not answer right away: it reads your messages when it prepares the next report. A date it does not understand is ignored and the previous one stays.

### Language

The reports, questions and error messages are in Polish unless you set `INTERCITY_LANG=en`. In the server setup above it goes into `telegram.env`; by hand, put it before the command:

```bash
INTERCITY_LANG=en python3 intercity_checker.py --dry-run --kierunek OBA
```

The names of stations stay in Polish.

**Options for running it by hand:**

| Option | What it does |
|---|---|
| `--dry-run` | prints the report instead of sending it and does not save anything |
| `--kierunek OBA` | sets the direction: `WRO_KLC`, `KLC_WRO` or `OBA` (both) |
| `--na 27.12` | uses this travel date instead of the one from `/go` |

## How it works

```
your phone ──location, /go────▶ Telegram ◀──report── intercity_checker.py ◀── visible Chromium ◀── ebilet.intercity.pl
                                                        (direction)           (Playwright)        (undocumented API)
```

The site is protected by Akamai Bot Manager, and most of the design follows from that:

- **A real browser window:** plain HTTP requests get error 418, and headless Chromium is blocked even with `--headless=new`. Every request is a `fetch()` made inside a visible Chromium tab.
- **A new session for every day:** the risk score grows with the number of requests in one session. One long session was blocked on the fifth of seven days, so each checked day starts with clean cookies.
- **The `grm` flag is ignored:** it should say whether a train has a seat map, but a train with `grm=0` had a working one. The program tries every direct train.
- **No cloud servers:** GitHub Actions machines are blocked at the network level. The `daily-check.yml` workflow has no schedule and stays only for manual tests.
- **Few requests:** ordinary weekdays are skipped and there are pauses between requests. One failed day does not spoil the report. You get an error message only when no day could be checked.

## Your own route

The bot is made for one person: one bot, one chat, one location. For another route, fork the repository and change `ROUTES` in `intercity_checker.py` and the cities in `lokalizacja.py`.

Station codes (EVA/IBNR) are public. The seat-reservation codes (GRM) have to be read from the traffic of the site with `intercity_sniff.py` and mitmproxy; the instructions are at the top of that file. The log it writes contains cookies from your browser, so do not share it.

## Privacy

- The program connects only to intercity.pl and to the Telegram Bot API.
- Of your location it saves only the city and the time, never the coordinates. They are in `state.json` next to the program, together with your travel date.
- Messages from other chats are ignored.

## Tech stack

- Python 3.12+
- [Playwright](https://playwright.dev/python/) with a visible Chromium window
- requests and the Telegram Bot API
- tzdata (time zones)
- systemd user timers (`deploy/`)

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover the holiday calendar, location and travel dates, verdicts, the report, error messages in both languages and hiding the token. They need no network, browser or Telegram bot. GitHub Actions runs them on every pull request.

## Project status

Active. Known limitations:

- It uses an internal API without documentation, which can change without notice.
- It checks only direct trains between Wrocław Główny and Kielce.

## License

MIT, see [LICENSE](LICENSE).

This is an unofficial project, not connected with PKP Intercity S.A.
