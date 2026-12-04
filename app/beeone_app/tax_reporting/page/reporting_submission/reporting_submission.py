# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from beeone_app.tax_reporting import submission

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер"}

# Structure of docs/звітність/подання-звітності.md.
SIGNATURE_PROVIDER = "iit_eusign"
SOURCE_KINDS = ["Звіти", "Податкові накладні", "Розрахунки коригування", "Усе"]
DEFAULT_SOURCE_KIND = "Усе"
STATE_FILTER = ["До підписання", "Підписано", "Надіслано", "Прийнято", "Відхилено", "Застарілий"]
DEFAULT_STATE_FILTER = ["До підписання", "Підписано", "Надіслано", "Відхилено"]
UNSELECTABLE_STATES = ["Застарілий", "Прийнято"]

# Parameters of the page in the order of the docs.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "reqd": 1},
    {"fieldname": "source_kind", "label": "Вид документів", "reqd": 1},
    {"fieldname": "date_from", "label": "Період з"},
    {"fieldname": "date_to", "label": "Період по"},
    {"fieldname": "state_filter", "label": "Стан для відбору"},
]

# Columns of the table "Документи до подання" in the order of the docs.
DOCUMENT_COLUMNS = [
    {"fieldname": "selected", "label": "Вибрати", "reqd": 1},
    {"fieldname": "document", "label": "Документ", "reqd": 1, "read_only": 1},
    {"fieldname": "kind", "label": "Вид", "reqd": 1, "read_only": 1},
    {"fieldname": "recipient", "label": "Орган подання", "read_only": 1},
    {"fieldname": "period_label", "label": "Період / дата", "reqd": 1, "read_only": 1},
    {"fieldname": "state", "label": "Стан", "reqd": 1, "read_only": 1},
    {"fieldname": "deadline", "label": "Граничний строк", "read_only": 1},
    {"fieldname": "file_name", "label": "Файл", "read_only": 1},
    {"fieldname": "dps_reg_number", "label": "Номер ДПС", "read_only": 1},
    {"fieldname": "message", "label": "Повідомлення", "read_only": 1},
]

# Commands of the page; the sign-and-send pair runs A3 + A4 in a row.
COMMANDS = [
    {"command": "sign_and_send", "label": "Підписати і надіслати", "role": "Бухгалтер"},
    {"command": "refresh_receipts", "label": "Оновити квитанції", "role": "Бухгалтер"},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "signature_provider": SIGNATURE_PROVIDER,
        "source_kinds": list(SOURCE_KINDS),
        "default_source_kind": DEFAULT_SOURCE_KIND,
        "state_filter": list(STATE_FILTER),
        "default_state_filter": list(DEFAULT_STATE_FILTER),
        "unselectable_states": list(UNSELECTABLE_STATES),
        "parameters": [dict(p) for p in PARAMETERS],
        "document_columns": [dict(c) for c in DOCUMENT_COLUMNS],
        "recipients": [submission.RECIPIENT_DPS, submission.RECIPIENT_STAT],
        "commands": [dict(c) for c in COMMANDS],
    }


@frappe.whitelist()
def get_recipient(report_kind: str) -> str:
    """Addressee of a report kind for the queue and the journal rows: «ДПС» or «Держстат»."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return submission.recipient_of(report_kind)
