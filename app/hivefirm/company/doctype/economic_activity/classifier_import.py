# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Economic Activity (КВЕД): loading of the ДК 009:2010 classifier from a file (KOM-044).

Source of truth: docs/компанія/квед.md, "Призначення", "Діючий" and "Права".
The file columns are mapped by data/kved_mapping.json; the tree is built from the codes.
"""

import csv
import io
import json
import re
from pathlib import Path

import frappe
from frappe.utils import now_datetime

from hivefirm.company.doctype.economic_activity.economic_activity import rebuild_kved_tree

DOCTYPE = "Economic Activity"
MAPPING_FILE = Path(__file__).resolve().parents[2] / "data" / "kved_mapping.json"
NOT_PERMITTED = "Недостатньо прав для завантаження класифікатора"

SECTION = re.compile(r"^[A-U]$")
DIVISION = re.compile(r"^\d{2}$")
GROUP = re.compile(r"^\d{2}\.\d$")
CLASS = re.compile(r"^\d{2}\.\d{2}$")

# section letter -> (first division, last division)
SECTION_RANGES = {
    "A": (1, 3), "B": (5, 9), "C": (10, 33), "D": (35, 35), "E": (36, 39),
    "F": (41, 43), "G": (45, 47), "H": (49, 53), "I": (55, 56), "J": (58, 63),
    "K": (64, 66), "L": (68, 68), "M": (69, 75), "N": (77, 82), "O": (84, 84),
    "P": (85, 85), "Q": (86, 88), "R": (90, 93), "S": (94, 96), "T": (97, 98),
    "U": (99, 99),
}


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
    """Rows of the file as lists of dicts keyed by the file headers."""
    if fmt == "csv":
        text = _decode(content)
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return list(csv.DictReader(io.StringIO(text), dialect=dialect))
    if fmt == "json":
        data = json.loads(_decode(content))
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            frappe.throw("Файл порожній або пошкоджений")
        return data
    if fmt == "xlsx":
        from openpyxl import load_workbook

        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, None)
        if not headers:
            frappe.throw("Файл порожній або пошкоджений")
        headers = ["" if header is None else str(header) for header in headers]
        return [dict(zip(headers, row)) for row in rows if any(cell is not None for cell in row)]
    frappe.throw(f"Непідтримуваний формат файлу: {fmt}")


def _column(row, aliases):
    wanted = {alias.strip().lower() for alias in aliases}
    for key, value in row.items():
        if key is not None and str(key).strip().lower() in wanted:
            return value
    return None


def parse(content: bytes, fmt: str, mapping=None) -> list[dict]:
    """Rows of the classifier file as dicts(code, title); columns are taken from the mapping."""
    mapping = mapping or load_mapping()
    result = []
    for row in _raw_rows(content, fmt):
        code = _column(row, mapping["code"])
        title = _column(row, mapping["title"])
        result.append({
            "code": "" if code is None else str(code).strip(),
            "title": "" if title is None else str(title).strip(),
        })
    return result


def level(code):
    """0 section, 1 division, 2 group NN.N, 3 class NN.NN; None for a wrong code."""
    for index, pattern in enumerate((SECTION, DIVISION, GROUP, CLASS)):
        if pattern.match(code):
            return index
    return None


def section_of(division):
    number = int(division)
    for letter, (first, last) in SECTION_RANGES.items():
        if first <= number <= last:
            return letter
    return None


def parent_code(code):
    lvl = level(code)
    if lvl == 3:
        return code[:4]
    if lvl == 2:
        return code[:2]
    if lvl == 1:
        return section_of(code)
    return None


def _normalize(code):
    return code.strip().upper() if SECTION.match(code.strip().upper()) else code.strip()


def apply(rows, replace_edition=True):
    """Builds/updates the tree from the rows in one transaction.

    Returns dict(created, updated, deactivated, skipped, log); log is the protocol of
    skipped rows and of the groups created for classes without a group in the file.
    """
    replace_edition = bool(int(replace_edition))
    savepoint = "kved_classifier_import"
    frappe.db.savepoint(savepoint)
    try:
        result = _apply(rows, replace_edition)
        _write_journal(result)
    except Exception:
        frappe.db.rollback(save_point=savepoint)
        raise
    return result


def _apply(rows, replace_edition):
    log = []
    titles = {}
    for number, row in enumerate(rows, start=1):
        code = _normalize(str(row.get("code") or ""))
        title = str(row.get("title") or "").strip()
        if level(code) is None:
            log.append(f"Рядок {number}: код „{code}“ пропущено — неправильний формат коду КВЕД")
        elif level(code) == 1 and section_of(code) is None:
            log.append(f"Рядок {number}: код „{code}“ пропущено — розділ не належить жодній секції")
        elif not title:
            log.append(f"Рядок {number}: код „{code}“ пропущено — не заповнено найменування")
        elif code in titles:
            log.append(f"Рядок {number}: код „{code}“ пропущено — повторюється у файлі")
        else:
            titles[code] = title[:500]
    skipped = len(log)

    # a missing group gets an empty one (title = code) so that the tree stays whole
    explicit = set(titles)
    for code in sorted(explicit, key=lambda value: (level(value), value)):
        ancestor = parent_code(code)
        while ancestor and ancestor not in titles:
            titles[ancestor] = ancestor
            log.append(f"Попередження: у файлі немає групи „{ancestor}“ — створено порожню групу")
            ancestor = parent_code(ancestor)

    created = updated = deactivated = 0
    for code in sorted(titles, key=lambda value: (level(value), value)):
        title = titles[code]
        current = frappe.db.get_value(
            DOCTYPE, code, ["title", "is_active"], as_dict=True
        )
        if not current:
            frappe.get_doc({
                "doctype": DOCTYPE,
                "name": code,
                "code": code,
                "title": title,
                "is_group": 1 if level(code) < 3 else 0,
                "parent_kved": parent_code(code),
                "is_active": 1,
            }).db_insert()
            created += 1
            continue
        values = {}
        if code in explicit and current.title != title:
            values["title"] = title
        if not current.is_active:
            values["is_active"] = 1
        if values:
            frappe.db.set_value(DOCTYPE, code, values)
            updated += 1

    if replace_edition:
        stale = frappe.get_all(
            DOCTYPE, filters={"is_active": 1, "name": ["not in", list(titles) or [""]]}, pluck="name"
        )
        for name in stale:
            frappe.db.set_value(DOCTYPE, name, "is_active", 0)
        deactivated = len(stale)

    rebuild_kved_tree()
    return {
        "created": created,
        "updated": updated,
        "deactivated": deactivated,
        "skipped": skipped,
        "log": log,
    }


def _write_journal(result):
    frappe.get_doc({
        "doctype": "Activity Log",
        "subject": "Завантаження класифікатора КВЕД ДК 009:2010",
        "content": (
            f"Створено: {result['created']}; оновлено: {result['updated']}; "
            f"деактивовано: {result['deactivated']}; пропущено: {result['skipped']}"
            + ("\n" + "\n".join(result["log"]) if result["log"] else "")
        ),
        "operation": "Processing",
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


@frappe.whitelist()
def import_classifier(file_url, replace_edition=1):
    """Loads the classifier file (csv, json or xlsx) attached as a File; administrators only."""
    _check_permission()
    file_doc = frappe.get_doc("File", {"file_url": file_url})
    fmt = Path(file_doc.file_name or file_url).suffix.lower().lstrip(".")
    content = file_doc.get_content()
    if isinstance(content, str):
        content = content.encode("utf-8")
    rows = parse(content, fmt)
    return apply(rows, replace_edition)
