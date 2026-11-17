"""Built-in ISO 4217 currency classifier (data, not predefined elements)."""

import json
from functools import lru_cache
from pathlib import Path

import frappe

DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "iso4217.json"

FILL_FIELDS = (
    "numeric_code",
    "title",
    "symbol",
    "words_main_forms",
    "words_main_gender",
    "words_fraction_forms",
    "words_fraction_gender",
)


@lru_cache(maxsize=1)
def _load():
    with DATA_FILE.open(encoding="utf-8") as handle:
        return tuple(json.load(handle))


def _normalize(code):
    return (code or "").strip().upper()


def search(text):
    """Return classifier entries whose code, title or numeric code match `text`."""
    needle = (text or "").strip().casefold()
    if not needle:
        return [dict(row) for row in _load()]
    return [
        dict(row)
        for row in _load()
        if needle in row["code"].casefold()
        or needle in row["title"].casefold()
        or needle in row["numeric_code"]
    ]


def get(code):
    """Return the classifier entry for a letter code, or None."""
    code = _normalize(code)
    for row in _load():
        if row["code"] == code:
            return dict(row)
    return None


def fill_from_classifier(doc, code):
    """Fill a Currency doc from the classifier; keep the user's non-empty comment."""
    entry = get(code)
    if not entry:
        return None
    doc.currency_name = entry["code"]
    for fieldname in FILL_FIELDS:
        doc.set(fieldname, entry[fieldname])
    return doc


@frappe.whitelist()
def pick_from_classifier(code):
    """Return the classifier fields for `code` (button «Підібрати з класифікатора»)."""
    return get(code)
