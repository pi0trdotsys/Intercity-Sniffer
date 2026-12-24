# Intercity Sniffer

**Unofficial watchdog for free seats on intercity.pl trains · Nieoficjalny watchdog wolnych miejsc w pociągach intercity.pl**

> Unofficial seat-availability watcher for [intercity.pl](https://www.intercity.pl). One Telegram message a day: can you ride Wrocław ⟷ Kielce, and is it time to buy?

<div align="center">

[![license](https://img.shields.io/github/license/pi0trdotsys/Intercity-Sniffer?style=flat-square&color=black)](LICENSE)
![status](https://img.shields.io/badge/status-unofficial-black?style=flat-square)
![python](https://img.shields.io/badge/python-3.12%2B-black?style=flat-square)
![engine](https://img.shields.io/badge/engine-Playwright-black?style=flat-square)
![deploy](https://img.shields.io/badge/deploy-systemd-black?style=flat-square)
[![commit](https://img.shields.io/github/last-commit/pi0trdotsys/Intercity-Sniffer?style=flat-square&color=black)](https://github.com/pi0trdotsys/Intercity-Sniffer/commits/main)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/pi0trdotsys/Intercity-Sniffer?style=flat-square)](https://scorecard.dev/viewer/?uri=github.com/pi0trdotsys/Intercity-Sniffer)

</div>

<br>

```
your phone ──location──▶ Telegram ◀── intercity_checker.py ◀── headed Chromium ◀── ebilet.intercity.pl
                                            (direction)         (Playwright)       (reverse-engineered API)
```

## Features

Answers one question once a day - *can I take the train that day, and should I buy now?* - aimed at weekends and holidays, when everyone travels and seats (and cheap fares) vanish from day one of sales.

- **The first line is the answer**, so it shows in the notification preview.
- **Shows the nearest ride.** Right under the verdict: the first train with a free 2nd-class seat among the days it checks, e.g. `🚆 Najbliższy wyjazd: jutro o 18:04 🟧 zostało 7 miejsc (3% wolnych)`.
- **Direction follows you.** Share your location with the bot (or send `/wro`, `/klc`) and it reports the way you actually need to go: in Wrocław → to Kielce, in Kielce → back. Only the city and a timestamp are stored, never coordinates. No location (or older than 14 days): both directions.
- **Looks as far ahead as you can buy.** Sales open exactly 30 days before departure. It checks the next 3 days plus every Friday–Sunday and holiday in that window - where seats run out.
- **Knows when you want to go.** Tell the bot `/jade 27.12` (or `/jade pt`, `/jade jutro`) and that day moves to the top of the report with its own verdict, until the day passes. `/jade brak` clears it. If sales for that day haven't opened yet, it tells you when they do.
- **Knows the calendar.** Polish holidays, long weekends (bridge days included) and when sales open for the next one.

```
🔥 Wrocław → Kielce: kup bilet na PT 04.12 — zostało 7 miejsc (3% wolnych)
🚆 Najbliższy wyjazd: PT 04.12 o 09:22 🟩 zostało 129 miejsc (55% wolnych)

Weekendy i święta
PT 04.12  09:22 🟩 129 · 18:04 🟧 7 · 20:39 🟨 30
SOB 05.12  08:45 🟩 147 · 17:34 🟨 56
CZW 24.12 🎉 Wigilia  10:03 🟨 106 · 18:04 🟩 200

🛒 Sprzedaż rusza
za 3 dni (01.12) · Nowy Rok: 31.12–03.01
```

**🟩 ≥50% free · 🟨 ≥20% · 🟧 some left, buy now · 🟥 none** - the number is free 2nd-class seats on that train. A day counts as fine if *any* train has room; on holidays, even 🟨 means "buy".

## Telling it where you are and when you want to go

In the bot's chat: 📎 → **Location** (one-off, or live), or just type `/wro` / `/klc`. It's read at the next run and remembered, so one tap on arrival is enough.

For the travel date, send `/jade` with:

| You type | It means |
|---|---|
| `/jade 27.12`, `/jade 27.12.2026`, `/jade 2026-12-27` | that date; without a year, its next occurrence |
| `/jade pt` (`pn` `wt` `sr` `czw` `pt` `sob` `nd`) | the next such weekday, never today |
| `/jade dzis`, `/jade jutro`, `/jade pojutrze` | today, tomorrow, the day after |
| `/jade brak` | forget the date |

The bot doesn't reply right away: messages are read at the next report. A date it can't parse is ignored and the previous one stays.

You don't have to remember: a second, browser-less timer (`zapytaj_o_lokalizacje.py`) asks on **Thursday 19:00** and **Sunday 12:00** and leaves a persistent keyboard in the chat — *send location · /wro · /klc · /jade pt · /jade sob · /jade nd · /jade brak*. One tap per question.

## Why this isn't a weekend scraper

`api-gateway.intercity.pl` sits behind Akamai Bot Manager. Plain HTTP gets `418`. Headless Chromium - even `--headless=new` - gets silently blocked on `ebilet.intercity.pl`. Every request here runs as `fetch()` from inside a real, **visible** Chromium tab (Playwright), because that's the only thing the site doesn't flag.

A few things learned the hard way, now baked in:

- **A fresh browser context per day.** Akamai's risk score climbs with request volume *within one session* - one long-lived session got hard-blocked on day 5 of 7. Each day now gets its own clean cookies.
- **The search endpoint's `grm` flag lies.** It's supposed to mean "seat map available." Confirmed empirically that it doesn't - a train flagged `grm=0` had a fully working seat map. Every direct connection is attempted now; the flag is ignored.
- **Cloud IPs don't work.** GitHub Actions runners get blocked at the network level regardless of the headless workaround - the workflow stays in this repo for manual testing only, disabled as a schedule.
- **Errors read like a person wrote them.** Akamai block, DNS hiccup, timeout, malformed API response - each gets a plain-language line on Telegram instead of a raw traceback.
- **Don't over-ask.** A broken day is marked `brak danych` (timeout) or `🚫 blokada` (Akamai block) instead of sinking the whole report, and a blocked day never counts as sold out or as free; it fails loudly only if *no* day worked. Plain-language errors on Telegram, bot token masked.

## Tech stack

Python 3.12+, [Playwright](https://playwright.dev/python/) (visible Chromium), `requests`, `tzdata`; Telegram Bot API for messages; `systemd --user` timer for scheduling (`deploy/`).

## Getting started

```bash
pip install -r requirements.txt
playwright install chromium

TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 intercity_checker.py
python3 intercity_checker.py --dry-run --kierunek OBA   # print both directions, send nothing
python3 intercity_checker.py --dry-run --na 27.12       # same, with 27.12 as your travel date
```

Needs a real (or virtual) display - `xvfb-run` on a headless Linux box works identically to a physical screen, headless Chromium does not. Routes live in the `ROUTES` dict; EVA/IBNR station codes transfer directly, GRM (seat-reservation) codes need a manual sniff.

## Tests

The pure logic (holiday calendar, location and travel-date handling, verdicts, report formatting, error messages, token masking) is covered by pytest and needs no network, browser or Telegram credentials:

```bash
pip install -r requirements-dev.txt
pytest
```

The same suite runs on every push and pull request (`.github/workflows/tests.yml`).

## Deployment

Two `systemd --user` timers on an always-on Linux box (`deploy/`): the report daily at 08:00 (via `xvfb-run`) and the location and travel-date question Thu 19:00 / Sun 12:00. Timezones are pinned in the timers (`Europe/Warsaw`), so DST is handled regardless of the host's zone.

```bash
cp deploy/intercity-*.{service,timer} ~/.config/systemd/user/
systemctl --user enable --now intercity-sniffer.timer intercity-pytanie.timer
sudo loginctl enable-linger $USER   # keep the timer alive without a login session
```

To update an existing install, copy all the modules, then check the result without sending anything. The timers start a fresh process each time, so there is nothing to restart:

```bash
rsync -av *.py user@host:intercity-sniffer/
ssh user@host 'cd ~/intercity-sniffer && xvfb-run -a venv/bin/python3 intercity_checker.py --dry-run'
```

## Run your own

The bot is single-user by design: one Telegram bot, one chat, one location. To use it yourself, fork the repo and:

1. Create a bot with [@BotFather](https://t.me/BotFather), message it once, and put the token and your chat id in `telegram.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) — never in git.
2. Adjust `ROUTES` and the city coordinates in `lokalizacja.py` for your own route.
3. Deploy as above. Use a home/residential connection: cloud IPs are blocked by intercity.pl.

## Disclaimer

Unofficial, unaffiliated with PKP Intercity S.A. Built on an undocumented internal API that can change without notice. Read-only - checks availability, never books or buys.

## Project status

Active

## License

MIT - see [LICENSE](LICENSE).
