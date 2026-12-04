# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: save checks — mandatory fields of the header (PRD-093).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Перевірки при записі і проведенні»).
The ownership of the contract, order, unit and variant is checked by PRD-090…092; the totals are
recalculated in `validate` (PRD-091/092). An empty draft without rows is saved.
"""

import frappe
from frappe import _

from beeone_app.sales.doctype.service_act.service_act_registry import save_check

REQUIRED = (
    ("organization", "Організація"),
    ("counterparty", "Контрагент"),
    ("contract", "Договір"),
    ("department", "Підрозділ"),
    ("currency", "Валюта документа"),
    ("business_line", "Напрям діяльності"),
)


@save_check
def check_required_fields(doc):
    """The first empty field is reported."""
    for fieldname, label in REQUIRED:
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
