# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency: amount in words by the currency word forms (KOM-036).

Source: docs/компанія/валюти.md (Форми слів для суми прописом; Форма елемента; Відкриті питання).
The whole part is written in words, the fractional part in digits with the name of the
subordinate unit: «Сто двадцять три гривні 45 копійок».
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.core.localization import (
    UA_SCALES,
    _plural_ua,
    _triple_ua,
    amount_in_words as _core_amount_in_words,
)

EXAMPLE_AMOUNT = "1234.56"

_FIELDS = (
    "fraction_digits",
    "words_main_forms",
    "words_main_gender",
    "words_fraction_forms",
    "words_fraction_gender",
)


def _forms(value):
    """Three word forms (1; 2-4; 5+) from a comma-separated string, or None."""
    parts = [p.strip() for p in (value or "").split(",")]
    if len(parts) != 3 or not all(parts):
        return None
    return tuple(parts)


def _settings(source):
    """Word settings from a Currency document / dict; None when the forms are not filled."""
    main = _forms(source.get("words_main_forms"))
    sub = _forms(source.get("words_fraction_forms"))
    if not main or not sub:
        return None
    digits = source.get("fraction_digits")
    return {
        "main": main,
        "main_gender": source.get("words_main_gender") or "masculine",
        "sub": sub,
        "digits": 2 if digits in (None, "") else int(digits),
    }


def _load(currency_code):
    values = frappe.db.get_value("Currency", currency_code, list(_FIELDS), as_dict=True)
    return _settings(values) if values else None


def _integer_words(number, gender):
    """Whole non-negative number in words; the units agree with the gender."""
    if number == 0:
        return "нуль"
    parts = []
    scale = 0
    rest = number
    while rest:
        rest, chunk = divmod(rest, 1000)
        if chunk:
            if scale == 0:
                words = _triple_ua(chunk, gender == "feminine")
                if gender == "neuter" and words and words[-1] == "один":
                    words[-1] = "одне"
            else:
                forms = UA_SCALES[scale]
                words = _triple_ua(chunk, forms[3]) + [_plural_ua(chunk, forms)]
            parts = words + parts
        scale += 1
    return " ".join(parts)


def _render(amount, settings):
    value = Decimal(str(amount or 0)).quantize(Decimal(1).scaleb(-settings["digits"]), rounding=ROUND_HALF_UP)
    negative = value < 0
    value = abs(value)
    whole = int(value)
    fraction = int((value - whole).scaleb(settings["digits"]))

    text = _integer_words(whole, settings["main_gender"])
    text = f"{text} {_plural_ua(whole, settings['main'])}"
    text = text[0].upper() + text[1:]
    if settings["digits"] > 0:
        text += f" {fraction:0{settings['digits']}d} {_plural_ua(fraction, settings['sub'])}"
    if negative and (whole or fraction):
        text = _("Мінус") + " " + text[0].lower() + text[1:]
    return text


def words(amount, currency_code):
    """Amount in words by the word forms of the Currency record."""
    settings = _load(currency_code)
    if not settings:
        frappe.throw(_("Для валюти „{0}“ не заповнено форми слів для суми прописом").format(currency_code))
    return _render(amount, settings)


def amount_example(doc):
    """Example 1 234,56 by the forms of the current, not yet saved document (form test field)."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    settings = _settings(doc)
    if not settings:
        return ""
    return _render(EXAMPLE_AMOUNT, settings)


def _digits_text(amount, currency_code, digits):
    value = Decimal(str(amount or 0)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    text = f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")
    return f"{text} {currency_code}"


def amount_in_words_uk(value, currency="UAH"):
    """amount_in_words handler for uk: currency word forms; amount in digits when not filled."""
    code = (currency or "UAH").upper()
    settings = _load(code)
    if settings:
        return _render(value, settings)
    if frappe.db.exists("Currency", code):
        digits = frappe.db.get_value("Currency", code, "fraction_digits")
        return _digits_text(value, code, 2 if digits in (None, "") else int(digits))
    return _core_amount_in_words(value, currency=code, lang="uk")
