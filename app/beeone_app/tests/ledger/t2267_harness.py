# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Harness of the per-document posting tests of T-2267 (AC3).

A rule is run through the real engine (``ledger_entries``, algorithm А1) on a stub document: the header, the rows of its tables
and the movements of the registers the rule reads are given by the test, the accounts and subconto are resolved against the
chart of the site. The stub saves the test from building 35 documents with their stocks and settlements; what the rule does
with the movements is what the test checks, the writing of the entries is covered by the engine tests.
"""

from contextlib import contextmanager
from decimal import Decimal
from unittest import mock

import frappe
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.ledger.postings import engine

DATE = "2026-11-10"


class _Meta:
    def has_field(self, name):
        return name == "reflect_in_ledger"


class StubDoc(frappe._dict):
    """The document the engine sees: a dict with attribute access, a name, a DocType and the field of the check."""

    meta = _Meta()
    creation = "2026-11-10 10:00:00"

    def get_movement_moment(self):
        return self.get("posting_date"), self.get("posting_time")


def make_doc(doctype, organization, **values) -> StubDoc:
    data = {
        "doctype": doctype,
        "name": f"{doctype[:3].upper()}-T2267-1",
        "organization": organization,
        "posting_date": DATE,
        "posting_time": "10:00:00",
        "reflect_in_ledger": 1,
    }
    data.update(values)
    doc = StubDoc(data)
    for key, value in list(doc.items()):
        if isinstance(value, list):
            doc[key] = [frappe._dict(row) if isinstance(row, dict) else row for row in value]
    return doc


@contextmanager
def ledger_on(registers: dict | None = None):
    """The ledger is kept; the register ``name`` reads the given movements (a list of dicts), the others are empty."""
    registers = registers or {}

    def read(self):
        return [frappe._dict(row) for row in registers.get(self.reg.name, [])]

    with mock.patch.object(engine, "ledger_enabled_on", return_value=True), mock.patch.object(RecordSet, "read", read):
        yield


def entries(doc, registers: dict | None = None) -> list[dict]:
    with ledger_on(registers):
        return engine.ledger_entries(doc)


def by_code(result: list[dict]) -> dict:
    """The entries by the code of the rule (the first one of a code)."""
    out = {}
    for entry in result:
        out.setdefault(entry["rule_code"], entry)
    return out


def sides(entry: dict) -> tuple:
    """(Дт, Кт, сума) of an entry; a missing side (an off-balance entry) is None."""
    return entry.get("account_dr"), entry.get("account_cr"), Decimal(str(entry.get("amount")))


def codes(result: list[dict]) -> list[str]:
    return [entry["rule_code"] for entry in result]


# ---------------------------------------------------------------- the records the rules look up


def _setup_site(case) -> None:
    from beeone_app.company.settings import clear_settings_cache
    from beeone_app.finance.data.management_accounts import ensure_management_accounts
    from beeone_app.tests.factories.company import make_currency

    case.currency = make_currency("UAH").name
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        frappe.db.set_single_value("BeeOne Settings", "accounting_currency", case.currency)
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
        frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
    frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
    frappe.db.set_single_value("BeeOne Settings", "use_multiple_organizations", 1)
    clear_settings_cache()
    ensure_management_accounts()


def _organization(vat_payer: int) -> str:
    from beeone_app.tests.factories.company import make_accounting_policy, make_organization
    from beeone_app.tests.factories.ledger import make_ledger_policy

    organization = make_organization().name
    # a payer needs an ITN on the organization (as in the trade-cycle test)
    frappe.db.set_value("Organization", organization, "vat_number", "123456789012")
    make_accounting_policy(organization=organization, vat_payer=vat_payer, vat_return_periodicity="month")
    make_ledger_policy(organization=organization, period="2026-01-01")
    return organization


def posting_case_class():
    from beeone_app.tests.base import HiveFirmTestCase

    class PostingCase(HiveFirmTestCase):
        """A VAT payer and a non-payer with a ledger, a supplier and a customer with their contracts, a stock item."""

        def setUp(self):
            super().setUp()
            from beeone_app.ledger.resolver import clear_account_cache
            from beeone_app.tests.factories.company import make_business_unit

            # the names of the records come again after the rollback of a test: an account found for them before is stale
            clear_account_cache()
            from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
            from beeone_app.tests.factories.products import make_item, make_vat_rate

            _setup_site(self)
            self.payer = _organization(1)
            self.non_payer = _organization(0)
            self.supplier = make_counterparty(is_supplier=1).name
            self.customer = make_counterparty(is_customer=1).name
            self.supplier_contract = make_counterparty_contract(
                counterparty=self.supplier, organization=self.payer, contract_kind="with_supplier", settlement_currency=self.currency,
                settlement_mode="by_documents",
            ).name
            self.customer_contract = make_counterparty_contract(
                counterparty=self.customer, organization=self.payer, contract_kind="with_customer", settlement_currency=self.currency,
                settlement_mode="by_documents",
            ).name
            self.vat20 = make_vat_rate(vat_kind="taxable").name
            self.item = make_item(vat_rate=self.vat20).name
            self.warehouse = make_business_unit(unit_type="warehouse").name
            self.department = make_business_unit(unit_type="department").name

        def contract(self, organization, counterparty, kind="with_supplier", settlement_mode="by_documents"):
            # settled by documents: the rules write ДР = the document (a contract settled as a whole writes none)
            from beeone_app.tests.factories.counterparties import make_counterparty_contract

            return make_counterparty_contract(
                counterparty=counterparty, organization=organization, contract_kind=kind, settlement_currency=self.currency,
                settlement_mode=settlement_mode,
            ).name

        def assertEntry(self, entry, dr, cr, amount, **subconto):
            """(Дт, Кт, сума) of the entry; ``subconto`` — expected values of ``dr_subconto`` / ``cr_subconto`` keys."""
            self.assertEqual(sides(entry), (dr, cr, Decimal(str(amount))), entry["rule_code"])
            for key, expected in subconto.items():
                side, _sep, kind = key.partition("__")
                self.assertEqual((entry.get(f"subconto_{side}") or {}).get(kind), expected, f"{entry['rule_code']} {key}")

        def assertSilent(self, doc, registers=None):
            """«Відображати в бухобліку» is off: the document has no entries (А1а)."""
            doc.reflect_in_ledger = 0
            self.assertEqual(entries(doc, registers), [])

    return PostingCase


def put_entry(organization, posting_date, registrar_type="Ledger Operation", dr=None, cr=None, amount=0, dr_subconto=(), cr_subconto=()):
    """One Ledger Entry of a fictitious registrar; ``*_subconto`` — [(kind, value)] in the order of the account."""
    from frappe.beeone.registers.record_set import register_write

    from beeone_app.tests.factories import make_tag

    row = {"organization": organization, "account_dr": dr, "account_cr": cr, "amount": amount, "posting_date": posting_date}
    for side, values in (("dr", dr_subconto), ("cr", cr_subconto)):
        for slot, (kind, value) in enumerate(values, 1):
            row[f"subconto_{side}_{slot}"] = value
            row[f"subconto_{side}_kind_{slot}"] = kind
    with register_write():
        RecordSet("Ledger Entry", registrar_type, f"T2532-{make_tag(8)}").replace([row])


def make_real(doctype, organization, **values):
    """An unsaved document of the DocType (with its methods, for the rules that call them) the engine can read."""
    data = {
        "doctype": doctype,
        "name": f"{doctype[:3].upper()}-T2267-1",
        "organization": organization,
        "posting_date": DATE,
        "posting_time": "10:00:00",
        "creation": "2026-11-10 10:00:00",
        "reflect_in_ledger": 1,
    }
    data.update(values)
    return frappe.get_doc(data)
