# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: the registers the document writes (Document Movements).

Source of truth: docs/продажі/замовлення-покупця.md («Рухи по регістрах»): «Замовлення покупців» and «Запаси»
(PRD-031), «Платіжний календар» and «Завантаження ресурсів» (PRD-032). Called from beeone_app/core/registration.py
and from the after-migrate hook; the registers must exist.
"""

import frappe

DOCTYPE = "Customer Order"
MOVEMENT_REGISTERS = ["Customer Orders Register", "Stock", "Payment Calendar", "Resource Load Register"]


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)
