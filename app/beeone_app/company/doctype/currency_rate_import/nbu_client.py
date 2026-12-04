# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Client of the open NBU exchange-rate API (KOM-053).

Source: docs/компанія/завантаження-курсів-валют.md, "Кроки алгоритму" 1.
"""

import time

import requests

URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"
ATTEMPTS = 3
RETRY_PAUSE = 2  # seconds between attempts; tests set 0
TIMEOUT = 30


class NbuError(Exception):
    """The NBU did not answer correctly for the date after all attempts."""


def fetch_day(date) -> list[dict]:
    """Rates of all currencies for the date: [{r030, txt, rate, cc, exchangedate}].

    Network error, status other than 200 or an invalid body is a failed attempt; after ATTEMPTS
    attempts NbuError is raised.
    """
    url = f"{URL}?json&date={date.strftime('%Y%m%d')}"
    last_error = None
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(RETRY_PAUSE)
        try:
            response = requests.get(url, timeout=TIMEOUT)
            if response.status_code != 200:
                last_error = f"HTTP {response.status_code}"
                continue
            data = response.json()
            if not isinstance(data, list):
                last_error = "unexpected response"
                continue
            return data
        except (requests.RequestException, ValueError) as exc:
            last_error = str(exc)
    raise NbuError(f"{date.isoformat()}: {last_error}")
