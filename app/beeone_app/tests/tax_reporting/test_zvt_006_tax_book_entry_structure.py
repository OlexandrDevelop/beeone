# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZVT-006: Регістр «Книга обліку доходів і витрат» — структура оборотного регістру Tax Book Entry.

Source of truth: docs/звітність/регістр-книга-обліку.md («Структура», «Контроль», «Підсумки та продуктивність»).
The task text of ZVT-006 differs from the docs (dimension `income_expense_type` with cash_income / bank_income /
expense / return, `document_type`, `document_name`, a mandatory Currency `amount` and `description` Text); by the
project rule the docs win: dimensions organization, entry_kind (enumeration «Вид запису книги»), source_document
(composite, the registrar), counterparty, item; resources amount, vat_amount; attributes entry_date, description
(500), is_manual, proof_document (250).

Not covered here (out of the task, other tasks or objects that do not exist yet): the movements of the documents
that write the register, the manual-entry form and its server checks (amount > 0, closed period, proof document
warning), the check that the organization is a ФОП / ТОВ на ЄП (the Organization has no tax-system fields yet),
the book reports.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tax_reporting import enums
from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Tax Book Entry"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "tax_reporting" / "doctype" / "tax_book_entry" / "tax_book_entry.json"
UK_CSV = APP / "tax_reporting" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
KIND_IDS = ["income", "non_income", "expense", "non_expense"]
DIMENSIONS = ["organization", "entry_kind", "source_document", "counterparty", "item"]
RESOURCES = ["amount", "vat_amount"]
ATTRIBUTES = ["entry_date", "description", "is_manual", "proof_document"]
# task-text names that contradict the docs
LEGACY_FIELDS = ["income_expense_type", "document_type", "document_name"]


def _data() -> dict:
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields() -> dict:
    return {f["fieldname"]: f for f in _data().get("fields", []) if f.get("fieldname")}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is not registered in the platform"
    return frappe.get_doc("Register", REGISTER)


def _entry(**values):
    """Forward to make_tax_book_entry in factories/tax_reporting.py."""
    try:
        from beeone_app.tests.factories.tax_reporting import make_tax_book_entry as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_tax_book_entry is not implemented") from exc
    return factory(**values)


def _rows(**filters):
    return frappe.get_all(
        REGISTER,
        filters=filters,
        fields=["name", "organization", "entry_kind", "counterparty", "item", "amount", "vat_amount", "entry_date",
                "description", "is_manual", "proof_document"],
        order_by=None,
        limit=0,
    )


def _uk() -> dict:
    assert UK_CSV.is_file(), "tax_reporting/translations/uk.csv is missing"
    result = {}
    with UK_CSV.open(encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) >= 2 and row[0].strip():
                result.setdefault(row[0].strip(), row[1].strip())
    return result


