# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Accounting Policy"
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
READ_ONLY_ROLE = "Менеджер з продажу"


class TestKom013AccountingPolicyStructure(HiveFirmTestCase):
    """Structure, uniqueness, permission, RLS, desk and factory contracts for KOM-013, per docs/компанія/облікова-політика.md."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "accounting_policy" / "accounting_policy.json"
        self.assertTrue(path.is_file(), f"DocType 'Accounting Policy' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _options(self, fieldname) -> list:
        field = self._fields().get(fieldname)
        self.assertIsNotNone(field, f"Field '{fieldname}' is missing")
        self.assertEqual(field.get("fieldtype"), "Select")
        return [o.strip() for o in (field.get("options") or "").split("\n") if o.strip()]

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Accounting Policy is not installed")

    def _raw_values(self, **overrides):
        """Values for a direct insert; the organization is created before any role switch."""
        self._installed()
        org = self._factory("make_organization")()
        values = {
            "doctype": DOCTYPE,
            "organization": org.name,
            "valid_from": "2026-03-01",
            "tax_system": "general",
            "cost_method": "average_month",
        }
        values.update(overrides)
        return values

    def _uk_mapping(self) -> dict:
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            return {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

    @contextmanager
    def _restricted_user(self, roles, organizations):
        user = self._factory("make_user")(roles=list(roles))
        for organization in organizations:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": organization}
            ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_doctype_exists_not_submittable(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        self.assertFalse(int(data.get("is_submittable") or 0))
        self._installed()
        self.assertEqual(int(frappe.get_meta(DOCTYPE).is_submittable or 0), 0)
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Company")

    def test_autoname_hash_and_controller(self):
        data = self._doctype_json()
        self.assertEqual(data.get("autoname"), "hash")
        try:
            mod = importlib.import_module("beeone_app.company.doctype.accounting_policy.accounting_policy")
        except ImportError as exc:
            self.fail(f"Accounting Policy controller module is missing: {exc}")
        cls = getattr(mod, "AccountingPolicy", None)
        self.assertIsNotNone(cls, "Class AccountingPolicy is missing")
        self.assertTrue(issubclass(cls, frappe.model.document.Document))

    def test_required_fields(self):
        fields = self._fields()
        for name in ("valid_from", "organization", "tax_system", "cost_method"):
            with self.subTest(required=name):
                self.assertIn(name, fields, f"Field '{name}' is missing")
                self.assertTrue(bool(fields[name].get("reqd")), f"{name} must be required")
        for name in (
            "single_tax_rate", "vat_payer", "cash_basis_income_expense", "vat_return_periodicity",
            "ssc_self_payer", "ssc_base_kind", "create_bad_debt_reserve", "comment",
        ):
            with self.subTest(optional=name):
                self.assertIn(name, fields, f"Field '{name}' is missing")
                self.assertFalse(bool(fields[name].get("reqd")), f"{name} must not be required")

    def test_field_types(self):
        fields = self._fields()
        expected = {
            "valid_from": "Date",
            "organization": "Link",
            "tax_system": "Select",
            "single_tax_rate": "Float",
            "vat_payer": "Check",
            "cost_method": "Select",
            "cash_basis_income_expense": "Check",
            "vat_return_periodicity": "Select",
            "ssc_self_payer": "Check",
            "ssc_base_kind": "Select",
            "create_bad_debt_reserve": "Check",
            "comment": "Text",
        }
        for name, fieldtype in expected.items():
            with self.subTest(fieldname=name):
                self.assertIn(name, fields, f"Field '{name}' is missing")
                self.assertEqual(fields[name].get("fieldtype"), fieldtype)
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(str(fields["single_tax_rate"].get("precision")), "2")

    def test_tax_system_options(self):
        self.assertEqual(
            self._options("tax_system"),
            ["general", "simplified_1", "simplified_2", "simplified_3", "simplified_4"],
        )

    def test_cost_method_options(self):
        self.assertEqual(self._options("cost_method"), ["average_month", "fifo"])

    def test_periodicity_and_ssc_options(self):
        self.assertEqual([o for o in self._options("vat_return_periodicity") if o], ["month", "quarter"])
        self.assertEqual([o for o in self._options("ssc_base_kind") if o], ["minimum", "chosen", "exempt"])

    def test_no_changelog_no_child_tables(self):
        from beeone_app.company.platform import CHANGE_LOG

        self.assertNotIn(DOCTYPE, CHANGE_LOG)
        tables = [f for f in self._doctype_json()["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])

    def test_unique_index_declared_and_stored(self):
        """The (organization, valid_from) pair is unique at the database level."""
        self._installed()
        rows = frappe.db.sql(
            "SELECT indexdef FROM pg_indexes WHERE tablename = %s", ("tabAccounting Policy",), as_dict=True
        ) if frappe.db.db_type == "postgres" else frappe.db.sql(
            "SHOW INDEX FROM `tabAccounting Policy`", as_dict=True
        )
        if frappe.db.db_type == "postgres":
            unique = [r["indexdef"] for r in rows if "UNIQUE" in r["indexdef"]]
            self.assertTrue(
                any("organization" in d and "valid_from" in d for d in unique),
                f"No unique index over (organization, valid_from): {unique}",
            )
        else:
            cols = {}
            for r in rows:
                if not int(r["Non_unique"]):
                    cols.setdefault(r["Key_name"], []).append(r["Column_name"])
            self.assertIn(["organization", "valid_from"], list(cols.values()))

    # ------------------------------------------------------------------ translations

    def test_labels_uk(self):
        mapping = self._uk_mapping()
        self.assertEqual(mapping.get(DOCTYPE), "Облікова політика")
        fields = self._fields()
        expected = {
            "valid_from": "Діє з",
            "vat_payer": "Платник ПДВ",
            "cost_method": "Метод собівартості",
            "tax_system": "Система оподаткування",
            "organization": "Організація",
            "single_tax_rate": "Ставка єдиного податку, %",
            "cash_basis_income_expense": "Касовий метод доходів і витрат",
            "vat_return_periodicity": "Періодичність декларації з ПДВ",
            "ssc_self_payer": "Платник ЄСВ за себе",
            "ssc_base_kind": "База ЄСВ за себе за замовчуванням",
            "create_bad_debt_reserve": "Створювати резерв сумнівних боргів",
            "comment": "Коментар",
        }
        for name, text in expected.items():
            with self.subTest(fieldname=name):
                self.assertIn(name, fields)
                self.assertEqual(mapping.get(fields[name].get("label")), text)
        self.assertEqual(mapping.get("Average Month"), "Середня за місяць")
        self.assertEqual(mapping.get("Simplified 3"), "Єдиний податок, 3 група")

    # ------------------------------------------------------------------ behavior: validation and uniqueness

    def test_required_fields_enforced_on_insert(self):
        self._installed()
        for missing in ("valid_from", "organization", "tax_system", "cost_method"):
            values = self._raw_values()
            values.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(frappe.MandatoryError):
                    frappe.get_doc(values).insert(ignore_permissions=True)

    def test_unique_organization_and_date(self):
        make = self._factory("make_accounting_policy")
        first = make(valid_from="2026-01-01")
        with self.assertRaises(frappe.UniqueValidationError):
            frappe.get_doc(
                self._raw_values(organization=first.organization, valid_from="2026-01-01")
            ).insert(ignore_permissions=True)
        other_month = make(organization=first.organization, valid_from="2026-02-01")
        self.assertEqual(other_month.organization, first.organization)
        other_org = make(valid_from="2026-01-01")
        self.assertNotEqual(other_org.organization, first.organization)

    # ------------------------------------------------------------------ permissions

    def test_permissions_read_all_write_roles(self):
        self._installed()
        doc = self._factory("make_accounting_policy")()
        for role in WRITE_ROLES + [READ_ONLY_ROLE]:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

        values = self._raw_values(valid_from="2026-04-01")
        with self.as_user([READ_ONLY_ROLE]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values).insert()
            changed = frappe.get_doc(DOCTYPE, doc.name)
            changed.comment = "змінено менеджером"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                changed.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, "comment"))

    def test_write_roles_can_create_change_and_delete(self):
        from frappe.utils import add_months, get_first_day, today

        for index, role in enumerate(WRITE_ROLES):
            # a coming month: a past period is changed by the administrator only (KOM-132)
            values = self._raw_values(valid_from=str(add_months(get_first_day(today()), index + 1)))
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
                doc = frappe.get_doc(values).insert()
                doc.comment = "змінено " + role
                doc.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено " + role)
                frappe.delete_doc(DOCTYPE, doc.name)
                self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

    def test_row_level_security_by_organization(self):
        self._installed()
        make = self._factory("make_accounting_policy")
        org_a = self._factory("make_organization")()
        org_b = self._factory("make_organization")()
        policy_a = make(organization=org_a.name)
        policy_b = make(organization=org_b.name)
        values_b = self._raw_values(organization=org_b.name, valid_from="2026-06-01")
        with self._restricted_user(["Керівник"], [org_a.name]):
            visible = frappe.get_list(
                DOCTYPE, filters={"name": ["in", [policy_a.name, policy_b.name]]}, pluck="name"
            )
            self.assertEqual(visible, [policy_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=policy_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=policy_b.name))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(DOCTYPE, policy_b.name).check_permission("read")
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values_b).insert()

    # ------------------------------------------------------------------ platform

    def test_desk_entry(self):
        from beeone_app.company.platform import DESK

        names = [i if isinstance(i, str) else (i.get("doctype") or i.get("target")) for i in DESK["company"]]
        self.assertIn(DOCTYPE, names)
        for existing in ("Currency", "Organization", "Cash Box"):
            self.assertIn(existing, names)

        from beeone_app.core.desk import get_desk_sections

        with self.as_user([READ_ONLY_ROLE]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertTrue([i for i in items if i.get("doctype") == DOCTYPE], "Accounting Policy is not visible in the desk")

    # ------------------------------------------------------------------ factory

    def test_factory_make_accounting_policy(self):
        self._installed()
        make = self._factory("make_accounting_policy")
        doc = make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.tax_system, "general")
        self.assertEqual(doc.cost_method, "average_month")
        self.assertEqual(frappe.utils.getdate(doc.valid_from).day, 1)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))

        second = make()
        self.assertNotEqual(second.organization, doc.organization)

        org = self._factory("make_organization")()
        custom = make(organization=org.name, valid_from="2026-07-01", tax_system="simplified_3", single_tax_rate=5)
        self.assertEqual(custom.organization, org.name)
        self.assertEqual(str(custom.valid_from), "2026-07-01")
        self.assertEqual(custom.tax_system, "simplified_3")
        self.assertEqual(float(custom.single_tax_rate), 5)

    def test_factory_requires_create_permission(self):
        self._installed()
        make = self._factory("make_accounting_policy")
        with self.as_user([READ_ONLY_ROLE]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                make()
