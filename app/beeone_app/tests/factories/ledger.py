# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «бухоблік» (ledger)."""

import string
import secrets
from beeone_app.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_subconto_kind(**values):
    """Фабрика для створення запису Subconto Kind з унікальним кодом та назвою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Subconto Kind",
        "name": f"kind_{tag}",
        "kind_name": f"Subconto {tag}",
        "is_dynamic": 0,
        "reference_doctype": "DocType",
        "allowed_doctypes": None,
        "is_predefined": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if defaults.get("is_dynamic"):
        if "allowed_doctypes" not in values or not defaults.get("allowed_doctypes"):
            defaults["allowed_doctypes"] = "DocType"
        if "reference_doctype" not in values:
            defaults["reference_doctype"] = None

    if frappe and getattr(frappe, "db", None):
        # Predefined kinds (counterparty, item, ...) already exist in the database: reuse them.
        existing = frappe.db.exists("Subconto Kind", defaults["name"]) or frappe.db.exists(
            "Subconto Kind", {"kind_name": defaults["kind_name"]}
        )
        if existing:
            return frappe.get_doc("Subconto Kind", existing)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.ledger.doctype.subconto_kind.subconto_kind import SubcontoKind
    doc = SubcontoKind(defaults)
    return doc


def make_ledger_account(code=None, **values):
    """Create a Ledger Account with optional Subconto Kind names."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Account")

    subconto = values.pop("subconto", [])
    if code is None:
        while True:
            code = str(secrets.randbelow(900000000) + 100000000)
            if not frappe.db.exists("Ledger Account", code):
                break

    rows = []
    for kind in subconto:
        required = 0
        if isinstance(kind, (tuple, list)):  # (kind, required) — T-2832
            kind, required = kind
        if not frappe.db.exists("Subconto Kind", kind):
            make_subconto_kind(name=kind, kind_name=kind)
        rows.append({"subconto_kind": kind, "turnover_only": 0, "is_required": required})

    doc = frappe.get_doc({
        "doctype": "Ledger Account",
        "code": code,
        "account_name": f"Test account {code}",
        "account_kind": "active_passive",
        **values,
    })
    doc.set("subconto", rows)
    doc.insert(ignore_permissions=True)
    return doc


def make_ledger_policy(organization=None, period=None, **values):
    """Фабрика для створення запису Ledger Policy."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Policy")

    if organization is None:
        organization = values.pop("organization", None)
    if period is None:
        period = values.pop("period", None)

    if organization is None:
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name

    if period is None:
        period = "2026-01-01"

    defaults = {
        "doctype": "Ledger Policy",
        "organization": organization,
        "period": period,
        "ledger_enabled": 1,
        "statement_form": "small",
        "result_closing_period": "month",
        "comment": "Default factory policy",
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_ledger_entry(account_dr=None, account_cr=None, amount=100, organization=None,
                      posting_date="2026-01-15", registrar=None, **values):
    """Write one Ledger Entry through a RecordSet of a fictitious (test) Ledger Operation registrar."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Entry")
    from frappe.beeone.registers.record_set import RecordSet, register_write

    registrar = registrar or f"TEST-LO-{make_tag(8)}"
    row = {
        "organization": organization,
        "account_dr": account_dr,
        "account_cr": account_cr,
        "amount": amount,
        "posting_date": posting_date,
        **values,
    }
    with register_write():
        RecordSet("Ledger Entry", "Ledger Operation", registrar).replace([row])
    name = frappe.db.get_value(
        "Ledger Entry", {"registrar_type": "Ledger Operation", "registrar": registrar}, "name"
    )
    return frappe.get_doc("Ledger Entry", name)


def make_tax_kind(**values):
    """Create a Tax Kind with unique code and tax_name, posting to Ledger Account 641."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Tax Kind")

    if not frappe.db.exists("Ledger Account", "641"):
        make_ledger_account(code="641")
    # 641 with the subaccounts of 1C is a group (T-2557): a tax kind posts to «Розрахунки з інших податків»
    account = "6415" if frappe.db.exists("Ledger Account", "6415") else "641"

    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Tax Kind",
        "code": f"tax_{tag}",
        "tax_name": f"Tax {tag}",
        "account": account,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_ledger_account_mapping(**values):
    """Create a Ledger Account Mapping; the default key is unique (a fresh Organization).

    The default «stock» account is 281 of the seeded chart: it keeps quantity and the item subconto (BUH-044).
    """
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Account Mapping")
    defaults = {"doctype": "Ledger Account Mapping", "account_purpose": "stock"}
    if not values.get("account"):
        if frappe.db.exists("Ledger Account", "281"):
            defaults["account"] = "281"
        else:
            if not frappe.db.exists("Ledger Account", "28"):
                make_ledger_account("28", account_kind="active", is_group=1)
            defaults["account"] = make_ledger_account(
                "281", parent_account="28", account_kind="active", quantity_accounting=1,
                subconto=["item", "warehouse"], account_name="Товари на складі",
            ).name
    if "organization" not in values:
        from beeone_app.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_ledger_operation(entries=None, **values):
    """Create a Ledger Operation; rows are dicts and are not changed. Without an organization a new one gets a ledger policy."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Operation")

    organization = values.pop("organization", None)
    if organization is None:
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        make_ledger_policy(organization=organization)
    rows = [dict(row) for row in (entries or [])]
    defaults = {
        "doctype": "Ledger Operation",
        "organization": organization,
        "posting_date": "2026-01-15",
        "posting_time": "10:00:00",
        "operation_content": "Бухгалтерська операція",
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    for row in rows:
        doc.append("entries", row)
    doc.insert(ignore_permissions=True)
    return doc


def make_ledger_period_closing(steps=None, **values):
    """Create a Ledger Period Closing; rows are dicts and are not changed. Without an organization a new one gets a ledger policy."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Period Closing")

    organization = values.pop("organization", None)
    if organization is None:
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        make_ledger_policy(organization=organization)
    rows = [dict(row) for row in (steps or [])]
    defaults = {"doctype": "Ledger Period Closing", "organization": organization, "period": "2026-01-01"}
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    for row in rows:
        doc.append("steps", row)
    doc.insert(ignore_permissions=True)
    return doc


def make_provision_settings(**values):
    """Create Provision Settings (BUH-215) for a fresh Organization with the typical debt classes."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create Provision Settings")
    from beeone_app.ledger.doctype.provision_settings.provision_settings import default_classes

    defaults = {"doctype": "Provision Settings", "doubtful_method": "classification"}
    if "organization" not in values:
        from beeone_app.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name
    if "reserve_release_item" not in values:
        from beeone_app.tests.factories.finance import make_income_expense_item

        defaults["reserve_release_item"] = make_income_expense_item(
            item_kind="income", expense_class=None, expense_element=None
        ).name
    if "classes" not in values:
        defaults["classes"] = default_classes()
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_dividend_accrual(**values):
    """Create a Dividend Accrual (BUH-231) with one founder row; header and rows may be overridden."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Dividend Accrual")
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty

    tag = make_tag(6)
    defaults = {
        "doctype": "Dividend Accrual",
        "posting_date": "2026-01-15",
        "organization": values.pop("organization", None) or make_organization().name,
        "decision": f"Protocol {tag}",
        "founders": values.pop("founders", None) or [
            {"founder": make_counterparty().name, "share": 100, "amount": 1000, "pit_rate": 5, "military_levy_rate": 5}
        ],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
