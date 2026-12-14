# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Податки» режиму ФОП: тонка обгортка над beeone_app.tax_reporting.fop_receipt."""

import frappe

from beeone_app.company import fop_mode
from beeone_app.tax_reporting import cabinet_balance, fop_receipt

SETTING = "Reporting Setting"
LOCKED = "Доступно в ФОП Преміум"


def cabinet_state(organization) -> dict:
    """The block «Стан у кабінеті ДПС»: the stored snapshot against the register, no HTTP."""
    state = {"as_of": None, "rows": [], "error": "", "locked": False, "key_missing": False, "at": None}
    if not fop_mode.fop_premium():
        return {**state, "locked": True}
    setting = frappe.db.get_value(
        SETTING, {"organization": organization, "disabled": 0, "provider": "dstu_server"},
        ["cabinet_balance", "cabinet_balance_at", "cabinet_balance_error"], as_dict=True)
    if not setting:
        return {**state, "key_missing": True}
    state.update(at=setting.cabinet_balance_at, error=setting.cabinet_balance_error or "")
    if setting.cabinet_balance:
        state["rows"] = cabinet_balance.reconcile(organization)
        state["as_of"] = frappe.parse_json(setting.cabinet_balance).get("as_of")
    return state


@frappe.whitelist()
def get_taxes(organization=None, year=None, on=None) -> dict:
    data = fop_receipt.taxes(organization, year, on)
    data["cabinet"] = cabinet_state(data["organization"])
    return data


@frappe.whitelist()
def get_receipt(charge_kind, tax_period, organization=None) -> dict:
    return fop_receipt.receipt(organization, charge_kind, tax_period)


@frappe.whitelist()
def save_requisites(charge_kind, iban=None, recipient=None, recipient_code=None, organization=None) -> dict:
    return fop_receipt.save_requisites(organization, charge_kind, iban, recipient, recipient_code)


@frappe.whitelist()
def mark_paid(charge_kind, tax_period, organization=None) -> dict:
    return fop_receipt.mark_paid(organization, charge_kind, tax_period)
