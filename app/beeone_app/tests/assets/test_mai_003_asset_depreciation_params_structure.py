# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Contract tests for MAI-003: periodic information register «Asset Depreciation Params» — structure and rights.

Source of truth: docs/майно/параметри-амортизації.md («Структура», «Форма запису регістру», «Контроль»,
«Підсумки та продуктивність»). The task spec names other fields (`fixed_asset`, `salvage_value`, `is_depreciated`,
`start_date`); the docs win: period `valid_from`, dimensions `organization`, `asset`; resources `depreciation_method`,
`useful_life_months`, `liquidation_value`, `production_volume_total`, `department`, `income_expense_item`,
`business_line`; attribute `comment`. The spec's factory `make_asset_depreciation_params` is kept.

Deferred (objects of other tasks are missing): the asset-state / accepted-month / closed-period / method-vs-group
checks, the previous-slice autofill and the writes by the documents «Прийняття до обліку» and «Введення початкових залишків».
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.assets import enums
from beeone_app.tests.base import BeeOneTestCase

REGISTER = "Asset Depreciation Params"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "assets" / "doctype" / "asset_depreciation_params" / "asset_depreciation_params.json"
UK_CSV = APP / "assets" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник"]
NO_WRITE_ROLES = ["Менеджер з продажу", "Закупівельник", "Комірник", "Касир"]

