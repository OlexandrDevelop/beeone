# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Bank Account"
ALL_ROLES = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]
SUBSECTION = "Каси, банківські рахунки, валюти"


class TestKom008BankAccountStructure(HiveFirmTestCase):
    """Structure, permission, desk and factory contracts for KOM-008: Bank Account, per docs/компанія/банківські-рахунки.md."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "bank_account" / "bank_account.json"
        self.assertTrue(path.is_file(), f"DocType 'Bank Account' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _options(self, fieldname):
        field = self._fields()[fieldname]
        return [o.strip() for o in (field.get("options") or "").split("\n") if o.strip()]

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make_bank_account(self, **values):
        return self._factory("make_bank_account")(**values)

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Bank Account is not installed")

    def _prerequisites(self):
        """Owner organization, bank and UAH currency created outside any restricted user."""
        make_organization = self._factory("make_organization")
        make_bank = self._factory("make_bank")
        make_currency = self._factory("make_currency")
        make_iban = self._factory("make_iban")
        org = make_organization()
        bank = make_bank()
        currency = make_currency("UAH")
        return org, bank, currency, make_iban

    def _raw_values(self, **overrides):
        """Values for a direct insert (permissions of the current user are enforced)."""
        org, bank, currency, make_iban = self._prerequisites()
        iban = make_iban(bank.mfo, int(frappe.generate_hash(length=6), 16))
        values = {
            "doctype": DOCTYPE,
            "owner_type": "organization",
            "owner": org.name,
            "iban": iban,
            "bank": bank.name,
            "currency": currency.name,
            "title": f"{iban}, {bank.title}",
        }
        values.update(overrides)
        return values

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля п. 1 є із заявленими типами, довжинами й обов'язковістю."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()

        expected = {
            "code": ("Data", 9),
            "owner_type": ("Select", None),
            "owner_doctype": ("Data", None),
            "owner": ("Dynamic Link", None),
            "iban": ("Data", 34),
            "bank": ("Link", None),
            "currency": ("Link", None),
            "title": ("Data", 150),
            "is_closed": ("Check", None),
            "closing_date": ("Date", None),
            "payment_purpose_default": ("Data", 250),
            "payment_limit": ("Currency", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)

        self.assertTrue(bool(fields["code"].get("read_only")), "code must be read-only")
        self.assertTrue(bool(fields["owner_doctype"].get("read_only")), "owner_doctype must be read-only")
        self.assertTrue(bool(fields["owner_doctype"].get("hidden")), "owner_doctype must be hidden")
        for name in ("owner_type", "owner", "iban", "bank", "currency", "title"):
            with self.subTest(required=name):
                self.assertTrue(bool(fields[name].get("reqd")), f"{name} must be required")
        for name in ("is_closed", "closing_date", "payment_purpose_default", "payment_limit", "comment", "deletion_mark"):
            with self.subTest(optional=name):
                self.assertFalse(bool(fields[name].get("reqd")), f"{name} must not be required")

    def test_title_search_fields_and_controller(self):
        """Пошук за IBAN, найменуванням і банком згідно docs; контролер — HiveFirmCatalog."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertTrue({"iban", "title", "bank"}.issubset(search))

        try:
            mod = importlib.import_module("beeone_app.company.doctype.bank_account.bank_account")
        except ImportError as exc:
            self.fail(f"Bank Account controller module is missing: {exc}")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "BankAccount", None)
        self.assertIsNotNone(cls, "Class BankAccount is missing")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_owner_is_dynamic_link(self):
        """owner — Dynamic Link за службовим owner_doctype; owner_doctype не є Link."""
        fields = self._fields()
        self.assertEqual(fields["owner"].get("fieldtype"), "Dynamic Link")
        self.assertEqual(fields["owner"].get("options"), "owner_doctype")
        self.assertNotEqual(fields["owner_doctype"].get("fieldtype"), "Link")

    def test_owner_type_options(self):
        self.assertEqual(self._options("owner_type"), ["organization", "counterparty"])

    def test_links(self):
        fields = self._fields()
        self.assertEqual(fields["bank"].get("fieldtype"), "Link")
        self.assertEqual(fields["bank"].get("options"), "Bank")
        self.assertEqual(fields["currency"].get("fieldtype"), "Link")
        self.assertEqual(fields["currency"].get("options"), "Currency")

    def test_no_dependency_on_counterparty_catalog(self):
        """Структура не посилається на Counterparty (контрагент посилається на рахунок)."""
        data = self._doctype_json()
        linked = [
            f for f in data["fields"]
            if f.get("fieldtype") in ("Link", "Table", "Table MultiSelect") and f.get("options") == "Counterparty"
        ]
        self.assertEqual(linked, [])

    def test_no_hierarchy_no_child_tables(self):
        """Плоский довідник: без дерева, груп і табличних частин."""
        data = self._doctype_json()
        self.assertFalse(data.get("is_tree"))
        self.assertFalse(data.get("nsm_parent_field"))
        fields = self._fields()
        for name in ("is_group", "parent_bank_account"):
            self.assertNotIn(name, fields)
        tables = [f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])

    def test_copy_clears_per_docs(self):
        """При копіюванні code, iban, is_closed, closing_date і deletion_mark порожні (docs), решта — з оригіналу."""
        fields = self._fields()
        for name in ("code", "iban", "is_closed", "closing_date", "deletion_mark"):
            with self.subTest(no_copy=name):
                self.assertTrue(bool(fields[name].get("no_copy")), f"{name} must be no_copy")
        self._installed()
        src = self._make_bank_account(payment_purpose_default="Оплата за послуги", comment="Коментар")
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertFalse(copy.code)
        self.assertFalse(copy.iban)
        self.assertFalse(int(copy.is_closed or 0))
        self.assertFalse(copy.closing_date)
        self.assertFalse(int(copy.deletion_mark or 0))
        self.assertEqual(copy.owner_type, src.owner_type)
        self.assertEqual(copy.owner, src.owner)
        self.assertEqual(copy.bank, src.bank)
        self.assertEqual(copy.currency, src.currency)
        self.assertEqual(copy.payment_purpose_default, "Оплата за послуги")
        self.assertEqual(copy.comment, "Коментар")

    # ------------------------------------------------------------------ owner_doctype

    def test_owner_doctype_set_from_owner_type(self):
        """organization → Organization; counterparty → Counterparty, без звернення до довідника контрагентів."""
        self._installed()
        doc = self._make_bank_account()
        self.assertEqual(doc.owner_type, "organization")
        self.assertEqual(doc.owner_doctype, "Organization")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner_doctype"), "Organization")

        other = frappe.new_doc(DOCTYPE)
        other.owner_type = "counterparty"
        other.owner = "Неіснуючий контрагент"
        other.run_method("before_validate")
        self.assertEqual(other.owner_doctype, "Counterparty")

        other.owner_type = "organization"
        other.run_method("before_validate")
        self.assertEqual(other.owner_doctype, "Organization")

    # ------------------------------------------------------------------ defaults and autonumbering

    def test_code_autonumber(self):
        """Перші два рахунки: 00000001, 00000002; name == code."""
        self._installed()
        frappe.db.delete(DOCTYPE)
        first = self._make_bank_account()
        second = self._make_bank_account()
        self.assertEqual(first.code, "00000001")
        self.assertEqual(first.name, first.code)
        self.assertEqual(second.code, "00000002")
        self.assertEqual(second.name, second.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, "00000001"))

    def test_payment_limit_default_zero(self):
        fields = self._fields()
        self.assertEqual(float(fields["payment_limit"].get("default") or 0), 0)
        self._installed()
        self.assertEqual(float(frappe.new_doc(DOCTYPE).payment_limit or 0), 0)
        doc = self._make_bank_account()
        self.assertEqual(float(doc.payment_limit), 0)

    # ------------------------------------------------------------------ permissions

    def test_read_all_roles(self):
        """Усі 7 ролей читають рахунок."""
        self._installed()
        doc = self._make_bank_account()
        for role in ALL_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_write_roles(self):
        """«Бухгалтер-обліковець», «Керівник», «Адміністратор» створюють рахунок організації; «Касир» і «Комірник» — PermissionError."""
        self._installed()
        for role in ("Бухгалтер-обліковець", "Керівник", "Адміністратор"):
            values = self._raw_values()
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
                doc.comment = "змінено " + role
                doc.save()
        for role in ("Касир", "Комірник"):
            values = self._raw_values()
            with self.subTest(denied=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
                with self.assertRaises((frappe.PermissionError, PermissionError)):
                    frappe.get_doc(values).insert()

    def test_counterparty_account_roles_may_create(self):
        """«Менеджер з продажу» і «Закупівельник» мають право створення (обмеження до контрагентів — KOM-097)."""
        self._installed()
        for role in ("Менеджер з продажу", "Закупівельник"):
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
                self.assertTrue(frappe.has_permission(DOCTYPE, "write"))

    def test_deletion_mark_only_administrator(self):
        """deletion_mark: permlevel 1, запис лише «Адміністратор»."""
        self.assertEqual(int(self._fields()["deletion_mark"].get("permlevel") or 0), 1)
        level_one_writers = {
            p["role"] for p in self._doctype_json().get("permissions", [])
            if int(p.get("permlevel") or 0) == 1 and p.get("write")
        }
        self.assertEqual(level_one_writers, {"Адміністратор"})

        doc = self._make_bank_account()
        with self.as_user(["Керівник"]):
            boss_doc = frappe.get_doc(DOCTYPE, doc.name)
            boss_doc.deletion_mark = 1
            boss_doc.comment = "змінено керівником"
            try:
                boss_doc.save()
            except (frappe.PermissionError, PermissionError):
                pass
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 0)

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc(DOCTYPE, doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

    # ------------------------------------------------------------------ platform

    def test_change_log_enabled(self):
        """Журнал змін (IBAN) увімкнено для Bank Account, наявні записи збережено."""
        from beeone_app.company.platform import CHANGE_LOG

        self.assertIn(DOCTYPE, CHANGE_LOG)
        self.assertIn("Organization", CHANGE_LOG)

    def test_desk_item(self):
        """Bank Account у підрозділі «Каси, банківські рахунки, валюти» розділу «Компанія»."""
        from beeone_app.company.platform import DESK

        found = False
        for item in DESK["company"]:
            if item == DOCTYPE:
                self.fail("Bank Account must be placed in the subsection, not directly in the section")
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == DOCTYPE:
                found = (item.get("subsection") or item.get("group")) == SUBSECTION
        self.assertTrue(found, f"Bank Account must be in DESK['Компанія'] subsection '{SUBSECTION}'")

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Касир"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        mine = [i for i in items if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Bank Account is not visible to a user with read permission")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

    # ------------------------------------------------------------------ factory

    def test_make_iban_valid(self):
        """make_iban('300001', 1): 29 символів, UA, символи 5–10 = МФО, проходить перевірку FND-009."""
        make_iban = self._factory("make_iban")
        from beeone_app.core.localization import validate_iban

        iban = make_iban("300001", 1)
        self.assertEqual(len(iban), 29)
        self.assertTrue(iban.startswith("UA"))
        self.assertTrue(iban[2:].isdigit())
        self.assertEqual(iban[4:10], "300001")
        self.assertEqual(validate_iban(iban), iban)
        self.assertNotEqual(iban, make_iban("300001", 2))
        self.assertEqual(iban, make_iban("300001", 1))
        validate_iban(make_iban("320478", 987654))

    def test_make_bank_account(self):
        """Фабрика створює рахунок організації в UAH з дійсним IBAN; title == «{iban}, {банк}»; повторні виклики працюють."""
        self._installed()
        from beeone_app.core.localization import validate_iban

        doc = self._make_bank_account()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.owner_type, "organization")
        self.assertTrue(frappe.db.exists("Organization", doc.owner))
        self.assertEqual(doc.currency, "UAH")
        self.assertEqual(validate_iban(doc.iban), doc.iban)
        self.assertEqual(doc.iban[4:10], frappe.db.get_value("Bank", doc.bank, "mfo"))
        bank_title = frappe.db.get_value("Bank", doc.bank, "title")
        self.assertEqual(doc.title, f"{doc.iban}, {bank_title}")

        second = self._make_bank_account()
        self.assertNotEqual(second.iban, doc.iban)
        self.assertNotEqual(second.name, doc.name)

        title = "Мій рахунок"
        custom = self._make_bank_account(title=title)
        self.assertEqual(custom.title, title)

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Bank Account') = «Банківський рахунок»; мітка iban = «Номер рахунку (IBAN)»; усі мітки й варіанти перекладені."""
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            mapping = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

        self.assertEqual(mapping.get(DOCTYPE), "Банківський рахунок")
        self.assertEqual(mapping.get(self._fields()["iban"].get("label")), "Номер рахунку (IBAN)")
        self.assertEqual(mapping.get(self._fields()["is_closed"].get("label")), "Рахунок закрито")
        self.assertEqual(mapping.get(self._fields()["closing_date"].get("label")), "Дата закриття")
        self.assertEqual(
            mapping.get(self._fields()["payment_purpose_default"].get("label")), "Призначення за замовчуванням"
        )
        self.assertEqual(mapping.get(self._fields()["payment_limit"].get("label")), "Ліміт платежу")
        self.assertEqual(mapping.get("organization"), "Організація")
        self.assertEqual(mapping.get("counterparty"), "Контрагент")

        for fieldname, field in self._fields().items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="company"), "Банківський рахунок")
            self.assertEqual(
                frappe._(self._fields()["iban"].get("label"), context="company"), "Номер рахунку (IBAN)"
            )
            self.assertEqual(frappe._("organization", context="company"), "Організація")
            self.assertEqual(frappe._("counterparty", context="company"), "Контрагент")
        finally:
            if previous:
                frappe.local.lang = previous
