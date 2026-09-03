# Intercity Sniffer

> Unofficial seat-availability watcher for [intercity.pl](https://www.intercity.pl). Reverse-engineered API, headed-browser bypass, one Telegram message twice a day.

<div align="center">

![status](https://img.shields.io/badge/status-unofficial-black?style=flat-square)
![python](https://img.shields.io/badge/python-3.12%2B-black?style=flat-square)
![engine](https://img.shields.io/badge/engine-Playwright-black?style=flat-square)
![deploy](https://img.shields.io/badge/deploy-systemd-black?style=flat-square)
[![commit](https://img.shields.io/github/last-commit/pi0trdotsys/intercity-sniffer?style=flat-square&color=black)](https://github.com/pi0trdotsys/intercity-sniffer/commits/main)

</div>

<br>

```
ebilet.intercity.pl ──▶ headed Chromium ──▶ intercity_checker.py ──▶ Telegram
     ▲                    (Playwright)         reverse-engineered
     └── intercity_sniff.py (mitmproxy)              API calls
```

## What it does

Checks direct trains 7 days out, on two routes, twice daily — and sends one compact Telegram message per run. No seat numbers, no scrolling through a seat picker: each wagon gets a 10-segment bar, colored by how empty it is.

```
📅 CZW 10.09
   🚄 IC 6206 STRYJEŃSKA  18:05→21:20
      🟩 klasa 2: 120 wolnych
        ↳ wagon 2:  🟨🟨🟨🟨🟨⬜⬜⬜⬜⬜  21/46
        ↳ wagon 3:  🟩🟩🟩🟩🟩🟩⬜⬜⬜⬜  36/56
```

**🟩 ≥50% free · 🟨 ≥20% · 🟧 some · 🟥 none** — same color language for the wagon bar and the train-level indicator above it. One glance, no reading required.

## Why this isn't a weekend scraper

`api-gateway.intercity.pl` sits behind Akamai Bot Manager. Plain HTTP gets `418`. Headless Chromium — even `--headless=new` — gets silently blocked on `ebilet.intercity.pl`. Every request here runs as `fetch()` from inside a real, **visible** Chromium tab (Playwright), because that's the only thing the site doesn't flag.

A few things learned the hard way, now baked in:

- **A fresh browser context per day.** Akamai's risk score climbs with request volume *within one session* — one long-lived session got hard-blocked on day 5 of 7. Each day now gets its own clean cookies.
- **The search endpoint's `grm` flag lies.** It's supposed to mean "seat map available." Confirmed empirically that it doesn't — a train flagged `grm=0` had a fully working seat map. Every direct connection is attempted now; the flag is ignored.
- **Cloud IPs don't work.** GitHub Actions runners get blocked at the network level regardless of the headless workaround — the workflow stays in this repo for manual testing only, disabled as a schedule.
- **Errors read like a person wrote them.** Akamai block, DNS hiccup, timeout, malformed API response — each gets a plain-language line on Telegram instead of a raw traceback.
- **Two routes, one script, free heartbeat.** `WRO_KLC` (Wrocław Główny → Kielce, evening) and `KLC_WRO` (Kielce → Wrocław Główny, morning) run ~12h apart. Two silences in a row means something's actually wrong.

## Routes

| `INTERCITY_ROUTE` | Direction | Runs at |
|---|---|---|
| `WRO_KLC` *(default)* | Wrocław Główny → Kielce | 20:00 |
| `KLC_WRO` | Kielce → Wrocław Główny | 08:00 |

Add a new one in the `ROUTES` dict at the top of `intercity_checker.py` — EVA/IBNR station codes transfer directly; GRM (seat-reservation subsystem) codes need a manual sniff to confirm.

## Running it

```bash
pip install -r requirements.txt
playwright install chromium

TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 intercity_checker.py
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... INTERCITY_ROUTE=KLC_WRO python3 intercity_checker.py
```

Needs a real (or virtual) display — `xvfb-run` on a headless Linux box works identically to a physical screen, headless Chromium does not.

## Deployment

Runs on an always-on Linux box via `systemd --user` timers (`~/.config/systemd/user/intercity-sniffer-{wro-klc,klc-wro}.{service,timer}`), triggered through `xvfb-run`. Timezone is pinned explicitly per timer (`OnCalendar=... Europe/Warsaw`) rather than relying on the host's — correct through DST either way, independent of what timezone the machine itself runs in.

```bash
systemctl --user enable --now intercity-sniffer-wro-klc.timer intercity-sniffer-klc-wro.timer
sudo loginctl enable-linger $USER   # keep the timers alive without a login session
```

## Disclaimer

Unofficial, unaffiliated with PKP Intercity S.A. Built on an undocumented internal API that can change without notice. Read-only — checks availability, never books or buys.
