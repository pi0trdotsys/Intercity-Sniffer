#!/usr/bin/env python3
"""
Pyta na Telegramie, gdzie użytkownik jest, żeby nie musiał pamiętać o
wysyłaniu lokalizacji. Wiadomość ma stałą klawiaturę z jednym dotknięciem:
"wyślij lokalizację" (prawdziwa lokalizacja z telefonu) albo /wro, /klc.
Odpowiedź zbiera intercity_checker.py przy następnym raporcie (patrz
lokalizacja.py). Bez przeglądarki - wysyłka trwa sekundę.
"""

import json
import os
import time

import requests

import lokalizacja


def main() -> None:
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    stan = lokalizacja.wczytaj_stan()
    miasto = stan.get("miasto")
    if miasto in lokalizacja.MIASTA:
        wiek = lokalizacja._wiek(time.time() - stan.get("ts", 0))
        znane = f"Ostatnio: {lokalizacja.MIASTA[miasto][0]} ({wiek})."
    else:
        znane = "Nie znam jeszcze Twojej lokalizacji."
    klawiatura = {
        "keyboard": [
            [{"text": "📍 Wyślij lokalizację", "request_location": True}],
            [{"text": "/wro"}, {"text": "/klc"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={
            "chat_id": chat_id,
            "text": f"Gdzie jesteś? {znane}\nDotknij przycisku, a raport pokaże właściwy kierunek.",
            "reply_markup": json.dumps(klawiatura),
        },
        timeout=20,
        proxies={"http": None, "https": None},
    )
    resp.raise_for_status()


if __name__ == "__main__":
    main()
