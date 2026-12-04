# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for tax_reporting test data (Report Kind, Tax Parameter, Reporting Setting)."""

import random

import frappe
from beeone_app.tests.factories import make_tag


def _ensure_roles():
    """Ensure standard accounting and administration roles exist in Frappe DB."""
    if frappe and hasattr(frappe, "db") and frappe.db and hasattr(frappe.db, "exists"):
        for role_name in ("Головний бухгалтер", "Бухгалтер", "Керівник", "Адміністратор"):
            try:
                if not frappe.db.exists("Role", role_name):
                    frappe.get_doc({
                        "doctype": "Role",
                        "role_name": role_name,
                        "desk_access": 1,
                    }).insert(ignore_permissions=True)
            except Exception:
                pass


def make_report_kind(**values):
    """Create a Report Kind catalog entry for testing."""
    _ensure_roles()
    tag = make_tag()
    doc_values = {
        "doctype": "Report Kind",
        "code": f"rep_{tag}",
        "title": f"Report Kind {tag}",
        "periodicity": "quarter",
        "generator": "beeone_app.tax_reporting.gen",
        "signer_role": "Керівник",
        "is_submitted": 0,
        "is_active": 1,
        "deletion_mark": 0,
    }
    if values.get("is_submitted") == 1:
        if "form_code" not in values:
            doc_values["form_code"] = "J02001"
        if "form_sub" not in values:
            doc_values["form_sub"] = "01"
        if "form_version" not in values:
            doc_values["form_version"] = "26"
        if "xsd_name" not in values:
            doc_values["xsd_name"] = "J0200126.xsd"
        if "deadline_days" not in values:
            doc_values["deadline_days"] = 20

    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_tax_parameter(**values):
    """Create a Tax Parameter register record; the default date is unique per call."""
    if "valid_from" not in values:
        # a random day in 2001–2025 keeps (valid_from, parameter, organization) conflict-free
        values["valid_from"] = str(frappe.utils.add_days("2001-01-01", random.randint(0, 9000)))
    doc_values = {
        "doctype": "Tax Parameter",
        "parameter": "min_wage",
        "value": 8647,
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_reporting_setting(**values):
    """Create a Reporting Setting; a new Organization is made unless one is given (one setting per organization)."""
    _ensure_roles()
    if not values.get("organization"):
        from beeone_app.tests.factories.company import make_organization

        values["organization"] = make_organization().name
    doc_values = {
        "doctype": "Reporting Setting",
        "tax_office_code": "2600",
        "provider": "iit_eusign",
        "sign_level": "cades_t",
        "ca_mode": "online",
        "dps_environment": "production",
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_tax_book_entry(**values):
    """Post one row into the «Tax Book Entry» register by a new registrar and return the registrar.

    Missing organization gets a new Organization; `date` sets entry_date (default today). The amounts are stored
    as given (a negative amount is storno). The row goes through the Select and mandatory checks of the DocType.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import REGISTER_FIXTURE, _ensure_register_fixture

    row = dict(values)
    when = row.pop("date", None)
    now = now_datetime()
    day = getdate(when) if when else getdate(now)
    row.setdefault("entry_date", day)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    row.setdefault("entry_kind", "income")
    row.setdefault("amount", 100)
    row.setdefault("description", f"Tax book entry {make_tag()}")
    frappe.get_doc({"doctype": "Tax Book Entry", **row})._validate()

    _ensure_register_fixture()
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": "Tax Book Entry", "posting_date": day, "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    moment = Moment(day, timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet("Tax Book Entry", REGISTER_FIXTURE, registrar.name, moment=moment).append([row])
    return registrar


def make_budget_settlement_entry(**values):
    """Post one movement into the «Budget Settlement» register by a new registrar and return the registrar.

    Missing organization gets a new Organization; defaults are charge_kind single_tax, tax_period 2026-03-01,
    accrued 100 and paid 0. Both resources are movements of the receipt kind (docs: «Прихід»), so they are stored
    as given in absolute value. The row goes through the Select and mandatory checks of the DocType.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import put_record

    row = dict(values)
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    row.setdefault("charge_kind", "single_tax")
    row.setdefault("tax_period", "2026-03-01")
    row.setdefault("accrued", 100)
    row.setdefault("paid", 0)
    frappe.get_doc({"doctype": "Budget Settlement", **row})._validate()

    moment = None
    if when:
        day = getdate(when)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Budget Settlement", "receipt", moment=moment, **row)


def make_regulated_report(**values):
    """Create and save a Regulated Report (draft); a new Organization, Report Kind, signer and responsible are made unless given.

    Defaults: a quarterly original report for the first quarter of 2026, status draft. The signer and the responsible
    are one new Employee of the organization.
    """
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.payroll import make_employee

    _ensure_roles()
    if not values.get("organization"):
        values["organization"] = make_organization().name
    if not values.get("report_kind"):
        values["report_kind"] = make_report_kind().name
    if not values.get("signer") and not values.get("responsible"):
        values["signer"] = values["responsible"] = make_employee(organization=values["organization"]).name
    else:
        values.setdefault("signer", values.get("responsible"))
        values.setdefault("responsible", values.get("signer"))
    doc_values = {
        "doctype": "Regulated Report",
        "posting_date": "2026-04-05",
        "posting_time": "10:00:00",
        "periodicity": "quarter",
        "year": 2026,
        "period_number": 1,
        "period_from": "2026-01-01",
        "period_to": "2026-03-31",
        "report_type": "original",
        "tax_office_code": "2600",
        "regime": "fop_ep3",
        "vat_payer": 0,
        "parameters_snapshot": "{}",
        "status": "draft",
        "form_version": "26",
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc
