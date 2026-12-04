# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZVT-005: Регістр «Розрахунки з бюджетом» — структура залишкового регістру Budget Settlement.

Source of truth: docs/звітність/регістр-розрахунки-з-бюджетом.md («Структура», «Контроль», «Підсумки та
продуктивність»). The task text of ZVT-005 differs from the docs (dimensions tax_kind with single_tax / vat / pit /
military_tax / ssc, period; one resource amount); by the project rule the docs win: dimensions organization,
charge_kind (enumeration «Вид розрахунку з бюджетом», budget_charge_kind), tax_period, source_document; resources
accrued and paid; attribute payment_deadline.

Not covered here (other tasks or objects that do not exist yet): the movements of the documents that write the
register (Regulated Report, SSC Self Calculation, Bank Payment, Cash Payment), the accrual scheduler job,
the balance queries for the calendar and the monitor.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tax_reporting import enums
from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Budget Settlement"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "tax_reporting" / "doctype" / "budget_settlement" / "budget_settlement.json"
UK_CSV = APP / "tax_reporting" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
CHARGE_KINDS = ["single_tax", "pit", "military_levy", "ssc_self", "income_tax", "vat"]
DIMENSIONS = ["organization", "charge_kind", "tax_period", "source_document"]
RESOURCES = ["accrued", "paid"]
ATTRIBUTES = ["payment_deadline"]
READ_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
# task-text names that contradict the docs
LEGACY_FIELDS = ["tax_kind", "period", "amount"]
LEGACY_KINDS = ["military_tax", "ssc"]
UK_NAMES = {
    "organization": "Організація",
    "charge_kind": "Вид розрахунку",
    "tax_period": "Податковий період",
    "source_document": "Документ-підстава",
    "accrued": "Нараховано",
    "paid": "Сплачено",
    "payment_deadline": "Граничний строк сплати",
}


def _data() -> dict:
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields() -> dict:
    return {f["fieldname"]: f for f in _data().get("fields", []) if f.get("fieldname")}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is not registered in the platform"
    return frappe.get_doc("Register", REGISTER)


def _entry(**values):
    """Forward to make_budget_settlement_entry in factories/tax_reporting.py."""
    try:
        from beeone_app.tests.factories.tax_reporting import make_budget_settlement_entry as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_budget_settlement_entry is not implemented") from exc
    return factory(**values)


def _rows(**filters):
    return frappe.get_all(
        REGISTER,
        filters=filters,
        fields=["name", "organization", "charge_kind", "tax_period", "accrued", "paid", "payment_deadline"],
        order_by=None,
        limit=0,
    )


