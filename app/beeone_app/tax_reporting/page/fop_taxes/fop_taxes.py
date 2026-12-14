# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Податки» режиму ФОП: тонка обгортка над beeone_app.tax_reporting.fop_receipt."""

import frappe

from beeone_app.tax_reporting import fop_receipt


@frappe.whitelist()
def get_taxes(organization=None, year=None, on=None) -> dict:
    return fop_receipt.taxes(organization, year, on)


@frappe.whitelist()
def get_receipt(charge_kind, tax_period, organization=None) -> dict:
    return fop_receipt.receipt(organization, charge_kind, tax_period)


@frappe.whitelist()
def save_requisites(charge_kind, iban=None, recipient=None, recipient_code=None, organization=None) -> dict:
    return fop_receipt.save_requisites(organization, charge_kind, iban, recipient, recipient_code)


@frappe.whitelist()
def mark_paid(charge_kind, tax_period, organization=None) -> dict:
    return fop_receipt.mark_paid(organization, charge_kind, tax_period)
