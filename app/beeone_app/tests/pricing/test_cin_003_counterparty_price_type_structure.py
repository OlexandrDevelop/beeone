# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-003: DocType Counterparty Price Type.

Source of truth: docs/ціноутворення/види-цін-контрагентів.md (sections «Структура», «Поля»,
«Поведінка полів», «Перевірки при записі», «Права»).

Defect notice: tasks/ціноутворення/CIN-003-види-цін-контрагентів-структура.md lists only
title, counterparty, currency and deletion_mark. The docs additionally define code,
amount_includes_vat, is_default, comment and the flag `disabled` (not `deletion_mark`),
plus write checks and permissions. The docs win: `deletion_mark` is asserted ABSENT.
Also the docs name the roles «Керівник» and «Закупівельник» (`purchaser`); the project
role list (core/desk.py) spells it «Закупівельник».

Deferred (the DocTypes they depend on do not exist yet; no stubs are created):
- ban on changing counterparty / currency / amount_includes_vat when the register
  «Ціни контрагентів» has rows, read-only form state, and the ban on physical deletion;
- block of Counterparty deletion while it has price types (belongs to Counterparty);
- RLS by counterparty access groups; contract link checks; "Облік у валютах" (П11) defaults;
- defaults of currency from the main contract.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Counterparty Price Type"


