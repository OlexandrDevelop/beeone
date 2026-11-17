"""Factories for assets test data."""

import frappe

from hivefirm.tests.factories import make_tag


def make_fixed_asset(**values):
    """Create a Fixed Asset element (no organization: the owner comes from the register «Майно»)."""
    doc_values = {
        "doctype": "Fixed Asset",
        "title": f"Актив {make_tag(8)}",
        "is_group": 0,
        "asset_group": "machinery",
        "depreciation_method": "straight_line",
        "useful_life_months": 60,
    }
    doc_values.update(values)
    return frappe.get_doc(doc_values).insert()


def make_asset_balance_entry(**values):
    """Post one row into the «Asset Balance» register by a new registrar and return the registrar.

    Missing `organization` and `asset` get new documents; `department` and `responsible` stay empty unless given.
    `cost` defaults to 1000, `depreciation` to 0, `qty` to 1. `movement` is 'receipt' (default) or 'expense'
    (the resources are stored with a minus sign); `date` sets the posting date.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate, now_datetime

    from hivefirm.tests.factories.company import make_organization
    from hivefirm.tests.factories.inventory import put_record

    row = dict(values)
    movement = row.pop("movement", "receipt")
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    if not row.get("asset"):
        row["asset"] = make_fixed_asset().name
    row.setdefault("cost", 1000)
    row.setdefault("depreciation", 0)
    row.setdefault("qty", 1)
    moment = None
    if when:
        day = getdate(when)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Asset Balance", movement, moment=moment, **row)
