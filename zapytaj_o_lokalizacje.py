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
from jezyk import dzien_miesiaca, po_angielsku, tr


def main() -> None:
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    stan = lokalizacja.wczytaj_stan()
    miasto = stan.get("miasto")
    if miasto in lokalizacja.MIASTA:
        wiek = lokalizacja._wiek(time.time() - stan.get("ts", 0))
        znane = f"{tr('Ostatnio', 'Last known')}: {lokalizacja.MIASTA[miasto][0]} ({wiek})."
    else:
        znane = tr("Nie znam jeszcze Twojej lokalizacji.", "I do not know your location yet.")
    termin = plan.aktualny(stan, datetime.now(kalendarz.STREFA).date())
    plan_znany = f"Plan: {dzien_miesiaca(termin)}." if termin else tr(
        "Nie wiem jeszcze, kiedy chcesz jechać.", "I do not know yet when you want to go.",
    )
    komendy = ["/go fri", "/go sat", "/go sun", "/go none"] if po_angielsku() else ["/jade pt", "/jade sob", "/jade nd", "/jade brak"]
    klawiatura = {
        "keyboard": [
            [{"text": tr("📍 Wyślij lokalizację", "📍 Send my location"), "request_location": True}],
            [{"text": "/wro"}, {"text": "/klc"}],
            [{"text": k} for k in komendy[:3]],
            [{"text": komendy[3]}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={
            "chat_id": chat_id,
            "text": tr(
                f"Gdzie jesteś? {znane}\n"
                f"Kiedy byś chciał jechać? {plan_znany}\n"
                "Dotknij przycisku (albo napisz np. /jade 27.12), a raport pokaże "
                "właściwy kierunek i Twój termin.",
                f"Where are you? {znane}\n"
                f"When do you want to go? {plan_znany}\n"
                "Tap a button (or type, for example, /go 27.12) and the report will show "
                "the right direction and your date.",
            ),
            "reply_markup": json.dumps(klawiatura),
        },
        timeout=20,
        proxies={"http": None, "https": None},
    )
    resp.raise_for_status()


if __name__ == "__main__":
    main()
