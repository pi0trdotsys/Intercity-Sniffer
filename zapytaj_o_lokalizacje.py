#!/usr/bin/env python3
"""
Pyta na Telegramie, gdzie użytkownik jest i kiedy chciałby jechać, żeby nie
musiał pamiętać o wysyłaniu lokalizacji ani terminu. Wiadomość ma stałą
klawiaturę z jednym dotknięciem: "wyślij lokalizację" (prawdziwa lokalizacja
z telefonu), /wro, /klc oraz /jade z terminem (pt, sob, nd, brak; inną datę
można dopisać ręcznie, np. "/jade 27.12"). Odpowiedzi zbiera
intercity_checker.py przy następnym raporcie (patrz lokalizacja.py i plan.py). Bez przeglądarki - wysyłka trwa sekundę.
"""

import json
import os
import time
from datetime import datetime

import requests

import kalendarz
import lokalizacja
import plan


def main() -> None:
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    stan = lokalizacja.wczytaj_stan()
    miasto = stan.get("miasto")
    if miasto in lokalizacja.MIASTA:
        wiek = lokalizacja._wiek(time.time() - stan.get("ts", 0))
        znane = f"Ostatnio: {lokalizacja.MIASTA[miasto][0]} ({wiek})."
    else:
        znane = "Nie znam jeszcze Twojej lokalizacji."
    termin = plan.aktualny(stan, datetime.now(kalendarz.STREFA).date())
    plan_znany = f"Plan: {termin:%d.%m}." if termin else "Nie wiem jeszcze, kiedy chcesz jechać."
    klawiatura = {
        "keyboard": [
            [{"text": "📍 Wyślij lokalizację", "request_location": True}],
            [{"text": "/wro"}, {"text": "/klc"}],
            [{"text": "/jade pt"}, {"text": "/jade sob"}, {"text": "/jade nd"}],
            [{"text": "/jade brak"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={
            "chat_id": chat_id,
            "text": (
                f"Gdzie jesteś? {znane}\n"
                f"Kiedy byś chciał jechać? {plan_znany}\n"
                "Dotknij przycisku (albo napisz np. /jade 27.12), a raport pokaże "
                "właściwy kierunek i Twój termin."
            ),
            "reply_markup": json.dumps(klawiatura),
        },
        timeout=20,
        proxies={"http": None, "https": None},
    )
    resp.raise_for_status()


if __name__ == "__main__":
    main()
