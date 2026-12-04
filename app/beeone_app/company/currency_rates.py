"""Currency rates API (KOM-048): rate on a date, conversion to the accounting currency, batch cache.

Source of truth: docs/компанія/курси-валют.md. The rate is the amount of the accounting currency
for `multiplicity` units of the foreign currency: accounting = amount * rate / multiplicity.
"""

import contextlib
from datetime import date as _date

import frappe
from frappe.utils import flt, getdate

DOCTYPE = "Currency Rate"
SOURCE_NBU = "nbu"


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _multi_currency_enabled():
    from beeone_app.company.settings import is_enabled

    return is_enabled("use_multi_currency")


def _day(value):
    return getdate(value)


# ---------------------------------------------------------------- batch cache

def _cache():
    """The cache dict of the active batch_cache() or None outside of it."""
    return getattr(frappe.local, "hf_currency_rate_cache", None)


def reset_cache():
    """Drop the cached slices (called on write or delete of a Currency Rate)."""
    cache = _cache()
    if cache is not None:
        cache.clear()


@contextlib.contextmanager
def batch_cache():
    """Cache get_rate() by (currency, date) inside a batch posting; reset on write/delete of a Currency Rate.

    Outside the manager there is no cache, so a changed rate is seen at once.
    """
    from beeone_app.company.doctype.currency_rate.currency_rate import CurrencyRate

    outer = _cache()
    if outer is not None:
        # nested batches share the outer cache
        yield
        return

    frappe.local.hf_currency_rate_cache = {}
    saved = {}
    for hook in ("on_update", "after_insert", "on_trash"):
        saved[hook] = CurrencyRate.__dict__.get(hook)
        original = getattr(CurrencyRate, hook, None)

        def wrapper(self, *args, _original=original, **kwargs):
            reset_cache()
            if _original is not None:
                return _original(self, *args, **kwargs)

        setattr(CurrencyRate, hook, wrapper)
    try:
        yield
    finally:
        for hook, own in saved.items():
            if own is None:
                with contextlib.suppress(AttributeError):
                    delattr(CurrencyRate, hook)
            else:
                setattr(CurrencyRate, hook, own)
        frappe.local.hf_currency_rate_cache = None


# ---------------------------------------------------------------- rate on a date

def _lookup(currency, day):
    found = frappe.db.get_value(
        DOCTYPE,
        {"currency": currency, "rate_date": ["<=", day]},
        ["rate", "multiplicity", "rate_date"],
        order_by="rate_date desc, creation desc",
    )
    if not found:
        return None
    rate, multiplicity, rate_date = found
    return {"rate": flt(rate), "multiplicity": int(multiplicity or 1), "rate_date": getdate(rate_date)}


def get_rate(currency, date):
    """Slice of the latest: the last record of the currency with rate_date <= date, or None.

    The accounting currency (and any currency without multi-currency mode) is always 1/1.
    """
    day = _day(date)
    if not currency or currency == _accounting_currency() or not _multi_currency_enabled():
        return {"rate": 1, "multiplicity": 1, "rate_date": day}

    cache = _cache()
    key = (currency, day)
    if cache is not None and key in cache:
        found = cache[key]
    else:
        found = _lookup(currency, day)
        if cache is not None:
            cache[key] = found
    return dict(found) if found else None


def require_rate(currency, date):
    """get_rate() that refuses a missing rate; `stale` is True when the rate is older than the date."""
    day = _day(date)
    found = get_rate(currency, day)
    if found is None:
        frappe.throw(f"Не встановлено курс валюти „{currency}“ на {day.strftime('%d.%m.%Y')}")
    found["stale"] = found["rate_date"] < day
    return found


def unit_rate(rate, multiplicity):
    """Rate per one unit of the currency."""
    return flt(rate) / (int(multiplicity or 1) or 1)


def to_accounting(amount, currency, date):
    """amount * rate / multiplicity rounded to 0.01."""
    found = require_rate(currency, date)
    return round(flt(amount) * found["rate"] / found["multiplicity"], 2)


def from_accounting(amount, currency, date):
    """Reverse of to_accounting: amount * multiplicity / rate rounded to 0.01."""
    found = require_rate(currency, date)
    return round(flt(amount) * found["multiplicity"] / found["rate"], 2)


# ---------------------------------------------------------------- periods

def rates_for_period(currency, date_from, date_to):
    """Records of the currency in [date_from, date_to], ascending by date."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={"currency": currency, "rate_date": ["between", [_day(date_from), _day(date_to)]]},
        fields=["rate", "multiplicity", "rate_date", "source"],
        order_by="rate_date asc, creation asc",
    )
    return [
        {
            "rate": flt(r["rate"]),
            "multiplicity": int(r["multiplicity"] or 1),
            "rate_date": getdate(r["rate_date"]),
            "source": r["source"],
        }
        for r in rows
    ]


def rates_at_month_end(currency, year, month):
    """Slice on the last calendar day of the month; None when there is no record."""
    from frappe.utils import get_last_day

    last_day = get_last_day(_date(int(year), int(month), 1))
    return get_rate(currency, last_day)


def last_loaded_date(currency):
    """The last rate_date with source = nbu, or None."""
    value = frappe.db.get_value(
        DOCTYPE,
        {"currency": currency, "source": SOURCE_NBU},
        "rate_date",
        order_by="rate_date desc",
    )
    return getdate(value) if value else None
