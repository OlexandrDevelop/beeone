# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Підключити банк» режиму ФОП: тонка обгортка над beeone_app.money.fop_bank."""

import frappe

from beeone_app.money import fop_bank


@frappe.whitelist()
def get_layout() -> dict:
    fop_bank.check_access()
    return {"banks": fop_bank.BANKS, "file_page": fop_bank.FILE_PAGE}


@frappe.whitelist()
def choose_bank(bank=None) -> dict:
    fop_bank.check_access()
    return fop_bank.choose_bank(bank)


@frappe.whitelist()
def connect(bank=None, token=None, organization=None, iban=None, client_id=None) -> dict:
    return fop_bank.connect(bank, token, organization=organization, iban=iban, client_id=client_id)