DIMENSIONS = ["organization", "asset"]
RESOURCES = [
    "depreciation_method",
    "useful_life_months",
    "liquidation_value",
    "production_volume_total",
    "department",
    "income_expense_item",
    "business_line",
    "non_production",  # MAI-062, docs/майно/параметри-амортизації.md
    "suspended",  # T-2827: the depreciation is suspended (reconstruction, conservation; НП(С)БО 7 п. 23)
    "restart_term",  # T-2827: the record restarts the term of the straight line from the residual value
]
SPEC_FIELDS = ["fixed_asset", "salvage_value", "is_depreciated", "start_date"]
UK_NAMES = {
    "valid_from": "Діє з",
    "organization": "Організація",
    "asset": "Майно",
    "depreciation_method": "Метод амортизації",
    "useful_life_months": "Строк корисного використання, міс.",
    "liquidation_value": "Ліквідаційна вартість",
    "production_volume_total": "Загальний обсяг продукції",
    "department": "Підрозділ витрат",
    "income_expense_item": "Стаття витрат",
    "business_line": "Напрям діяльності",
    "non_production": "Невиробничий актив",
    "comment": "Коментар",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _params(**values):
    from beeone_app.tests.factories.assets import make_asset_depreciation_params

    return make_asset_depreciation_params(**values)


class TestMai003AssetDepreciationParamsStructure(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        if not settings.accounting_currency:
            settings.accounting_currency = make_currency().name
        if not settings.accounting_start_date:
            settings.accounting_start_date = "2026-01-01"
        settings.use_fixed_assets = 1
        settings.save(ignore_permissions=True)

    @contextmanager
    def _user(self, roles):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    def _values(self, **overrides):
        """Valid values for a hand-made record (what a form would send)."""
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        values = {
            "doctype": REGISTER,
            "valid_from": "2026-03-01",
            "organization": make_organization().name,
            "asset": make_fixed_asset().name,
            "depreciation_method": "straight_line",
            "useful_life_months": 60,
            "income_expense_item": make_income_expense_item().name,
            "business_line": make_business_line().name,
        }
        values.update(overrides)
        return values

    def _invalid(self, **overrides):
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)
        return str(ctx.exception)

    # ------------------------------------------------------------------ structure

    def test_register_is_periodic_information(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "assets")
        for flag in ("istable", "issingle", "is_submittable"):
            self.assertFalse(data.get(flag), flag)
        reg = _register()
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.register_doctype, REGISTER)
        self.assertEqual(reg.date_field, "valid_from")
        self.assertIn(reg.registrar_field, (None, False, ""), "a form record has no registrar of its own")
        self.assertIn(reg.totals, (None, False, "", "None"), "docs: підсумки не потрібні")

    def test_dimensions_resources_attribute(self):
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Dimension"], DIMENSIONS)
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], RESOURCES)
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Attribute"], ["comment"])
        restricted = {r.fieldname for r in reg.fields if r.restrict_rows}
        self.assertEqual(restricted, {"organization"}, "docs: RLS за організаціями")

    def test_field_types(self):
        fields = _fields()
        self.assertEqual(fields["valid_from"]["fieldtype"], "Date")
        self.assertTrue(fields["valid_from"].get("reqd"))
        links = {
            "organization": "Organization",
            "asset": "Fixed Asset",
            "department": "Business Unit",
            "income_expense_item": "Income Expense Item",
            "business_line": "Business Line",
        }
        for name, target in links.items():
            with self.subTest(field=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), target)
        for name in ("organization", "asset", "depreciation_method", "income_expense_item", "business_line"):
            self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")
        self.assertFalse(fields["department"].get("reqd"))
        self.assertFalse(fields["liquidation_value"].get("reqd"))
        self.assertEqual(fields["depreciation_method"]["fieldtype"], "Select")
        self.assertEqual(
            fields["depreciation_method"]["options"].split("\n"), [key for key, _ in enums.ENUMS["depreciation_method"]]
        )
        self.assertEqual(fields["useful_life_months"]["fieldtype"], "Int")
        self.assertEqual(fields["liquidation_value"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["liquidation_value"].get("precision")), "2")
        self.assertIn(fields["production_volume_total"]["fieldtype"], ("Float", "Currency"))
        self.assertEqual(str(fields["production_volume_total"].get("precision")), "3")
        self.assertIn(fields["comment"]["fieldtype"], ("Text", "Small Text", "Long Text"))

    def test_spec_fields_absent(self):
        """The task spec fields conflict with the docs and must not be created."""
        fields = _fields()
        for name in SPEC_FIELDS:
            self.assertNotIn(name, fields)

    def test_index_present(self):
        from frappe.beeone import db

        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "asset", "valid_from"]))

    # ------------------------------------------------------------------ factory and stored values

    def test_factory_params(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_business_unit, make_organization

        organization = make_organization().name
        asset = make_fixed_asset().name
        department = make_business_unit(unit_type="department").name
        doc = _params(
            organization=organization,
            asset=asset,
            valid_from="2026-04-01",
            depreciation_method="reducing_balance",
            useful_life_months=84,
            liquidation_value=1500.5,
            department=department,
            comment="Зміна параметрів",
        )
        stored = frappe.db.get_value(
            REGISTER,
            doc.name,
            ["organization", "asset", "valid_from", "depreciation_method", "useful_life_months", "liquidation_value",
             "department", "comment"],
            as_dict=True,
        )
        self.assertEqual((stored.organization, stored.asset, stored.department), (organization, asset, department))
        self.assertEqual(str(stored.valid_from), "2026-04-01")
        self.assertEqual(stored.depreciation_method, "reducing_balance")
        self.assertEqual(stored.useful_life_months, 84)
        self.assertEqual(float(stored.liquidation_value), 1500.5)
        self.assertEqual(stored.comment, "Зміна параметрів")

    def test_factory_defaults_are_repeatable(self):
        first, second = _params(), _params()
        self.assertNotEqual(first.name, second.name)
        for doc in (first, second):
            stored = frappe.get_doc(REGISTER, doc.name)
            self.assertTrue(stored.organization and stored.asset and stored.valid_from)
            self.assertTrue(stored.depreciation_method and stored.income_expense_item and stored.business_line)
            self.assertEqual(stored.valid_from.day if hasattr(stored.valid_from, "day") else int(str(stored.valid_from)[8:]), 1)

    def test_valid_from_normalized_to_month_start(self):
        doc = _params(valid_from="2026-05-17")
        self.assertEqual(str(frappe.db.get_value(REGISTER, doc.name, "valid_from")), "2026-05-01")

    def test_history_of_one_asset(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        asset = make_fixed_asset().name
        for month, life in (("2026-02-01", 60), ("2026-06-01", 72)):
            _params(organization=organization, asset=asset, valid_from=month, useful_life_months=life)
        rows = frappe.get_all(
            REGISTER,
            filters={"asset": asset},
            fields=["valid_from", "useful_life_months"],
            order_by="valid_from asc",
            limit=0,
        )
        self.assertEqual([(str(r.valid_from), r.useful_life_months) for r in rows], [("2026-02-01", 60), ("2026-06-01", 72)])

    # ------------------------------------------------------------------ checks

    def test_unique_per_organization_asset_month(self):
        first = _params(valid_from="2026-07-01")
        message = self._invalid(
            organization=first.organization, asset=first.asset, valid_from="2026-07-20"
        )
        self.assertIn("Параметри на цей місяць вже задано", message)
        _params(organization=first.organization, asset=first.asset, valid_from="2026-08-01")

    def test_mandatory_fields(self):
        for name in ("valid_from", "organization", "asset", "depreciation_method", "income_expense_item", "business_line"):
            with self.subTest(field=name):
                with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
                    frappe.get_doc(self._values(**{name: None})).insert(ignore_permissions=True)

    def test_useful_life_required_and_ranged_for_term_methods(self):
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(self._values(useful_life_months=None)).insert(ignore_permissions=True)
        for bad in (0, -5, 1201):
            with self.subTest(useful_life_months=bad):
                self._invalid(useful_life_months=bad)
        for good in (1, 1200):
            with self.subTest(useful_life_months=good):
                doc = frappe.get_doc(self._values(useful_life_months=good)).insert(ignore_permissions=True)
                self.assertEqual(frappe.db.get_value(REGISTER, doc.name, "useful_life_months"), good)

    def test_term_free_method_needs_no_useful_life(self):
        doc = frappe.get_doc(self._values(depreciation_method="none", useful_life_months=None)).insert(
            ignore_permissions=True
        )
        self.assertTrue(frappe.db.exists(REGISTER, doc.name))

    def test_production_method_needs_total_volume(self):
        message = self._invalid(depreciation_method="production", useful_life_months=None, production_volume_total=0)
        self.assertIn("Вкажіть загальний обсяг продукції", message)
        doc = frappe.get_doc(
            self._values(depreciation_method="production", useful_life_months=None, production_volume_total=1000.125)
        ).insert(ignore_permissions=True)
        self.assertEqual(float(frappe.db.get_value(REGISTER, doc.name, "production_volume_total")), 1000.125)

    def test_liquidation_value_not_negative(self):
        self._invalid(liquidation_value=-1)

    def test_department_must_be_department_type(self):
        from beeone_app.tests.factories.company import make_business_unit

        warehouse = make_business_unit(unit_type="warehouse").name
        message = self._invalid(department=warehouse)
        self.assertIn("Вибрана структурна одиниця не є підрозділом", message)

    def test_expense_item_must_be_expense(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        income = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None).name
        message = self._invalid(income_expense_item=income)
        self.assertIn("Стаття не є статтею витрат", message)

    def test_unknown_method_rejected(self):
        self._invalid(depreciation_method="unknown_method")

    # ------------------------------------------------------------------ rights

    def test_permission_matrix_json(self):
        perms = {p["role"]: p for p in _data().get("permissions", []) if p.get("role")}
        for role in WRITE_ROLES:
            for right in ("read", "write", "create"):
                self.assertTrue(perms.get(role, {}).get(right), f"{role} must have {right}")
        for role in NO_WRITE_ROLES:
            self.assertFalse(perms.get(role, {}).get("write"), role)
            self.assertFalse(perms.get(role, {}).get("create"), role)

    def test_write_roles_create_and_read(self):
        for role in WRITE_ROLES:
            with self.subTest(role=role):
                values = self._values()
                with self._user([role]):
                    doc = frappe.get_doc(values).insert()
                    self.assertTrue(frappe.has_permission(REGISTER, "read", doc=doc.name))
                    self.assertEqual(frappe.get_list(REGISTER, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_other_roles_cannot_write(self):
        existing = _params().name
        for role in NO_WRITE_ROLES:
            with self.subTest(role=role):
                values = self._values()
                with self._user([role]):
                    with self.assertRaises(PERMISSION_ERRORS):
                        frappe.get_doc(values).insert()
                    self.assertFalse(frappe.has_permission(REGISTER, "write", doc=existing))
                    self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=existing))

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a = make_organization().name
        org_b = make_organization().name
        row_a = _params(organization=org_a).name
        row_b = _params(organization=org_b).name
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": org_a}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.assets.platform import DESK

        names = [item if isinstance(item, str) else item.get("doctype") for item in DESK["assets"]]
        self.assertIn(REGISTER, names)
        self.assertIn("Fixed Asset", names, "existing entry must be kept")
        self.assertIn("Asset Balance", names, "existing entry must be kept")

    def test_permission_hooks(self):
        base = "beeone_app.assets.doctype.asset_depreciation_params.asset_depreciation_params"
        self.assertIn(f"{base}.has_permission", frappe.get_hooks("has_permission").get(REGISTER, []))
        self.assertIn(
            f"{base}.permission_query_conditions", frappe.get_hooks("permission_query_conditions").get(REGISTER, [])
        )

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Параметри амортизації", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
