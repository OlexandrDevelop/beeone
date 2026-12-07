# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Document numbers by docs/компанія/нумерація.md.

The platform stem puts the four-digit year of `Yearly` before the counter and compares the
platform spelling of the reset period; BeeOne stores `never`/`yearly`/`monthly` and puts the
two-digit year (`YY`) or year and month (`YYMM`) into the number, so that the globally unique
`name` does not repeat after a reset: `ТД-26-00000125`.
"""

import frappe
from frappe.beeone import numbering as platform_numbering
from frappe.utils import cint, getdate

DEFAULT_DIGITS = 8
DEFAULT_RESET = "yearly"
DEFAULT_SEPARATOR = "-"


def period_part(reset: str, date=None) -> str:
    if reset == "yearly":
        return getdate(date).strftime("%y")
    if reset == "monthly":
        return getdate(date).strftime("%y%m")
    return ""


NUMBER_LENGTH = 11  # як у 1С: «БМ000000294»
MIN_DIGITS = 3


def _date(doc, setting=None):
    field = (setting.date_field if setting and setting.date_field else None) or (
        "posting_date" if doc.meta.has_field("posting_date") else None)
    return getdate(doc.get(field) if field and doc.get(field) else None)


def number_prefix(doc, setting=None) -> str:
    """Префікс бази (`number_prefix`) + префікс правила, а без правила — префікс організації документа (T-2739)."""
    from beeone_app.company.settings import get_setting

    base = (get_setting("number_prefix") or "").strip()
    if setting is not None and setting.prefix is not None:
        own = setting.prefix or ""
    else:
        org = doc.get("organization") if doc.meta.has_field("organization") else None
        own = (frappe.db.get_value("Organization", org, "document_prefix") if org else None) or ""
    return base + own.strip()


def number_exists(doctype, number, day, exclude=None) -> bool:
    """Номер уже є у виду документа за рік дати (1С: унікальність у межах року)."""
    date_field = "posting_date" if frappe.get_meta(doctype).has_field("posting_date") else "creation"
    first, last = f"{day.year}-01-01", f"{day.year}-12-31 23:59:59"
    filters = {"number": number, date_field: ["between", [first, last]]}
    if exclude:
        filters["name"] = ["!=", exclude]
    return bool(frappe.db.exists(doctype, filters))


def next_number(doc) -> str:
    """Наступний номер документа: префікс + лічильник (вид, префікс, рік) з нулями до 11 символів; зайнятий у цьому
    році номер (внесений вручну) пропускається."""
    setting = platform_numbering.get_setting_for(doc)
    day = _date(doc, setting)
    prefix = number_prefix(doc, setting)
    if setting is not None:
        # правило з роздільником і символами області: «РМШ-БО-00000001» (рік у номер не входить — він унікальний у році)
        separator = setting.separator if setting.separator is not None else DEFAULT_SEPARATOR
        scope = (setting.scope or "")[: cint(setting.scope_chars)]
        prefix = separator.join(p for p in (prefix, scope) if p)
        if prefix and separator:
            prefix += separator
    reset = ((setting.reset if setting else None) or DEFAULT_RESET).lower()
    digits = cint(setting.digits) if setting and cint(setting.digits) else max(NUMBER_LENGTH - len(prefix), MIN_DIGITS)
    period = {"yearly": day.strftime("%Y"), "monthly": day.strftime("%Y%m")}.get(reset, "")
    key = f"NUM:{doc.doctype}:{prefix}:{period}"
    for _attempt in range(1000):
        number = platform_numbering.next_name(prefix, digits, separator="", key=key, ref_doctype=doc.doctype)
        if not number_exists(doc.doctype, number, day):
            return number
    frappe.throw(f"Не вдалося підібрати вільний номер для «{doc.doctype}»")


def name_for(doc, default_prefix: str = "") -> str:
    """Номер (`number`) нового документа, якщо його ще немає, і технічний ідентифікатор: номер + «-» + рік
    (як у документів з 1С: `УО000000004-26`). `default_prefix` (скорочення виду) у номер не входить — як у 1С."""
    if not doc.get("number"):
        doc.number = next_number(doc)
    name = f"{doc.number}-{_date(doc).strftime('%y')}"
    if frappe.db.exists(doc.doctype, name):
        i = 2
        while frappe.db.exists(doc.doctype, f"{name}-{i}"):
            i += 1
        name = f"{name}-{i}"
    return name


def check_number(doc, method=None):
    """Запис документа з номером: номер унікальний у межах виду й року (крім документів, що пише обмін з 1С —
    у 1С різні види документів нумеруються окремо). Порожній номер документа, що вже має ідентифікатор, — ідентифікатор
    без року (так записано до T-2739)."""
    if not doc.meta.has_field("number") or doc.meta.autoname != "numbering":
        return
    if not doc.get("number") and doc.name and not str(doc.name).startswith("new-"):
        doc.number = number_from_name(doc.name)
    if not doc.get("number") or frappe.flags.get("in_migration_utp") or frappe.flags.in_import:
        return
    if not doc.is_new():
        before = doc.get_doc_before_save()
        if before is not None and before.get("number") == doc.number and \
                getdate(before.get("posting_date") or before.creation).year == _date(doc).year:
            return
    if number_exists(doc.doctype, doc.number, _date(doc), exclude=None if doc.is_new() else doc.name):
        frappe.throw(f"Документ з номером {doc.number} за {_date(doc).year} рік уже є")


def number_from_name(name: str) -> str:
    """Номер з ідентифікатора: без року й службового суфікса («УО000000004-26-2» → «УО000000004»)."""
    import re

    if re.match(r"^[^\d\-]+-\d{2,4}-\d+$", name or ""):
        return name  # власний номер BeeOne до T-2739 («НЗ-26-00000001»)
    m = re.match(r"^(.*?)-\d{2}(?:-\d+)?$", name or "")
    return m.group(1) if m and m.group(1) else name
