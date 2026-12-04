# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency: server checks on save (KOM-032, KOM-033, KOM-034).

Source: docs/компанія/валюти.md (Позначка на видалення, Код, Цифровий код, Найменування; Спосіб встановлення курсу,
Основна валюта, Націнка, Кількість знаків, Форми слів для суми прописом › Перевірки при записі).
"""

import re

import frappe
from frappe import _

from beeone_app.company.doctype.currency.usage import is_used, usage

ACCOUNTING_CODE = "UAH"
CODE_RE = re.compile(r"^[A-Z]{3}$")
NUMERIC_RE = re.compile(r"^[0-9]{3}$")
MARKUP_MIN = -100
MARKUP_MAX = 1000
WORDS_ADMIN_ROLE = "Адміністратор"
WORDS_FIELDS = (
    ("words_main_forms", "Сума прописом: цілі, форми (1 / 2–4 / 5+)"),
    ("words_main_gender", "Сума прописом: рід цілих"),
    ("words_fraction_forms", "Сума прописом: дробова частина, форми"),
    ("words_fraction_gender", "Сума прописом: рід дробової частини"),
)


def _text(value):
    return (value or "").strip() if isinstance(value, str) else (value or "")


def _check_required(doc):
    for fieldname, label in (
        ("currency_name", "Код"),
        ("numeric_code", "Цифровий код"),
        ("title", "Найменування"),
    ):
        if not _text(doc.get(fieldname)):
            frappe.throw(_("Не заповнено поле „{0}“").format(label))


def _check_format(doc):
    if not CODE_RE.match(doc.currency_name):
        frappe.throw(_("Код валюти має складатися з 3 латинських літер"))
    if not NUMERIC_RE.match(doc.numeric_code):
        frappe.throw(_("Цифровий код має складатися з 3 цифр"))


def _others(doc, fieldname, value):
    filters = {fieldname: value}
    if doc.name and not doc.is_new():
        filters["name"] = ["!=", doc.name]
    return frappe.get_all("Currency", filters=filters, fields=["name", "title"], limit=1)


def _check_unique(doc):
    if _others(doc, "currency_name", doc.currency_name):
        frappe.throw(_("Валюта з кодом „{0}“ уже існує").format(doc.currency_name))
    owner = _others(doc, "numeric_code", doc.numeric_code)
    if owner:
        frappe.throw(
            _("Цифровий код „{0}“ уже використовується валютою „{1}“").format(
                doc.numeric_code, owner[0].title
            )
        )
    if _others(doc, "title", doc.title):
        frappe.throw(_("Валюта „{0}“ уже існує").format(doc.title))


def _check_immutable(doc):
    if doc.is_new():
        return
    before = frappe.db.get_value(
        "Currency", doc.name, ["currency_name", "numeric_code"], as_dict=True
    )
    if not before:
        return
    # filling an empty value is allowed; only replacing a non-empty one is a change
    code_changed = bool(_text(before.currency_name)) and before.currency_name != doc.currency_name
    numeric_changed = bool(_text(before.numeric_code)) and before.numeric_code != doc.numeric_code
    if not (code_changed or numeric_changed):
        return
    if doc.name == ACCOUNTING_CODE or before.currency_name == ACCOUNTING_CODE:
        frappe.throw(_("Валюту обліку змінювати не можна"))
    if is_used(doc.name):
        frappe.throw(_("Код валюти не можна змінити: валюту використано"))


def _check_rate_method(doc):
    is_accounting = doc.name == ACCOUNTING_CODE or doc.currency_name == ACCOUNTING_CODE
    method = _text(doc.get("rate_method"))
    if is_accounting:
        # UAH keeps "manual" as a service value; it is not used in calculations
        if method not in ("", "manual"):
            frappe.throw(_("Валюту обліку змінювати не можна"))
        doc.rate_method = "manual"
        return
    if not method:
        frappe.throw(_("Не заповнено поле „{0}“").format("Спосіб встановлення курсу"))


def _check_base_currency(doc):
    base = _text(doc.get("rate_base_currency"))
    if doc.get("rate_method") != "calculated":
        doc.rate_base_currency = None
        return
    if not base:
        frappe.throw(_("Не заповнено поле „{0}“").format("Основна валюта для розрахунку курсу"))
    if base == doc.name or base == doc.currency_name:
        frappe.throw(_("Основною валютою не може бути сама валюта"))
    if base == ACCOUNTING_CODE:
        frappe.throw(_("Основною валютою не може бути гривня"))
    values = frappe.db.get_value("Currency", base, ["rate_method", "deletion_mark"], as_dict=True)
    if not values:
        return
    if values.rate_method == "calculated":
        frappe.throw(_("Основна валюта не може розраховуватися від іншої валюти"))
    if values.deletion_mark:
        frappe.throw(_("Основна валюта позначена на видалення"))


def _check_markup(doc):
    markup = doc.get("rate_markup")
    if markup in (None, ""):
        doc.rate_markup = 0
        return
    if markup <= MARKUP_MIN:
        frappe.throw(_("Націнка має бути більшою за -100 %"))
    if markup > MARKUP_MAX:
        frappe.throw(_("Націнка не може перевищувати 1000 %"))


def _check_fraction_digits(doc):
    digits = doc.get("fraction_digits")
    if digits in (None, ""):
        frappe.throw(_("Не заповнено поле „{0}“").format("Кількість знаків дробової частини"))
    if doc.name == ACCOUNTING_CODE or doc.currency_name == ACCOUNTING_CODE:
        if digits != 2:
            frappe.throw(_("Валюту обліку змінювати не можна"))
        return
    if not 0 <= digits <= 4:
        frappe.throw(_("Кількість знаків дробової частини має бути від 0 до 4"))


def _normalize_forms(value):
    """Three non-empty comma-separated forms joined as "a, b, c", or None."""
    parts = [p.strip() for p in (value or "").split(",")]
    if len(parts) != 3 or not all(parts):
        return None
    return ", ".join(parts)


def _same(value):
    return _normalize_forms(value) or (value or "")


def _check_words(doc):
    for fieldname, label in WORDS_FIELDS:
        if not _text(doc.get(fieldname)):
            frappe.throw(_("Не заповнено поле „{0}“").format(label))
    for fieldname in ("words_main_forms", "words_fraction_forms"):
        forms = _normalize_forms(doc.get(fieldname))
        if not forms:
            frappe.throw(_("Вкажіть три форми слова через кому (1; 2–4; 5 і більше)"))
        doc.set(fieldname, forms)
    if doc.is_new():
        return
    before = frappe.db.get_value("Currency", doc.name, [f for f, _l in WORDS_FIELDS], as_dict=True)
    if not before:
        return
    changed = any(_same(before.get(f)) != _same(doc.get(f)) for f, _l in WORDS_FIELDS)
    if changed and frappe.session.user != "Administrator" and WORDS_ADMIN_ROLE not in frappe.get_roles():
        frappe.throw(_("Недостатньо прав для зміни форм прописом"), frappe.PermissionError)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency") or ACCOUNTING_CODE


def _check_deletion_mark(doc):
    new = 1 if doc.get("deletion_mark") else 0
    old = 0
    if not doc.is_new():
        old = frappe.db.get_value("Currency", doc.name, "deletion_mark") or 0
    if new == old:
        return
    if frappe.session.user != "Administrator" and WORDS_ADMIN_ROLE not in frappe.get_roles():
        frappe.throw(_("Недостатньо прав для позначки на видалення"), frappe.PermissionError)
    if not new:
        return
    if doc.name in (ACCOUNTING_CODE, _accounting_currency()) or doc.currency_name == ACCOUNTING_CODE:
        frappe.throw(_("Валюту обліку позначити на видалення не можна"))
    used = usage(doc.name)
    if used:
        listing = ", ".join(f"{label} ({count})" for label, count in used)
        frappe.throw(_("Валюту „{0}“ використано: {1}").format(doc.currency_name, listing))


def on_trash(doc, method=None):
    """Deleting the accounting currency or a currency that is referred to is forbidden."""
    if doc.name in (ACCOUNTING_CODE, _accounting_currency()):
        frappe.throw(_("Валюту обліку змінювати не можна"))
    if is_used(doc.name):
        frappe.throw(_("Валюту „{0}“ не можна видалити: на неї є посилання").format(doc.currency_name))


def validate(doc, method=None):
    """Order: required, format, uniqueness, immutability, rate method, base currency,
    markup, fraction digits, words forms, deletion mark."""
    doc.currency_name = _text(doc.currency_name)
    doc.numeric_code = _text(doc.numeric_code)
    doc.title = _text(doc.title)
    _check_required(doc)
    _check_format(doc)
    _check_unique(doc)
    _check_immutable(doc)
    _check_rate_method(doc)
    _check_base_currency(doc)
    _check_markup(doc)
    _check_fraction_digits(doc)
    _check_words(doc)
    _check_deletion_mark(doc)
