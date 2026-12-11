# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make
from beeone_app.tests.factories.company import make_currency

DOCTYPE = "Counterparty Contract"


def make_counterparty_contract(*args, **kwargs):
    try:
        from beeone_app.tests.factories.counterparties import (
            make_counterparty_contract as factory,
        )
    except (ImportError, AttributeError) as exc:
        raise AssertionError(
            "Factory make_counterparty_contract is not implemented"
        ) from None
    return factory(*args, **kwargs)


class TestKnt016ContractStructure(BeeOneTestCase):
    """Contract tests for the Counterparty Contract catalog (KNT-016)."""

    def _load_doctype(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "doctype" / "counterparty_contract"
            / "counterparty_contract.json"
        )
        if not path.is_file():
            self.fail(f"Counterparty Contract DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self):
        meta = self._load_doctype()
        return meta, {f.get("fieldname"): f for f in meta.get("fields", [])}

    def _contract_values(self, **overrides):
        self.assertTrue(
            frappe.db.exists("DocType", DOCTYPE), "DocType Counterparty Contract is missing"
        )
        values = {
            "doctype": DOCTYPE,
            "counterparty": make("Counterparty").name,
            "organization": make("Organization").name,
            "contract_kind": "with_customer",
            "contract_date": "2026-03-15",
            "settlement_currency": make_currency("UAH").name,
            "settlement_mode": "by_contract",
        }
        values.update(overrides)
        return values

    def _permissions(self, role):
        meta = self._load_doctype()
        return [p for p in meta.get("permissions", []) if p.get("role") == role]

    # ---- structure -------------------------------------------------------

    def test_doctype_fields(self):
        meta, fields = self._fields()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(meta.get("module"), "Counterparties")
        expected = {
            "contract_name": "Data",
            "counterparty": "Link",
            "organization": "Link",
            "contract_kind": "Select",
            "contract_number": "Data",
            "contract_date": "Date",
            "valid_until": "Date",
            "settlement_currency": "Link",
            "settlement_mode": "Select",
            "payment_term_days": "Int",
            "credit_limit": "Currency",
            "comment": "Small Text",
            "deletion_mark": "Check",
        }
        for name, fieldtype in expected.items():
            self.assertIn(name, fields, name)
            self.assertEqual(fields[name].get("fieldtype"), fieldtype, name)
        self.assertIn(fields["commission_percent"].get("fieldtype"), ("Percent", "Float"))
        self.assertEqual(int(fields["contract_name"].get("length") or 0), 150)
        self.assertEqual(int(fields["contract_number"].get("length") or 0), 50)
        self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["settlement_currency"].get("options"), "Currency")
        # T-2779: the only table is «Кредитні лінії» (docs/контрагенти/договори-контрагентів.md)
        tables = {name: f.get("options") for name, f in fields.items() if f.get("fieldtype") in ("Table", "Table MultiSelect")}
        self.assertEqual(tables, {"credit_lines": "Contract Credit Line"})
        self.assertEqual(fields["payment_terms"].get("options"), "Payment Terms")
        self.assertTrue(fields["credit_limit"].get("read_only"))
        self.assertTrue(fields["payment_term_days"].get("read_only"))

    def test_base_class_title_and_search(self):
        meta = self._load_doctype()
        module = importlib.import_module(
            "beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract"
        )
        self.assertTrue(issubclass(module.CounterpartyContract, BeeOneCatalog))
        self.assertEqual(meta.get("title_field"), "contract_name")
        search = [s.strip() for s in (meta.get("search_fields") or "").split(",")]
        self.assertIn("contract_name", search)
        self.assertIn("contract_number", search)
        self.assertFalse(meta.get("is_tree"))
        self.assertNotIn("is_group", {f.get("fieldname") for f in meta.get("fields", [])})

    def test_owner_hierarchy(self):
        self._load_doctype()
        rows = frappe.get_all(
            "Catalog",
            filters={"catalog_doctype": DOCTYPE},
            fields=["has_groups", "has_owner_hierarchy", "owner_hierarchy_field"],
        )
        self.assertEqual(len(rows), 1, "Catalog record for Counterparty Contract is missing")
        self.assertTrue(rows[0].has_owner_hierarchy)
        self.assertEqual(rows[0].owner_hierarchy_field, "counterparty")
        self.assertFalse(rows[0].has_groups)

    def test_required_fields(self):
        _, fields = self._fields()
        for name in ("counterparty", "organization", "contract_kind", "contract_date",
                     "settlement_currency", "settlement_mode"):
            self.assertTrue(fields[name].get("reqd"), name)
        self.assertFalse(fields["contract_name"].get("reqd"))
        for name in ("contract_number", "valid_until", "payment_term_days",
                     "credit_limit", "commission_percent", "comment"):
            self.assertFalse(fields[name].get("reqd"), name)

    def test_selects_use_enums(self):
        _, fields = self._fields()
        kinds = [o for o in (fields["contract_kind"].get("options") or "").split("\n") if o]
        modes = [o for o in (fields["settlement_mode"].get("options") or "").split("\n") if o]
        self.assertEqual(
            set(kinds),
            {"with_customer", "with_supplier", "with_commission_agent",
             "with_consignor", "other"},
        )
        self.assertEqual(len(kinds), 5)
        self.assertEqual(set(modes), {"by_contract", "by_documents"})
        self.assertEqual(len(modes), 2)

    def test_indexes_and_payment_term_range(self):
        meta, fields = self._fields()
        self.assertTrue(fields["contract_date"].get("search_index"))
        self.assertTrue(fields["counterparty"].get("search_index")
                        or "counterparty" in json.dumps(meta.get("indexes", meta)))
        self.assertEqual(fields["credit_limit"].get("precision"), "2")
        with self.assertRaises(Exception):
            make_counterparty_contract(payment_term_days=1000)
        with self.assertRaises(Exception):
            make_counterparty_contract(payment_term_days=-1)
        self.assertEqual(make_counterparty_contract(payment_term_days=999).payment_term_days, 999)

    def test_permissions_matrix(self):
        def flags(role):
            rows = [p for p in self._permissions(role) if not int(p.get("permlevel") or 0)]
            return {k: any(p.get(k) for p in rows) for k in ("read", "create", "write", "delete")}

        for role in ("Менеджер з продажу", "Закупівельник"):
            got = flags(role)
            self.assertTrue(got["read"] and got["create"] and got["write"], role)
            self.assertFalse(got["delete"], role)
        got = flags("Комірник")
        self.assertTrue(got["read"])
        self.assertFalse(got["create"] or got["write"] or got["delete"])
        for role in ("Керівник", "Адміністратор"):
            got = flags(role)
            self.assertTrue(all(got.values()), role)
        for role in ("Касир", "Технолог"):
            self.assertFalse(self._permissions(role), role)

    # ---- behaviour -------------------------------------------------------

    def test_factory_creates_contract(self):
        contract = make_counterparty_contract()
        self.assertTrue(frappe.db.exists(DOCTYPE, contract.name))
        self.assertTrue(contract.counterparty)
        self.assertTrue(frappe.db.exists("Counterparty", contract.counterparty))
        self.assertTrue(frappe.db.exists("Organization", contract.organization))
        self.assertTrue(frappe.db.exists("Currency", contract.settlement_currency))
        self.assertEqual(contract.contract_kind, "with_customer")
        self.assertEqual(str(contract.contract_date), "2026-03-15")
        self.assertEqual(contract.settlement_mode, "by_contract")
        other = make_counterparty_contract()
        self.assertNotEqual(contract.name, other.name)

    def test_factory_overrides_owner(self):
        owner = make("Counterparty")
        contract = make_counterparty_contract(counterparty=owner.name)
        self.assertEqual(contract.counterparty, owner.name)

    def test_manager_can_create(self):
        values = self._contract_values()
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc))

    def test_buyer_can_create(self):
        values = self._contract_values(contract_kind="with_supplier")
        with self.as_user(["Закупівельник"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_storekeeper_read_only(self):
        contract = make_counterparty_contract()
        values = self._contract_values()
        with self.as_user(["Комірник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=contract))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values).insert()

    def test_cashier_no_access(self):
        contract = make_counterparty_contract()
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=contract))

    def test_deletion_mark_permlevel(self):
        _, fields = self._fields()
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)
        for role in ("Керівник", "Адміністратор"):
            self.assertTrue(any(
                int(p.get("permlevel") or 0) == 1 and p.get("write")
                for p in self._permissions(role)), role)
        for role in ("Менеджер з продажу", "Закупівельник"):
            self.assertFalse(any(
                int(p.get("permlevel") or 0) == 1 and p.get("write")
                for p in self._permissions(role)), role)

        # a purchaser works only with supplier contracts (KNT-021); he marks a contract only while it has no
        # documents (docs/контрагенти/договори-контрагентів.md, «Позначка на видалення», KNT-022)
        contract = make_counterparty_contract(contract_kind="with_supplier")
        with self.as_user(["Закупівельник"]):
            doc = frappe.get_doc(DOCTYPE, contract.name)
            doc.deletion_mark = 1
            with patch("beeone_app.counterparties.usage.has_documents", return_value=True):
                try:
                    doc.save()
                except (frappe.PermissionError, PermissionError):
                    pass
            self.assertEqual(
                int(frappe.db.get_value(DOCTYPE, contract.name, "deletion_mark") or 0), 0)
            doc = frappe.get_doc(DOCTYPE, contract.name)
            doc.deletion_mark = 1
            doc.save()
            self.assertEqual(
                int(frappe.db.get_value(DOCTYPE, contract.name, "deletion_mark") or 0), 1)
        frappe.db.set_value(DOCTYPE, contract.name, "deletion_mark", 0)
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc(DOCTYPE, contract.name)
            doc.deletion_mark = 1
            doc.save()
            self.assertEqual(
                int(frappe.db.get_value(DOCTYPE, contract.name, "deletion_mark")), 1)

    def test_desk_and_change_log(self):
        platform = importlib.import_module("beeone_app.counterparties.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)

    def test_owner_is_not_group(self):
        group = make("Counterparty", is_group=1)
        values = self._contract_values(counterparty=group.name)
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(values).insert()
        # docs/контрагенти/договори-контрагентів.md, «Перевірки при записі»
        self.assertIn(f"„{group.name}“ — група контрагентів, вибрати можна лише елемент", str(ctx.exception))