class TestCin003CounterpartyPriceTypeStructure(HiveFirmTestCase):
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = (self._app_root() / "pricing" / "doctype" / "counterparty_price_type"
                / "counterparty_price_type.json")
        self.assertTrue(path.is_file(), f"DocType '{DOCTYPE}' JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_counterparty_price_type", None)
        self.assertIsNotNone(fn, "make_counterparty_price_type is missing in beeone_app.tests.factories.pricing")
        return fn

    def _currency(self) -> str:
        from beeone_app.tests.factories.company import make_currency

        return make_currency().name

    def _supplier(self, **values):
        from beeone_app.tests.factories.counterparties import make_counterparty

        values.setdefault("is_supplier", 1)
        return make_counterparty(**values)

    def _values(self, **overrides) -> dict:
        values = {"doctype": DOCTYPE, "title": f"Прайс {make_tag()}", "currency": self._currency()}
        if "counterparty" not in overrides:
            values["counterparty"] = self._supplier().name
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    # ---- structure -------------------------------------------------------

    def test_doctype_structure(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertEqual(data.get("title_field"), "title")
        self.assertFalse(data.get("is_tree"), "docs: ієрархії немає")
        self.assertFalse(data.get("is_submittable"))
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("code", search)
        self.assertIn("title", search)

    def test_counterparty_price_type_fields(self):
        fields = self._fields()
        for name in ("code", "title", "counterparty", "currency", "amount_includes_vat",
                     "is_default", "comment", "disabled"):
            self.assertIn(name, fields, f"Missing documented field {name}")
        self.assertNotIn("deletion_mark", fields, "deletion_mark comes from the defective task; docs: disabled")

        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))
        self.assertEqual(fields["title"]["fieldtype"], "Data")
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertTrue(fields["title"].get("reqd"))
        self.assertEqual(fields["counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty"]["options"], "Counterparty")
        self.assertTrue(fields["counterparty"].get("reqd"))
        self.assertEqual(fields["currency"]["fieldtype"], "Link")
        self.assertEqual(fields["currency"]["options"], "Currency")
        self.assertTrue(fields["currency"].get("reqd"))
        for name in ("amount_includes_vat", "is_default", "disabled"):
            self.assertEqual(fields[name]["fieldtype"], "Check", name)
        self.assertEqual(str(fields["disabled"].get("default", "0")), "0")
        self.assertEqual(fields["comment"]["fieldtype"], "Text")

    def test_controller_class(self):
        module = importlib.import_module(
            "beeone_app.pricing.doctype.counterparty_price_type.counterparty_price_type")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.CounterpartyPriceType, HiveFirmCatalog))

    def test_desk_and_translations(self):
        from beeone_app.pricing.platform import DESK

        entries = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, entries)
        for existing in ("Price Type", "Discount Type", "Item Price"):
            self.assertIn(existing, entries, "existing entries must be kept")
        path = self._app_root() / "pricing" / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, "Price Type", "Counterparty", "Currency", "Amount Includes VAT"):
            self.assertIn(key, translations, f"uk.csv lacks {key}")
        self.assertTrue(translations[DOCTYPE].strip())

    # ---- factory ---------------------------------------------------------

    def test_factory_make_cpt(self):
        self._require_doctype()
        doc = self._factory()(title="Прайс Альфа (тест CIN-003)")
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertEqual(doc.title, "Прайс Альфа (тест CIN-003)")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(doc.counterparty)
        self.assertTrue(doc.currency)
        self.assertEqual(frappe.db.get_value("Counterparty", doc.counterparty, "is_supplier"), 1)
        second = self._factory()()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.title, second.title)

    # ---- code ------------------------------------------------------------

    def test_code_is_automatic_unique_and_not_copied(self):
        self._require_doctype()
        first = self._insert()
        second = self._insert()
        for doc in (first, second):
            self.assertTrue(doc.code)
            self.assertLessEqual(len(doc.code), 9)
        self.assertNotEqual(first.code, second.code)
        forced = self._insert(code=first.code)
        self.assertNotEqual(forced.code, first.code)

        copied = frappe.copy_doc(first)
        copied.title = f"{first.title} (копія)"
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, first.code)
        self.assertEqual(copied.is_default, 0)
        self.assertEqual(copied.disabled, 0)
        self.assertEqual(copied.currency, first.currency)

        second.code = first.code
        with self.assertRaises((frappe.ValidationError, frappe.DuplicateEntryError)):
            second.save(ignore_permissions=True)

    # ---- required fields -------------------------------------------------

    def test_required_fields(self):
        self._require_doctype()
        for field, label in (("title", "Найменування"), ("counterparty", "Контрагент"), ("currency", "Валюта")):
            with self.subTest(field=field):
                with self.assertRaises(frappe.ValidationError) as ctx:
                    self._insert(**{field: None})
                self.assertIn(f"Не заповнено поле „{label}“", str(ctx.exception))

    def test_currency_must_exist(self):
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            self._insert(currency=f"ZZ{make_tag()}")

    # ---- title unique within counterparty --------------------------------

    def test_title_unique_within_counterparty_only(self):
        self._require_doctype()
        owner = self._supplier()
        title = f"Прайс {make_tag()}"
        self._insert(counterparty=owner.name, title=title)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(counterparty=owner.name, title=title)
        self.assertIn(f"У контрагента „{owner.name}“ уже є вид цін „{title}“", str(ctx.exception))
        # the same title under another counterparty is allowed
        other = self._insert(counterparty=self._supplier().name, title=title)
        self.assertEqual(other.title, title)

    # ---- supplier flag ---------------------------------------------------

    def test_counterparty_must_be_supplier(self):
        self._require_doctype()
        not_supplier = self._supplier(is_supplier=0)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(counterparty=not_supplier.name)
        self.assertIn(f"Контрагент „{not_supplier.name}“ не є постачальником", str(ctx.exception))
        ok = self._insert(counterparty=self._supplier().name)
        self.assertTrue(ok.name)

    def test_counterparty_must_exist(self):
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            self._insert(counterparty=f"nonexistent-{make_tag()}")

    # ---- amount_includes_vat default from ITN ----------------------------

    def test_amount_includes_vat_default_follows_itn(self):
        self._require_doctype()
        payer = self._supplier(itn=make_tag(10, "0123456789"))
        non_payer = self._supplier(itn="")
        doc = frappe.get_doc(self._values(counterparty=payer.name))
        doc.insert(ignore_permissions=True)
        self.assertEqual(doc.amount_includes_vat, 1, "ІПН заповнений — ціна включає ПДВ")
        doc = frappe.get_doc(self._values(counterparty=non_payer.name))
        doc.insert(ignore_permissions=True)
        self.assertEqual(doc.amount_includes_vat, 0, "ІПН порожній — ціна без ПДВ")

    def test_amount_includes_vat_explicit_value_kept(self):
        self._require_doctype()
        payer = self._supplier(itn=make_tag(10, "0123456789"))
        doc = self._insert(counterparty=payer.name, amount_includes_vat=0)
        self.assertEqual(doc.amount_includes_vat, 0)

    # ---- is_default ------------------------------------------------------

    def test_first_price_type_of_counterparty_is_default(self):
        self._require_doctype()
        owner = self._supplier()
        first = self._insert(counterparty=owner.name)
        second = self._insert(counterparty=owner.name)
        self.assertEqual(first.is_default, 1)
        self.assertEqual(second.is_default, 0)
        # other counterparty has its own default
        self.assertEqual(self._insert(counterparty=self._supplier().name).is_default, 1)

    def test_setting_default_clears_other_defaults_of_same_counterparty(self):
        self._require_doctype()
        owner = self._supplier()
        first = self._insert(counterparty=owner.name)
        second = self._insert(counterparty=owner.name)
        third = self._insert(counterparty=owner.name, is_default=1)
        for doc in (first, second, third):
            doc.reload()
        self.assertEqual((first.is_default, second.is_default, third.is_default), (0, 0, 1))
        second.is_default = 1
        second.save(ignore_permissions=True)  # the server clears, not rejects
        third.reload()
        self.assertEqual(second.is_default, 1)
        self.assertEqual(third.is_default, 0)
        self.assertEqual(
            frappe.db.count(DOCTYPE, {"counterparty": owner.name, "is_default": 1}), 1)

    def test_disabled_not_allowed_on_default_when_others_exist(self):
        self._require_doctype()
        owner = self._supplier()
        main = self._insert(counterparty=owner.name)
        # the only price type may be disabled
        main.disabled = 1
        main.save(ignore_permissions=True)
        main.disabled = 0
        main.save(ignore_permissions=True)
        other = self._insert(counterparty=owner.name)
        main.reload()
        self.assertEqual(main.is_default, 1)
        main.disabled = 1
        with self.assertRaises(frappe.ValidationError) as ctx:
            main.save(ignore_permissions=True)
        self.assertIn("Спочатку призначте інший основний вид цін", str(ctx.exception))
        other.disabled = 1  # a non-default one is free to be disabled
        other.save(ignore_permissions=True)

    # ---- permissions: real actions under each role -----------------------

    def _perm_rows(self) -> dict:
        rows = {}
        for row in self._doctype_json().get("permissions", []):
            rows.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        return rows

    def test_permission_matrix_json(self):
        rows = self._perm_rows()
        for role in ("Керівник", "Закупівельник"):
            self.assertTrue(rows[role].get("read") and rows[role].get("create") and rows[role].get("write"), role)
        for role in ("Менеджер з продажу", "Комірник", "Касир", "Бухгалтер-обліковець"):
            self.assertNotIn(role, rows, f"{role}: за docs прав немає (закупівельні ціни — комерційна таємниця)")
        for role, row in rows.items():
            self.assertFalse(row.get("delete"), f"{role}: physical delete goes through the platform check")

    def test_role_actions_runtime(self):
        self._require_doctype()
        existing = self._insert()
        owner = existing.counterparty
        currency = existing.currency

        def new_doc():
            return frappe.get_doc({"doctype": DOCTYPE, "title": f"Роль {make_tag()}",
                                   "counterparty": owner, "currency": currency})

        with self.as_user(["Керівник"]):
            created = new_doc().insert()
            created.comment = "керівник"
            created.save()
            created.is_default = 0
            created.disabled = 1
            created.save()
            created.reload()
            self.assertEqual(created.disabled, 1)

        with self.as_user(["Закупівельник"]):
            created = new_doc().insert()
            created.comment = "закупівельник"
            created.save()
            created.reload()
            self.assertEqual(created.comment, "закупівельник")
            created.disabled = 1  # позначка на видалення — лише Керівник за таблицею прав
            with self.assertRaises(frappe.PermissionError):
                created.save()

        for role in ("Менеджер з продажу", "Комірник", "Касир", "Бухгалтер-обліковець"):
            with self.as_user([role]):
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DOCTYPE, existing.name).check_permission("read")
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_list(DOCTYPE, limit=1)
                with self.assertRaises(frappe.PermissionError):
                    new_doc().insert()