class TestZvt006TaxBookEntryStructure(HiveFirmTestCase):
    """Contract tests for the turnover register Tax Book Entry (ZVT-006)."""

    # --------------------------------------------------------------- register
    def test_tax_book_turnover(self):
        """Регістр книги обліку є оборотним: Accumulation: Turnover, реєстратор — документ-джерело."""
        data = _data()
        self.assertEqual(data.get("name"), REGISTER)
        self.assertEqual(str(data.get("module", "")).strip().lower().replace(" ", "_"), "tax_reporting")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertEqual(data.get(flag, 0), 0, flag)
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Turnover")
        self.assertEqual(reg.register_doctype, REGISTER)
        meta = frappe.get_meta(REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "line_no_field", "date_field", "time_field",
                     "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(meta.has_field(reg.get(attr)), attr)
        self.assertEqual(reg.date_field, "entry_date", "періодичність — день, ведучий період — дата запису")
        self.assertEqual(reg.registrar_field, "source_document", "документ-джерело є реєстратором")

    def test_dimensions(self):
        """Виміри: organization (RLS), entry_kind, source_document, counterparty, item; типи й обов'язковість."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Dimension"], DIMENSIONS)
        fields = _fields()
        self.assertEqual(fields["organization"]["fieldtype"], "Link")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["entry_kind"]["fieldtype"], "Select")
        self.assertEqual(fields["counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        self.assertEqual(fields["item"]["fieldtype"], "Link")
        self.assertEqual(fields["item"].get("options"), "Income Expense Item")
        self.assertIn(fields["source_document"]["fieldtype"], ("Dynamic Link", "Data"))
        for name in ("organization", "entry_kind"):
            self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")
        for name in ("counterparty", "item"):
            self.assertFalse(fields[name].get("reqd"), f"{name} may be empty")
        restricted = {r.fieldname for r in reg.fields if r.restrict_rows}
        self.assertEqual(restricted, {"organization"}, "RLS: так — лише для організації")

    def test_resources(self):
        """Ресурси amount і vat_amount: Currency(2); без контролю залишку."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], RESOURCES)
        fields = _fields()
        for name in RESOURCES:
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], "Currency")
                self.assertEqual(str(fields[name].get("precision")), "2")
        self.assertTrue(fields["amount"].get("reqd"), "amount is mandatory")
        self.assertFalse(fields["vat_amount"].get("reqd"), "vat_amount is only for ЄП 3 with VAT")
        self.assertEqual(len(reg.control_negative), 0, "обороти: контролю від'ємного залишку немає")

    def test_attributes(self):
        """Реквізити: entry_date Date (обов'язкова), description Data(500), is_manual Check, proof_document Data(250)."""
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Attribute"], ATTRIBUTES)
        fields = _fields()
        self.assertEqual(fields["entry_date"]["fieldtype"], "Date")
        self.assertTrue(fields["entry_date"].get("reqd"))
        self.assertIn(fields["description"]["fieldtype"], ("Data", "Small Text"))
        self.assertEqual(int(fields["description"].get("length") or 0), 500)
        self.assertEqual(fields["is_manual"]["fieldtype"], "Check")
        self.assertEqual(fields["proof_document"]["fieldtype"], "Data")
        self.assertEqual(int(fields["proof_document"].get("length") or 0), 250)
        self.assertFalse(fields["proof_document"].get("reqd"), "обов'язковий лише для витрат — перевірка форми")

    def test_task_text_names_absent(self):
        """Імена з тексту задачі, що суперечать docs, у регістрі відсутні."""
        fields = _fields()
        for name in LEGACY_FIELDS:
            self.assertNotIn(name, fields, f"'{name}' is a task-text name that contradicts the docs")

    def test_entry_kind_enum(self):
        """entry_kind: Select з перерахування «Вид запису книги» (book_entry_kind в enums.py), не з тексту задачі."""
        self.assertEqual(enums.ids("book_entry_kind"), KIND_IDS)
        options = [o.strip() for o in (_fields()["entry_kind"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(options, KIND_IDS)
        self.assertEqual(enums.label("book_entry_kind", "non_income"), "Не дохід")
        for legacy in ("cash_income", "bank_income", "return"):
            self.assertNotIn(legacy, options)

    def test_no_totals_beyond_monthly_and_indexes(self):
        """Підсумки: місячні обороти; індекси (organization, entry_date) і за документом-джерелом."""
        from frappe.beeone import db

        reg = _register()
        self.assertEqual(reg.totals, "Monthly turnovers")
        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "entry_date"]), "index (organization, entry_date)")
        by_source = db.index_on(table, ["source_document"]) or db.index_on(table, ["source_document_type", "source_document"])
        self.assertTrue(by_source, "index on source_document")

    # ------------------------------------------------------------ factory/data
    def test_factory_entry(self):
        """Фабрика фіксує запис для книги обліку: значення зберігаються в регістрі, типові — валідні."""
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_income_expense_item

        organization = make_organization().name
        counterparty = make_counterparty().name
        item = make_income_expense_item().name
        registrar = _entry(
            organization=organization,
            entry_kind="expense",
            counterparty=counterparty,
            item=item,
            amount=1200.5,
            vat_amount=200.08,
            description="Оплата постачальнику",
            proof_document="Накладна № 15",
            is_manual=1,
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = _rows(organization=organization)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.entry_kind, row.counterparty, row.item), ("expense", counterparty, item))
        self.assertEqual((float(row.amount), float(row.vat_amount)), (1200.5, 200.08))
        self.assertEqual(str(row.entry_date), "2026-03-15")
        self.assertEqual((row.description, row.proof_document, row.is_manual), ("Оплата постачальнику", "Накладна № 15", 1))

    def test_factory_defaults(self):
        """Без аргументів фабрика створює запис «Дохід» для нової організації; повторні виклики не конфліктують."""
        first, second = _entry(), _entry()
        self.assertNotEqual(first.name, second.name)
        rows = frappe.get_all(REGISTER, filters={"source_document": ["in", [first.name, second.name]]},
                              fields=["organization", "entry_kind", "amount", "description", "entry_date"], limit=0)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row.entry_kind, "income")
            self.assertTrue(row.organization and row.description and row.entry_date)
            self.assertTrue(float(row.amount))
        self.assertNotEqual(rows[0].organization, rows[1].organization)

    def test_amount_resource(self):
        """Ресурс amount зберігає суму операції (дві цифри після коми), зменшення — від'ємним записом."""
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.inventory import balance

        organization = make_organization().name
        _entry(organization=organization, amount=1000.555, date="2026-04-01")
        _entry(organization=organization, amount=-300, entry_kind="income", date="2026-04-02")
        _entry(organization=organization, amount=50, entry_kind="non_income", date="2026-04-03")
        totals = balance(REGISTER, organization=organization, entry_kind="income")
        self.assertAlmostEqual(totals["amount"], 1000.56 - 300, places=2)
        self.assertEqual(balance(REGISTER, organization=organization, entry_kind="non_income")["amount"], 50)
        self.assertEqual(balance(REGISTER, organization=organization, entry_kind="expense")["amount"], 0)

    def test_factory_rejects_unknown_kind_and_missing_amount(self):
        """Вид запису поза перерахуванням і запис без суми не зберігаються (перевірки DocType)."""
        with self.assertRaises(frappe.ValidationError):
            _entry(entry_kind="cash_income")  # a value of the task text, not in docs
        with self.assertRaises(frappe.ValidationError):
            _entry(amount=None)

    def test_rows_written_only_by_registrars(self):
        """Пряме створення запису поза проведенням відхиляється (оборотний регістр пишуть реєстратори)."""
        from beeone_app.tests.factories.company import make_organization

        org = make_organization().name
        with self.assertRaises(PERMISSION_ERRORS):
            frappe.get_doc({"doctype": REGISTER, "organization": org, "entry_kind": "income", "amount": 10,
                            "entry_date": "2026-05-01", "description": "x"}).insert(ignore_permissions=True)

    # ------------------------------------------------------------ rights
    def test_roles_permissions_configuration(self):
        """У DocType JSON: читають Бухгалтер-обліковець, Керівник, Адміністратор; ніхто, крім адміністраторів, не видаляє."""
        perms = {p["role"]: p for p in _data().get("permissions", []) if p.get("role")}
        for role in ("Бухгалтер-обліковець", "Адміністратор"):
            self.assertTrue(perms.get(role, {}).get("read"), f"{role} must read the register")
        for role, perm in perms.items():
            if role not in ("System Manager", "Адміністратор"):
                self.assertFalse(perm.get("delete"), f"{role} must not delete register rows")
        for role in ("Менеджер з продажу", "Комірник", "Касир", "Закупівельник"):
            if role in perms:
                self.assertFalse(perms[role].get("read"), f"{role} must not read the book")

    def test_role_actions_in_practice(self):
        """Бухгалтер-обліковець читає регістр; Касир отримує PermissionError; адміністратор бачить запис."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization)
        self.assertEqual(len(_rows(organization=organization)), 1, "administrator sees the row")
        with self.as_user(["Бухгалтер-обліковець"]):
            frappe.get_list(REGISTER, filters={"organization": organization}, limit=1)
        with self.as_user(["Касир"]):
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_list(REGISTER, limit=1)

    # ------------------------------------------------------------ platform
    def test_desk_entry(self):
        """Tax Book Entry додано в DESK підсистеми tax_reporting (чинні записи збережено)."""
        from beeone_app.tests.base import desk_names
        platform = importlib.import_module("beeone_app.tax_reporting.platform")
        for section in ("vat",):
            items = desk_names(platform.DESK.get(section, []))
            self.assertIn("Tax Book Entry", items, f"'Tax Book Entry' missing in DESK['{section}']")
            for existing in ("Report Kind", "Tax Parameter", "Reporting Setting"):
                self.assertIn(existing, items, f"existing entry '{existing}' lost in DESK['{section}']")

    def test_translations(self):
        """Переклади DocType і підписів полів — в tax_reporting/translations/uk.csv; наявні рядки збережено."""
        uk = _uk()
        self.assertTrue(uk.get("Tax Book Entry"), "'Tax Book Entry' must be translated")
        self.assertTrue(uk.get("Tax Parameter"), "existing translation 'Tax Parameter' must be kept")
        labels = {f["label"] for f in _fields().values() if f.get("label")}
        for needed in ("Organization", "Entry Kind", "Counterparty", "Amount", "Description"):
            self.assertIn(needed, labels, f"field label '{needed}' expected in tax_book_entry.json")
        missing = sorted(label for label in labels if not uk.get(label))
        self.assertEqual(missing, [], f"field labels without translation in uk.csv: {missing}")
        self.assertEqual(uk["non_income"], "Не дохід", "existing rows kept")
