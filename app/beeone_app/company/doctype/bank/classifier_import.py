# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank: loading of the NBU bank classifier (JSON/CSV) (KOM-040).

Source of truth: docs/компанія/банки.md, "Призначення (наповнення)", "Діючий", "Введено вручну",
"Права". The file columns are mapped by data/bank_classifier_mapping.json; only banks with
is_manual = 0 are created/updated/deactivated, banks entered by hand are never touched.
"""

import csv
import io
import json
import re
import urllib.request
from pathlib import Path

import frappe
from frappe.utils import now_datetime

DOCTYPE = "Bank"
MAPPING_FILE = Path(__file__).resolve().parents[2] / "data" / "bank_classifier_mapping.json"
NBU_URL = "https://bank.gov.ua/NBU_BankInfo/get_data_branch?typ=0&json"
NOT_PERMITTED = "Недостатньо прав для завантаження класифікатора"
FIELDS = ("mfo", "title", "edrpou", "swift", "city", "address", "phone", "active")
UPDATED_FIELDS = ("title", "edrpou", "swift", "city", "address", "phone", "is_active")
MFO_FORMAT = re.compile(r"^\d{6}$")
FETCH_TIMEOUT = 60


def load_mapping():
    with open(MAPPING_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def _decode(content):
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    frappe.throw("Файл порожній або пошкоджений")


def _raw_rows(content, fmt):
    text = _decode(content)
    if fmt == "csv":
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return list(csv.DictReader(io.StringIO(text), dialect=dialect))
    if fmt == "json":
        try:
            data = json.loads(text)
        except ValueError:
            frappe.throw("Файл порожній або пошкоджений")
        if isinstance(data, dict):
            # open data wrappers: {"data": [...]} or similar single-list objects
            lists = [value for value in data.values() if isinstance(value, list)]
            data = lists[0] if len(lists) == 1 else data
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            frappe.throw("Файл порожній або пошкоджений")
        return data
    frappe.throw(f"Непідтримуваний формат файлу: {fmt}")


def _column(row, aliases):
    if isinstance(aliases, str):
        aliases = [aliases]
    wanted = {str(alias).strip().lower() for alias in aliases}
    for key, value in row.items():
        if key is not None and str(key).strip().lower() in wanted:
            return value
    return None


def _text(value):
    return "" if value is None else str(value).strip()


def _status(value, mapping):
    """1/0 by the status text of the row; no status in the file means the bank is active."""
    text = _text(value).lower()
    if not text:
        return 1
    # a mapping given without status lists (columns only) uses the default lists of the data file
    inactive = mapping.get("inactive_values") or load_mapping()["inactive_values"]
    return 0 if text in [str(item).lower() for item in inactive] else 1


def parse(content: bytes, fmt: str, mapping=None) -> list[dict]:
    """Rows of the classifier file as dicts(mfo, title, edrpou, swift, city, address, phone, active)."""
    mapping = mapping or load_mapping()
    columns = mapping.get("columns", mapping)
    result = []
    for raw in _raw_rows(content, fmt):
        row = {name: _text(_column(raw, columns[name])) if name in columns else "" for name in FIELDS if name != "active"}
        row["active"] = _status(_column(raw, columns["active"]) if "active" in columns else None, mapping)
        result.append(row)
    return result


def fetch_nbu(url=None) -> bytes:
    """Downloads the open data file of the NBU; the URL comes from the module constant."""
    request = urllib.request.Request(url or NBU_URL, headers={"User-Agent": "HiveFirm"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:  # noqa: S310
        return response.read()


def apply(rows) -> dict:
    """Creates/updates/deactivates the classifier banks in one transaction.

    Returns dict(created, updated, deactivated, skipped_manual, skipped, log); log is the protocol
    of the skipped rows.
    """
    savepoint = "bank_classifier_import"
    frappe.db.savepoint(savepoint)
    previous = frappe.flags.get("bank_classifier_load")
    frappe.flags.bank_classifier_load = True
    try:
        result = _apply(rows)
        _write_journal(result)
    except Exception:
        frappe.db.rollback(save_point=savepoint)
        raise
    finally:
        frappe.flags.bank_classifier_load = previous
    return result


def _apply(rows):
    log = []
    valid = {}
    for number, row in enumerate(rows, start=1):
        mfo = _text(row.get("mfo"))
        if not mfo:
            log.append(f"Рядок {number}: пропущено — не заповнено МФО")
        elif not MFO_FORMAT.match(mfo):
            log.append(f"Рядок {number}: МФО „{mfo}“ пропущено — МФО має складатися з 6 цифр")
        elif mfo in valid:
            log.append(f"Рядок {number}: МФО „{mfo}“ пропущено — повторюється у файлі")
        elif not _text(row.get("title")):
            log.append(f"Рядок {number}: МФО „{mfo}“ пропущено — не заповнено найменування")
        else:
            valid[mfo] = row
    skipped = len(log)
    if not valid:
        frappe.throw("Файл не містить жодного банку з правильним МФО")

    created = updated = skipped_manual = 0
    for mfo, row in valid.items():
        values = {
            "title": _text(row.get("title"))[:150],
            "edrpou": _text(row.get("edrpou"))[:8],
            "swift": _text(row.get("swift"))[:11],
            "city": _text(row.get("city"))[:100],
            "address": _text(row.get("address")),
            "phone": _text(row.get("phone"))[:50],
            "is_active": 1 if int(row.get("active", 1) or 0) else 0,
        }
        current = frappe.db.get_value(DOCTYPE, mfo, ["is_manual", *UPDATED_FIELDS], as_dict=True)
        if not current:
            frappe.get_doc({"doctype": DOCTYPE, "mfo": mfo, "is_manual": 0, **values}).insert(
                ignore_permissions=True
            )
            created += 1
        elif int(current.is_manual or 0):
            skipped_manual += 1
            log.append(f"МФО „{mfo}“: банк введено вручну — не змінено")
        else:
            changed = {key: value for key, value in values.items() if (current.get(key) or "") != value
                       and not (key == "is_active" and int(current.is_active or 0) == value)}
            if changed:
                frappe.db.set_value(DOCTYPE, mfo, changed)
                updated += 1

    stale = frappe.get_all(
        DOCTYPE,
        filters={"is_manual": 0, "is_active": 1, "name": ["not in", list(valid)]},
        pluck="name",
    )
    for name in stale:
        frappe.db.set_value(DOCTYPE, name, "is_active", 0)

    return {
        "created": created,
        "updated": updated,
        "deactivated": len(stale),
        "skipped_manual": skipped_manual,
        "skipped": skipped,
        "log": log,
    }


def _write_journal(result):
    frappe.get_doc({
        "doctype": "Activity Log",
        "subject": "Завантаження класифікатора банків НБУ",
        "content": (
            f"Створено: {result['created']}; оновлено: {result['updated']}; "
            f"деактивовано: {result['deactivated']}; пропущено введених вручну: {result['skipped_manual']}; "
            f"пропущено рядків: {result['skipped']}"
            + ("\n" + "\n".join(result["log"]) if result["log"] else "")
        ),
        "status": "Success",
        "user": frappe.session.user,
        "reference_doctype": DOCTYPE,
        "communication_date": now_datetime(),
    }).insert(ignore_permissions=True)


def _check_permission():
    if frappe.session.user != "Administrator" and "Адміністратор" not in frappe.get_roles(
        frappe.session.user
    ):
        frappe.throw(NOT_PERMITTED, frappe.PermissionError)


def _format_of(name, content):
    suffix = Path(name or "").suffix.lower().lstrip(".")
    if suffix in ("json", "csv"):
        return suffix
    return "json" if content.lstrip()[:1] in (b"[", b"{", b"\xef") else "csv"


def load(file_url=None) -> dict:
    """Parses the file (or the NBU open data when there is no file) and applies it; no permission check."""
    if file_url:
        file_doc = frappe.get_doc("File", {"file_url": file_url})
        content = file_doc.get_content()
        if isinstance(content, str):
            content = content.encode("utf-8")
        name = file_doc.file_name or file_url
    else:
        content = fetch_nbu(NBU_URL)
        name = ""
    return apply(parse(content, _format_of(name, content), load_mapping()))


@frappe.whitelist()
def update_classifier(file_url=None):
    """«Оновити з класифікатора»: loads the file, or the NBU open data when there is none; administrators only."""
    _check_permission()
    return load(file_url)
