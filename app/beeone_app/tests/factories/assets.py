"""Factories for assets test data."""

import frappe

from beeone_app.tests.factories import make_tag


def make_fixed_asset(**values):
    """Create a Fixed Asset element (no organization: the owner comes from the register «Майно»).

    The accounting of fixed assets is switched on: the catalog is available only with it (MAI-002).
    """
    from beeone_app.tests.factories.company import enable_options

    enable_options("use_fixed_assets")
    doc_values = {
        "doctype": "Fixed Asset",
        "title": f"Актив {make_tag(8)}",
        "is_group": 0,
        "asset_group": "machinery",
        "depreciation_method": "straight_line",
        "useful_life_months": 60,
    }
    doc_values.update(values)
    if doc_values["asset_group"] == "intangible" and not doc_values.get("intangible_tax_group"):
        # an intangible asset has its group of the tax code (ПКУ ст. 138.3.4) — the first one unless given
        from beeone_app.assets import enums

        doc_values["intangible_tax_group"] = enums.ids("intangible_tax_group")[0]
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

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import put_record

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


def make_asset_depreciation_params(**values):
    """Create one record of the register «Asset Depreciation Params» (form entry, no registrar).

    Missing `organization`, `asset`, `income_expense_item` and `business_line` get new documents, so repeated calls
    never collide on the key (organization, asset, valid_from). Defaults: valid from 2026-01-01, straight line,
    60 months.
    """
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    doc_values = {
        "doctype": "Asset Depreciation Params",
        "valid_from": "2026-01-01",
        "depreciation_method": "straight_line",
        "useful_life_months": 60,
    }
    doc_values.update(values)
    if not doc_values.get("organization"):
        doc_values["organization"] = make_organization().name
    if not doc_values.get("asset"):
        doc_values["asset"] = make_fixed_asset().name
    if not doc_values.get("income_expense_item"):
        doc_values["income_expense_item"] = make_income_expense_item().name
    if not doc_values.get("business_line"):
        doc_values["business_line"] = make_business_line().name
    return frappe.get_doc(doc_values).insert(ignore_permissions=True)


def make_special_wear_monthly_writeoff(**values):
    """Create a Special Wear Monthly Writeoff (draft, empty calculation); a missing `organization` gets a new one."""
    from beeone_app.tests.factories.company import make_organization

    doc_values = {
        "doctype": "Special Wear Monthly Writeoff",
        "posting_date": "2026-01-31",
        "reflect_in_ledger": 1,
    }
    doc_values.update(values)
    if not doc_values.get("organization"):
        doc_values["organization"] = make_organization().name
    return frappe.get_doc(doc_values).insert(ignore_permissions=True)


def make_lease_interest_accrual(**values):
    """Create and save a draft Lease Interest Accrual (MAI-032); `lease` is required; a missing item and business line get new documents."""
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    data = {
        "doctype": "Lease Interest Accrual",
        "posting_date": "2026-03-31",
        "posting_time": "23:59:00",
        "reflect_in_ledger": 1,
        "schedule_date": "2026-03-31",
        "amount": 100,
    }
    data.update(values)
    if not data.get("lease"):
        raise ValueError("make_lease_interest_accrual: pass `lease` (no Lease Agreement factory exists yet)")
    if not data.get("income_expense_item"):
        data["income_expense_item"] = make_income_expense_item().name
    if not data.get("business_line"):
        data["business_line"] = make_business_line().name
    return frappe.get_doc(data).insert(ignore_permissions=True)


def make_special_wear_issue(**values):
    """Create a draft Special Wear Issue (MAI-037).

    Missing `organization`, `income_expense_item` and `business_line` get new documents; `warehouse`, `department`
    (and `employee` for the default recipient type) and `items` come from the caller. Recipient is an employee,
    write-off method «100 % при передачі».
    """
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    doc_values = {"doctype": "Special Wear Issue", "recipient_type": "employee", "writeoff_method": "at_once"}
    doc_values.update(values)
    if not doc_values.get("organization"):
        doc_values["organization"] = make_organization().name
    if not doc_values.get("income_expense_item"):
        doc_values["income_expense_item"] = make_income_expense_item().name
    if not doc_values.get("business_line"):
        doc_values["business_line"] = make_business_line().name
    return frappe.get_doc(doc_values).insert(ignore_permissions=True)


def make_lease_agreement(**values):
    """Create a Lease Agreement (MAI-014) of the organization as the lessee.

    `lease_kind` is «operating» by default (off-balance value 12 000, rent 1 000 a month, a new expense item);
    «finance» gets a new not accepted Fixed Asset and a fair value of 10 000. A missing organization, lessor and its
    contract of the kind «Інше» (the only kind a lease takes) in UAH get new records.
    """
    from beeone_app.tests.factories.company import make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_income_expense_item
    from beeone_app.tests.factories.products import make_vat_rate

    kind = values.get("lease_kind") or "operating"
    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty(is_supplier=1).name
    data = {
        "doctype": "Lease Agreement",
        "title": f"Оренда {make_tag(8)}",
        "organization": organization,
        "lease_kind": kind,
        "counterparty": counterparty,
        "object_name": f"Об'єкт {make_tag(6)}",
        "start_date": "2026-01-01",
        "end_date": "2028-12-31",
    }
    if kind == "operating":
        data.update(off_balance_value=12000, monthly_rent=1000)
    else:
        data.update(fair_value=10000, discount_rate=0)
    data.update(values)
    if not data.get("contract"):
        data["contract"] = make_counterparty_contract(
            counterparty=counterparty, organization=organization, contract_kind="other",
            settlement_currency=make_currency("UAH").name,
        ).name
    if not data.get("vat_rate"):
        data["vat_rate"] = make_vat_rate(vat_kind="taxable").name
    if kind == "operating" and not data.get("income_expense_item"):
        data["income_expense_item"] = make_income_expense_item().name
    if kind == "finance" and not data.get("asset"):
        data["asset"] = make_fixed_asset().name
    return frappe.get_doc(data).insert(ignore_permissions=True)
