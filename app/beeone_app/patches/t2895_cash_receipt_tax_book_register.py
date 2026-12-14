# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (T-2895): the Cash Receipt writes the «Книга обліку доходів і витрат» like the Bank Receipt.

Declares the register «Tax Book Entry» among the registers of the Cash Receipt (Document Movements). The registers declared
by other parts stay; a repeated run changes nothing. Receipts posted before the patch are not rewritten here.
"""

import frappe


def execute():
    if not frappe.db.exists("DocType", "Cash Receipt"):
        return
    from beeone_app.money.doctype.cash_receipt.cash_receipt import ensure_movement_registers

    ensure_movement_registers()