def _balance(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


def _uk_rows() -> list:
    assert UK_CSV.is_file(), "tax_reporting/translations/uk.csv is missing"
    with UK_CSV.open(encoding="utf-8", newline="") as f:
        return [row for row in csv.reader(f) if row]


class TestZvt005BudgetSettlementStructure(HiveFirmTestCase):
    """Contract tests for the balance register Budget Settlement (ZVT-005)."""

    # --------------------------------------------------------------- register
    def test_budget_settlement_balance(self):
        """Регістр розрахунків з бюджетом є залишковим: Accumulation: Balance, не оборотним."""
        data = _data()
        self.assertEqual(data.get("name"), REGISTER)
        self.assertEqual(str(data.get("module", "")).strip().lower().replace(" ", "_"), "tax_reporting")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertEqual(data.get(flag, 0), 0, flag)
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        meta = frappe.get_meta(REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(meta.has_field(reg.get(attr)), attr)

    def test_dimensions_defined(self):
        """Виміри: організація (RLS), вид розрахунку (перерахування), податковий період (Date), документ-підстава."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Dimension"], DIMENSIONS)
        fields = _fields()
        self.assertEqual(fields["organization"]["fieldtype"], "Link")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["charge_kind"]["fieldtype"], "Select")
        self.assertEqual(fields["tax_period"]["fieldtype"], "Date")
        self.assertIn(fields["source_document"]["fieldtype"], ("Dynamic Link", "Data"))
        restricted = {r.fieldname for r in reg.fields if r.restrict_rows}
        self.assertEqual(restricted, {"organization"}, "RLS: так — лише для організації")

    def test_charge_kind_enum(self):
        """charge_kind: Select з перерахування budget_charge_kind (шість значень docs), не зі списку з тексту задачі."""
        self.assertEqual(enums.ids("budget_charge_kind"), CHARGE_KINDS)
        options = [o.strip() for o in (_fields()["charge_kind"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(options, CHARGE_KINDS)
        for legacy in LEGACY_KINDS:
            self.assertNotIn(legacy, options)

    def test_resources_no_negative_control(self):
        """Ресурси accrued і paid: Currency(2); контролю від'ємного залишку немає (переплата допустима)."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], RESOURCES)
        fields = _fields()
        for name in RESOURCES:
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], "Currency")
                self.assertEqual(str(fields[name].get("precision")), "2")
        self.assertEqual(len(reg.control_negative), 0, "контролю від'ємного залишку немає")

    def test_attributes(self):
        """Реквізит payment_deadline — Date, необов'язковий."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Attribute"], ATTRIBUTES)
        field = _fields()["payment_deadline"]
        self.assertEqual(field["fieldtype"], "Date")
        self.assertFalse(field.get("reqd"))

    def test_task_text_names_absent(self):
        """Імена з тексту задачі, що суперечать docs, у регістрі відсутні."""
        fields = _fields()
        for name in LEGACY_FIELDS:
            self.assertNotIn(name, fields, f"'{name}' is a task-text name that contradicts the docs")

    def test_totals_and_index(self):
        """Підсумки: поточні залишки й обороти; індекс (organization, charge_kind, tax_period)."""
        from frappe.beeone import db

        self.assertIn("current balance", _register().totals)
        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "charge_kind", "tax_period"]))

    # ------------------------------------------------------------ factory/data
    def test_factory_entry(self):
        """Фабрика створює запис у регістрі: значення зберігаються, залишок = нараховано − сплачено."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        registrar = _entry(
            organization=organization, charge_kind="vat", tax_period="2026-01-01", accrued=1000.5, paid=0
        )
        self.assertTrue(registrar.name)
        _entry(organization=organization, charge_kind="vat", tax_period="2026-01-01", accrued=0, paid=400.25)
        rows = _rows(organization=organization)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row.charge_kind, "vat")
            self.assertEqual(str(row.tax_period), "2026-01-01")
        total = _balance(organization=organization, charge_kind="vat", tax_period="2026-01-01")
        self.assertEqual((total["accrued"], total["paid"]), (1000.5, 400.25))
        self.assertAlmostEqual(total["accrued"] - total["paid"], 600.25, places=2)

    def test_factory_defaults_idempotent(self):
        """Без аргументів фабрика створює запис для нової організації; повторні виклики не конфліктують."""
        first, second = _entry(), _entry()
        self.assertNotEqual(first.name, second.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"source_document": ["in", [first.name, second.name]]},
            fields=["organization", "charge_kind", "tax_period", "accrued"],
            limit=0,
        )
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertTrue(row.organization and row.charge_kind and row.tax_period)
        self.assertNotEqual(rows[0].organization, rows[1].organization)

    def test_payment_deadline_stored(self):
        """Граничний строк сплати зберігається як реквізит запису."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, accrued=500, payment_deadline="2026-04-20", tax_period="2026-04-01")
        rows = _rows(organization=organization)
        self.assertEqual(len(rows), 1)
        self.assertEqual(str(rows[0].payment_deadline), "2026-04-20")

    def test_overpayment_allowed(self):
        """Переплата допустима: paid більше за accrued дає від'ємний залишок без помилки."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, charge_kind="pit", accrued=100, paid=0)
        _entry(organization=organization, charge_kind="pit", accrued=0, paid=250)
        total = _balance(organization=organization, charge_kind="pit")
        self.assertEqual(total["accrued"] - total["paid"], -150)

    def test_balance_by_charge_kind(self):
        """Залишки за різними видами розрахунку не змішуються."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, charge_kind="single_tax", accrued=300)
        _entry(organization=organization, charge_kind="ssc_self", accrued=70)
        self.assertEqual(_balance(organization=organization, charge_kind="single_tax")["accrued"], 300)
        self.assertEqual(_balance(organization=organization, charge_kind="ssc_self")["accrued"], 70)
        self.assertEqual(_balance(organization=organization, charge_kind="vat")["accrued"], 0)

    def test_factory_rejects_unknown_charge_kind(self):
        """Вид розрахунку поза перерахуванням (значення з тексту задачі) не зберігається."""
        for legacy in LEGACY_KINDS:
            with self.subTest(kind=legacy), self.assertRaises(frappe.ValidationError):
                _entry(charge_kind=legacy)

    def test_direct_write_forbidden(self):
        """Пряме створення запису поза проведенням відхиляється."""
        from beeone_app.tests.factories.company import make_organization

        org = make_organization().name
        doc = frappe.get_doc(
            {"doctype": REGISTER, "organization": org, "charge_kind": "vat", "tax_period": "2026-05-01", "accrued": 10}
        )
        with self.assertRaises(PERMISSION_ERRORS):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"organization": org}))

    # ------------------------------------------------------------ rights
    def test_read_only_roles(self):
        """Читають бухгалтер, керівник, адміністратор; ніхто не пише, не створює й не видаляє записи."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization)
        name = frappe.db.get_value(REGISTER, {"organization": organization}, "name")
        self.assertTrue(name)
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(REGISTER, "read", doc=name))
                self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
                self.assertFalse(frappe.has_permission(REGISTER, "write", doc=name))
                self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(
                        {"doctype": REGISTER, "organization": organization, "charge_kind": "vat",
                         "tax_period": "2026-05-01", "accrued": 1}
                    ).insert()
        self.assertEqual(frappe.db.count(REGISTER, {"organization": organization}), 1)

    def test_rls_restrict_rows_by_organization(self):
        """Користувач з обмеженням за організацією бачить лише записи своєї організації."""
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a = make_organization().name
        org_b = make_organization().name
        _entry(organization=org_a)
        _entry(organization=org_b)
        row_a = frappe.db.get_value(REGISTER, {"organization": org_a}, "name")
        row_b = frappe.db.get_value(REGISTER, {"organization": org_b}, "name")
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

    # ------------------------------------------------------------ platform
    def test_desk_entry(self):
        """Budget Settlement додано в DESK підсистеми tax_reporting (чинні записи збережено)."""
        from beeone_app.tests.base import desk_names
        platform = importlib.import_module("beeone_app.tax_reporting.platform")
        for section in ("vat",):
            items = desk_names(platform.DESK.get(section, []))
            self.assertIn(REGISTER, items, f"'{REGISTER}' missing in DESK['{section}']")
            for existing in ("Report Kind", "Tax Parameter", "Reporting Setting", "Tax Book Entry"):
                self.assertIn(existing, items, f"existing entry '{existing}' lost in DESK['{section}']")

    def test_translations(self):
        """Переклади DocType і підписів полів — в tax_reporting/translations/uk.csv; наявні рядки збережено."""
        rows = _uk_rows()
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0].strip(), set()).add(row[1].strip() if len(row) > 1 else "")
        self.assertIn("Розрахунки з бюджетом", by_source.get(REGISTER, set()))
        self.assertTrue(by_source.get("Tax Book Entry"), "existing translation must be kept")
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
