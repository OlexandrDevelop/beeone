# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ukrainian localization module (FND-009).

Implements:
1. Validators: EDRPOU, RNOKPP, IBAN UA.
2. Formats: date (dd.mm.yyyy), number (# ###,##).
3. Amount in words: uk (declensions, UAH/USD/EUR) and en.
"""

import datetime
from decimal import Decimal
import re

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


# ------------------------------------------------------------------ Validators

def validate_edrpou(code: str) -> str:
    """Validate Ukrainian EDRPOU code (8 digits, DPS checksum algorithm)."""
    if not isinstance(code, str):
        code = str(code) if code is not None else ""
    val_str = code.strip()
    if not (val_str.isdigit() and len(val_str) == 8):
        msg = f"Код ЄДРПОУ «{code}» не пройшов перевірку: має містити рівно 8 цифр"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    val = int(val_str)
    digits = [int(c) for c in val_str]
    if val < 30000000 or val > 60000000:
        w1 = [1, 2, 3, 4, 5, 6, 7]
        w2 = [3, 4, 5, 6, 7, 8, 9]
    else:
        w1 = [7, 1, 2, 3, 4, 5, 6]
        w2 = [9, 3, 4, 5, 6, 7, 8]

    s = sum(digits[i] * w1[i] for i in range(7))
    r = s % 11
    if r == 10:
        s = sum(digits[i] * w2[i] for i in range(7))
        r = s % 11
        if r == 10:
            r = 0

    if r != digits[7]:
        msg = f"Код ЄДРПОУ «{code}» не пройшов перевірку контрольної цифри"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    return val_str


check_edrpou = validate_edrpou


def validate_rnokpp(code: str) -> str:
    """Validate Ukrainian RNOKPP / TIN code (10 digits, checksum algorithm)."""
    if not isinstance(code, str):
        code = str(code) if code is not None else ""
    val_str = code.strip()
    if not (val_str.isdigit() and len(val_str) == 10):
        msg = f"РНОКПП «{code}» некоректний: має містити рівно 10 цифр"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    digits = [int(c) for c in val_str]
    w = [-1, 5, 7, 9, 4, 6, 10, 5, 7]
    s = sum(digits[i] * w[i] for i in range(9))
    r = (s % 11) % 10

    if r != digits[9]:
        msg = f"РНОКПП «{code}» не пройшов перевірку контрольної цифри"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    return val_str


check_rnokpp = validate_rnokpp


def validate_iban(iban: str):
    """Validate Ukrainian IBAN (29 chars, starts with UA, mod-97 check)."""
    raw_str = str(iban or "").strip()
    clean_iban = re.sub(r"\s+", "", raw_str).upper()

    if not clean_iban:
        msg = "IBAN порожній"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    if not (clean_iban.startswith("UA") and len(clean_iban) == 29 and clean_iban[2:].isdigit()):
        msg = f"IBAN України має містити 29 символів і починатися з UA: «{iban}»"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    rearranged = clean_iban[4:] + clean_iban[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    if int(digits) % 97 != 1:
        msg = f"IBAN «{iban}» не пройшов перевірку контрольних цифр"
        if frappe and hasattr(frappe, "throw"):
            frappe.throw(msg, exc=getattr(frappe, "ValidationError", Exception))
        raise ValueError(msg)

    return clean_iban


check_iban = validate_iban


# ------------------------------------------------------------------ Formats

def format_date(value, lang: str = "uk") -> str:
    """Format date to dd.mm.yyyy for uk and en."""
    if not value:
        return ""
    if isinstance(value, str):
        val_clean = value.strip()
        if not val_clean:
            return ""
        d = datetime.date.fromisoformat(val_clean[:10])
    elif isinstance(value, (datetime.date, datetime.datetime)):
        d = value
    else:
        d = value
    return f"{d.day:02d}.{d.month:02d}.{d.year:04d}"


def format_number(value, lang: str = "uk") -> str:
    """Format number to '# ###,##' with space separator and comma decimal."""
    if value is None or value == "":
        return "0,00"
    val = Decimal(str(value))
    is_neg = val < 0
    val = abs(val)
    quantized = f"{val:.2f}"
    whole, frac = quantized.split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    grouped_whole = " ".join(groups)
    sign = "-" if is_neg else ""
    return f"{sign}{grouped_whole},{frac}"


def get_beeone_formats() -> dict:
    """beeone_formats hook definition for uk and en."""
    pattern = {
        "date_pattern": "dd.mm.yyyy",
        "number_pattern": "# ###,##",
    }
    return {
        "uk": dict(pattern),
        "en": dict(pattern),
    }


def get_beeone_validators() -> dict:
    """beeone_validators hook definition."""
    return {
        "edrpou": "beeone_app.core.localization.validate_edrpou",
        "rnokpp": "beeone_app.core.localization.validate_rnokpp",
        "iban": "beeone_app.core.localization.validate_iban",
        "iban_ua": "beeone_app.core.localization.validate_iban",
    }


def get_amount_in_words_hooks() -> dict:
    """amount_in_words hook definition for uk and en."""
    return {
        "uk": "beeone_app.core.localization.amount_in_words_uk",
        "en": "beeone_app.core.localization.amount_in_words_en",
    }


def amount_in_words_uk(value, currency: str = "UAH") -> str:
    """amount_in_words hook handler for uk."""
    return amount_in_words(value, currency=currency, lang="uk")


def amount_in_words_en(value, currency: str = "UAH") -> str:
    """amount_in_words hook handler for en."""
    return amount_in_words(value, currency=currency, lang="en")


# ------------------------------------------------------------------ Amount in words

UA_UNITS = {
    False: ["", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"],
    True: ["", "одна", "дві", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"],
}
UA_TEENS = [
    "десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять",
    "п'ятнадцять", "шістнадцять", "сімнадцять", "вісімнадцять", "дев'ятнадцять"
]
UA_TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев'яносто"]
UA_HUNDREDS = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот", "вісімсот", "дев'ятсот"]

UA_SCALES = [
    None,
    ("тисяча", "тисячі", "тисяч", True),
    ("мільйон", "мільйони", "мільйонів", False),
    ("мільярд", "мільярди", "мільярдів", False),
]

CURRENCIES_UA = {
    "UAH": {
        "main": ("гривня", "гривні", "гривень"),
        "sub": ("копійка", "копійки", "копійок"),
        "feminine": True,
    },
    "USD": {
        "main": ("долар", "долари", "доларів"),
        "sub": ("цент", "центи", "центів"),
        "feminine": False,
    },
    "EUR": {
        "main": ("євро", "євро", "євро"),
        "sub": ("цент", "центи", "центів"),
        "feminine": False,
    },
}

EN_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
EN_TEENS = [
    "ten", "eleven", "twelve", "thirteen", "fourteen",
    "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"
]
EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
EN_SCALES = ["", "thousand", "million", "billion"]

CURRENCIES_EN = {
    "UAH": {
        "single": "hryvnia",
        "plural": "hryvnias",
        "sub_single": "kopiyka",
        "sub_plural": "kopiyok",
    },
    "USD": {
        "single": "dollar",
        "plural": "dollars",
        "sub_single": "cent",
        "sub_plural": "cents",
    },
    "EUR": {
        "single": "euro",
        "plural": "euros",
        "sub_single": "cent",
        "sub_plural": "cents",
    },
}


def _plural_ua(number: int, forms: tuple[str, str, str]) -> str:
    if 11 <= number % 100 <= 14:
        return forms[2]
    if number % 10 == 1:
        return forms[0]
    if 2 <= number % 10 <= 4:
        return forms[1]
    return forms[2]


def _triple_ua(number: int, feminine: bool) -> list[str]:
    words = [UA_HUNDREDS[number // 100]]
    rest = number % 100
    if 10 <= rest <= 19:
        words.append(UA_TEENS[rest - 10])
    else:
        words += [UA_TENS[rest // 10], UA_UNITS[feminine][rest % 10]]
    return [w for w in words if w]


def _en_triple(num: int) -> str:
    parts = []
    if num >= 100:
        parts.append(EN_ONES[num // 100] + " hundred")
        num %= 100
    if 10 <= num <= 19:
        parts.append(EN_TEENS[num - 10])
    elif num >= 20:
        t = EN_TENS[num // 10]
        o = EN_ONES[num % 10]
        parts.append(f"{t} {o}".strip() if o else t)
    elif num > 0:
        parts.append(EN_ONES[num])
    return " ".join(parts)


def _en_words_num(n: int) -> str:
    if n == 0:
        return "zero"
    parts = []
    scale = 0
    while n > 0:
        n, rem = divmod(n, 1000)
        if rem:
            w = _en_triple(rem)
            if EN_SCALES[scale]:
                w += " " + EN_SCALES[scale]
            parts.insert(0, w)
        scale += 1
    return " ".join(parts)


def amount_in_words(amount, currency: str = "UAH", lang: str = "uk") -> str:
    """Write monetary amount in words for uk and en."""
    cents = int(round(abs(float(amount or 0)) * 100))
    whole, kop = divmod(cents, 100)
    curr_upper = (currency or "UAH").upper()
    lang_clean = (lang or "uk").lower().split("-")[0].split("_")[0]

    if lang_clean == "en":
        curr_info = CURRENCIES_EN.get(curr_upper, CURRENCIES_EN["UAH"])
        words = _en_words_num(whole)
        curr_word = curr_info["single"] if whole == 1 else curr_info["plural"]
        sub_word = curr_info["sub_single"] if kop == 1 else curr_info["sub_plural"]

        if kop > 0:
            res = f"{words} {curr_word} {kop:02d} {sub_word}" if whole == 0 else f"{words} {curr_word} {kop} {sub_word}"
        else:
            res = f"{words} {curr_word}"
        return res[0].upper() + res[1:]

    # Default to Ukrainian
    curr_info = CURRENCIES_UA.get(curr_upper, CURRENCIES_UA["UAH"])
    main_forms = curr_info["main"]
    sub_forms = curr_info["sub"]
    main_feminine = curr_info["feminine"]

    parts = []
    scale = 0
    rest = whole
    while rest:
        rest, chunk = divmod(rest, 1000)
        if chunk:
            if scale == 0:
                words = _triple_ua(chunk, main_feminine)
            else:
                forms = UA_SCALES[scale]
                words = _triple_ua(chunk, forms[3]) + [_plural_ua(chunk, forms)]
            parts = words + parts
        scale += 1

    text = " ".join(parts) or "нуль"
    main_word = _plural_ua(whole, main_forms)
    sub_word = _plural_ua(kop, sub_forms)
    res = f"{text} {main_word} {kop:02d} {sub_word}".strip()
    return res[0].upper() + res[1:]


money_in_words = amount_in_words


def apply_number_format():
    """Set System Settings.number_format to the number_pattern of beeone_formats (installed and existing sites)."""
    from frappe.beeone.localization import get_number_pattern

    pattern = get_number_pattern("uk")
    if pattern and frappe.db.get_single_value("System Settings", "number_format") != pattern:
        frappe.db.set_single_value("System Settings", "number_format", pattern)
        frappe.clear_cache()


def apply_date_format():
    """System Settings.date_format is dd.mm.yyyy (Ukraine); a site that has the stock dd-mm-yyyy gets it (T-2905), another choice stays."""
    current = frappe.db.get_single_value("System Settings", "date_format")
    default = frappe.db.get_default("date_format")
    if current in (None, "", "dd-mm-yyyy"):
        frappe.db.set_single_value("System Settings", "date_format", "dd.mm.yyyy")
        current = "dd.mm.yyyy"
    # boot and frappe.datetime read the default, set_single_value skips System Settings.on_update (T-2906)
    if current == "dd.mm.yyyy" and default != current:
        frappe.db.set_default("date_format", current)
        frappe.clear_cache()
