# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers for the Individual catalog (ZAR-003).

Source of truth: docs/зарплата/фізичні-особи.md, «Поведінка полів › Шапка».
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy
from beeone_app.payroll.doctype.individual.individual import (
    compose_full_name,
    default_document_kind,
    tax_id_birth_date_and_gender,
)
from beeone_app.payroll.formdoc import set_value

MALE_ENDINGS = ("ович", "евич", "йович")
FEMALE_ENDINGS = ("івна", "ївна")


def _compose(doc):
    doc.full_name = compose_full_name(doc.get("last_name"), doc.get("first_name"), doc.get("middle_name"))


@on_change("Individual", "last_name")
def on_change_last_name(doc, row=None):
    _compose(doc)


@on_change("Individual", "first_name")
def on_change_first_name(doc, row=None):
    _compose(doc)


@on_change("Individual", "middle_name")
def on_change_middle_name(doc, row=None):
    _compose(doc)
    if (doc.get("gender") or "").strip():
        return
    middle = (doc.get("middle_name") or "").strip().lower()
    if middle.endswith(MALE_ENDINGS):
        doc.gender = "male"
    elif middle.endswith(FEMALE_ENDINGS):
        doc.gender = "female"


@on_change("Individual", "tax_id")
def on_change_tax_id(doc, row=None):
    born, gender = tax_id_birth_date_and_gender(doc.get("tax_id"))
    if born and not doc.get("birth_date"):
        doc.birth_date = born
    if gender and not (doc.get("gender") or "").strip():
        doc.gender = gender


@on_change("Individual", "tax_id_refusal")
def on_change_tax_id_refusal(doc, row=None):
    if doc.get("tax_id_refusal"):
        doc.tax_id = None


@on_change("Individual", "documents.kind")
def on_change_document_kind(doc, row=None):
    # A changed kind drops the series; only a passport book has one.
    if row is not None:
        row.series = None


@on_change("Individual", "documents")
def on_change_documents(doc, row=None):
    for index, item in enumerate(doc.get("documents") or [], start=1):
        item.idx = index
        if not item.get("kind"):
            item.kind = default_document_kind(index)


@choice("Individual", "counterparty", message="Контрагент „{значення}“ не є фізичною особою")
def counterparty_choice(doc, row=None):
    taken = frappe.get_all(
        "Individual",
        filters={"counterparty": ("is", "set"), "name": ("!=", doc.get("name") or "")},
        pluck="counterparty",
    )
    filters = {"counterparty_kind": "individual", "deletion_mark": 0}
    if taken:
        filters["name"] = ("not in", taken)
    return filters


@on_copy("Individual")
def on_copy_individual(doc, source):
    for field in ("last_name", "first_name", "middle_name", "full_name", "birth_date"):
        set_value(doc, field, None)
