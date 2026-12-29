"""Dossier section «Загальні відомості» (KNT-056): «indicator — value» pairs, no totals, ignores `contract`."""

import frappe

from beeone_app.counterparties import dossier, enums
from beeone_app.counterparties.dossier_sections._common import column, title

SECTION_ID = "general"

FLAGS = (("is_customer", "Покупець"), ("is_supplier", "Постачальник"), ("is_other_party", "Інша сторона"))


def _join(*parts, sep=", "):
    return sep.join(str(part) for part in parts if part)


def _main_person(counterparty):
    person = frappe.db.get_value(
        "Contact Person",
        {"counterparty": counterparty, "is_main": 1, "deletion_mark": 0},
        ["contact_name", "main_phone"],
        as_dict=True,
    )
    return _join(person.contact_name, person.main_phone) if person else ""


def _pairs(counterparty):
    doc = frappe.db.get_value("Counterparty", counterparty, "*", as_dict=True)
    if not doc:
        return []
    flags = _join(*(label for field, label in FLAGS if doc.get(field)))
    return [
        ("g_name", "Найменування, повне найменування, код", _join(doc.counterparty_name, doc.full_name, doc.code), "Data"),
        (
            "g_codes",
            "Вид, ЄДРПОУ/РНОКПП, ІПН",
            _join(
                enums.label("counterparty_kind", doc.counterparty_kind) if doc.counterparty_kind else "",
                doc.edrpou,
                doc.itn,
            ),
            "Data",
        ),
        ("g_flags", "Ознаки", flags, "Data"),
        (
            "g_groups",
            "Група контрагентів, група доступу",
            _join(title("Counterparty", doc.parent_counterparty), title("Counterparty Access Group", doc.access_group)),
            "Data",
        ),
        (
            "g_owner",
            "Відповідальний, джерело залучення",
            _join(title("Employee", doc.responsible), title("Lead Source", doc.lead_source)),
            "Data",
        ),
        ("g_main_contract", "Основний договір", doc.main_contract or "", "Link"),
        (
            "g_contacts",
            "Юридична адреса, телефон, e-mail",
            _join(doc.legal_address, doc.main_phone, doc.main_email),
            "Data",
        ),
        ("g_main_person", "Основна контактна особа", _main_person(counterparty), "Data"),
    ]


def build(filters):
    rows = [
        {"indicator": key, "label": label, "value": value, "fieldtype": fieldtype}
        for key, label, value, fieldtype in _pairs(filters.get("counterparty"))
    ]
    for row in rows:
        if row["indicator"] == "g_main_contract" and row["value"]:
            row["value_title"] = frappe.db.get_value("Counterparty Contract", row["value"], "contract_name") or row["value"]
    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [column("label", "Показник"), column("value", "Значення")],
        "rows": rows,
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
