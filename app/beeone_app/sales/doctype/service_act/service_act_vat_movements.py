# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: movements of the register «ПДВ: перша подія» (PRD-096).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Рухи по регістрах › ПДВ і бухгалтерський облік») and
docs/пдв/регістр-перша-подія.md. A receipt «issued» is written per VAT rate (rows with the same rate are collapsed)
when VAT accounting is on, the organization is a VAT payer on the date of the document, the act is taxable, the VAT
of the row is not zero and the buyer has a tax number. The part covered by the advances of the contract is not written
(А1/А5, beeone_app/vat/first_event_cover.py). The tax liability and the accounting entries are
not written here. Cancelling and editing a posted document are done by the platform from the lists returned here.
"""

from decimal import Decimal

import frappe

from beeone_app.company.policy import is_vat_payer
from beeone_app.company.settings import is_enabled
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import movements
from beeone_app.sales.doctype.service_act.service_act_sales_movements import (
    DOCTYPE,
    _money,
    accounting_factor,
    service_rows,
)

FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [FIRST_EVENT]
EVENT_KIND = "service_document"  # the enum value of «Оформлення документа про послуги» (docs/пдв/перерахування.md)


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _written(doc) -> bool:
    if not is_enabled("use_vat_accounting") or doc.get("vat_taxation") != "taxable":
        return False
    if not is_vat_payer(doc.get("organization"), doc.get("posting_date")):
        return False
    return bool(frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"))


@movements(FIRST_EVENT)
def first_event_movements(doc):
    if not _written(doc):
        return []
    factor = accounting_factor(doc)
    per_rate: dict = {}
    for row in service_rows(doc):
        vat = pricing._dec(row.get("vat_amount"))
        if vat == 0:
            continue
        entry = per_rate.setdefault(row.get("vat_rate"), [Decimal(0), Decimal(0)])
        entry[0] += pricing._dec(row.get("total")) - vat
        entry[1] += vat
    from beeone_app.sales.doctype.service_act.service_act_settlements_movements import settlement_movements
    from beeone_app.vat.first_event_cover import first_event_rows

    per_rate = {rate: (base * factor, vat * factor) for rate, (base, vat) in per_rate.items()}
    total = sum((base + vat for base, vat in per_rate.values()), Decimal(0))
    return first_event_rows(doc, DOCTYPE, EVENT_KIND, per_rate, total, settlement_movements(doc))
