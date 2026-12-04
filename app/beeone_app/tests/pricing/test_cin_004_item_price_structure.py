# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-004: periodic information register «Item Price» (Ціни номенклатури).

Source of truth: docs/ціноутворення/ціни-номенклатури.md («Структура», «Хто пише», «Контроль»,
«Підсумки та продуктивність»).

Defect notice: tasks/ціноутворення/CIN-004-ціни-номенклатури-структура.md names the dimension `variant`, the
period `price_date` (Date) and the attribute `author`, and omits `registrar` and `conversion_factor`. The docs win
(rule #249158): the documented `item_variant`, `period` (Datetime), `registrar`, `conversion_factor` are asserted
present and the task-only names are asserted ABSENT. The spec also lists a «Права» section that the docs do not
contain; the rights asserted here follow the docs' «Хто пише» (only the registrar document writes) and the readers
of prices named in «Призначення».

Deferred (the objects they depend on do not exist yet; no stubs are created):
- `registrar` as a Link to «Price Setting» and the cascade delete of rows on cancelling the document (CIN-0xx);
- registrar write checks (dynamic price type, group item, variant/UOM ownership, conversion_factor overwrite,
  price >= 0, duplicate key inside one registrar);
- the «price slice» queries and the price-resolution algorithm; COPY bulk writes.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
import re
from decimal import Decimal
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Item Price"
PERM_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Менеджер з продажу", "Закупівельник", "Касир", "Керівник", "Адміністратор"]
WRITE_RIGHTS = ("write", "create", "delete")


class TestCin004ItemPriceStructure(HiveFirmTestCase):
    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "pricing" / "doctype" / "item_price" / "item_price.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_item_price", None)
        self.assertIsNotNone(fn, "make_item_price is missing in beeone_app.tests.factories.pricing")
        return fn

    def _index_columns(self) -> list[list[str]]:
        """Column lists of every index of the table, in index order."""
        if frappe.db.db_type == "postgres":
            rows = frappe.db.sql(
                "SELECT indexdef FROM pg_indexes WHERE tablename = %s", (f"tab{DOCTYPE}",), as_dict=True
            )
            result = []
            for row in rows:
                body = re.search(r"\((.*)\)\s*$", row["indexdef"])
                if body:
                    result.append([c.strip().strip('"').split(" ")[0].strip('"') for c in body.group(1).split(",")])
            return result
        rows = frappe.db.sql(f"SHOW INDEX FROM `tab{DOCTYPE}`", as_dict=True)
        cols: dict = {}
        for row in sorted(rows, key=lambda r: (r["Key_name"], r["Seq_in_index"])):
            cols.setdefault(row["Key_name"], []).append(row["Column_name"])
        return list(cols.values())

    # ------------------------------------------------------------------ structure

    def test_doctype_basics(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertFalse(int(data.get("is_submittable") or 0))
        self.assertFalse(int(data.get("is_tree") or 0))
        self._installed()
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Pricing")
        for field in data.get("fields", []):
            self.assertNotIn(field["fieldtype"], ("Table", "Table MultiSelect"), "docs: табличних частин немає")
        module = importlib.import_module("beeone_app.pricing.doctype.item_price.item_price")
        self.assertTrue(issubclass(module.ItemPrice, frappe.model.document.Document))

    def test_item_price_dimensions(self):
        """Виміри регістра: період, вид цін, номенклатура, характеристика (docs «Структура»)."""
        fields = self._fields()
        for name in ("variant", "price_date", "author"):
            self.assertNotIn(name, fields, f"{name} comes from the defective task, not docs")

        self.assertEqual(fields["period"]["fieldtype"], "Datetime")
        self.assertTrue(fields["period"].get("reqd"))

        self.assertEqual(fields["price_type"]["fieldtype"], "Link")
        self.assertEqual(fields["price_type"]["options"], "Price Type")
        self.assertTrue(fields["price_type"].get("reqd"))

        self.assertEqual(fields["item"]["fieldtype"], "Link")
        self.assertEqual(fields["item"]["options"], "Item")
        self.assertTrue(fields["item"].get("reqd"))

        self.assertEqual(fields["item_variant"]["fieldtype"], "Link")
        self.assertEqual(fields["item_variant"]["options"], "Item Variant")
        self.assertFalse(fields["item_variant"].get("reqd"), "docs: порожня характеристика — «ціна для всіх характеристик»")

        self.assertIn("registrar", fields, "docs: реєстратор регістра")
        self.assertTrue(fields["registrar"].get("read_only"), "the registrar is set by posting, not by hand")
        self.assertFalse(fields["registrar"].get("reqd"), "Price Setting does not exist yet: the row is not blocked by it")

    def test_item_price_resource(self):
        """Ресурси: price Currency(15,2) обов'язкове, uom — одиниця, conversion_factor Float(3)."""
        fields = self._fields()
        self.assertEqual(fields["price"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["price"].get("precision")), "2")
        self.assertTrue(fields["price"].get("reqd"))
        self.assertEqual(fields["uom"]["fieldtype"], "Link")
        self.assertEqual(fields["uom"]["options"], "UOM")
        self.assertFalse(fields["uom"].get("reqd"))
        self.assertEqual(fields["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(str(fields["conversion_factor"].get("precision")), "3")
        self.assertFalse(fields["conversion_factor"].get("reqd"))

    def test_register_is_periodic_information_register(self):
        self._installed()
        self.assertTrue(frappe.db.exists("Register", DOCTYPE), f"Register '{DOCTYPE}' is not registered")
        reg = frappe.get_doc("Register", DOCTYPE)
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "period")
        self.assertEqual(reg.registrar_field, "registrar", "docs: підпорядкування реєстратору — так")
        self.assertIn(reg.totals, (None, False, "", "None"), "docs: підсумки не потрібні")

        by_name = {f.fieldname: f for f in reg.fields}
        for name in ("price_type", "item", "item_variant"):
            self.assertEqual(by_name[name].role, "Dimension", name)
            self.assertFalse(bool(by_name[name].restrict_rows), f"{name}: обмеження прав за виміром — ні")
        for name in ("price", "uom", "conversion_factor"):
            self.assertEqual(by_name[name].role, "Resource", name)

    def test_register_indexes(self):
        """Індекси docs: (price_type,item,item_variant,period), (item,period), (registrar)."""
        self._installed()
        indexes = self._index_columns()
        for expected in (["price_type", "item", "item_variant", "period"], ["item", "period"], ["registrar"]):
            self.assertTrue(
                any(cols[: len(expected)] == expected for cols in indexes),
                f"No index starting with {expected}: {indexes}",
            )

    # ------------------------------------------------------------------ factory and stored values

    def test_factory_make_price(self):
        """Фабрика записує діючу ціну номенклатури."""
        self._installed()
        make = self._factory()
        doc = make()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        self.assertTrue(frappe.db.exists("Price Type", doc.price_type))
        self.assertFalse(doc.item_variant, "default: ціна для всіх характеристик")
        self.assertGreater(Decimal(str(doc.price)), 0)
        self.assertTrue(doc.period)

        second = make()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.item, second.item)

        custom = make(item=doc.item, price_type=doc.price_type, price=12.5, period="2026-03-01 10:15:30")
        self.assertEqual((custom.item, custom.price_type), (doc.item, doc.price_type))
        self.assertEqual(Decimal(str(frappe.db.get_value(DOCTYPE, custom.name, "price"))), Decimal("12.50"))
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, custom.name, "period"))[:19], "2026-03-01 10:15:30")

    def test_price_stores_amount_with_two_decimals(self):
        self._installed()
        row = self._factory()(price=1234.567)
        self.assertEqual(Decimal(str(frappe.db.get_value(DOCTYPE, row.name, "price"))), Decimal("1234.57"))

    def test_variant_and_uom_are_kept(self):
        from beeone_app.tests.factories.products import make_item, make_item_variant, make_uom

        self._installed()
        item = make_item(use_variants=1)
        variant = make_item_variant(item=item.name)
        uom = make_uom()
        row = self._factory()(item=item.name, item_variant=variant.name, uom=uom.name, conversion_factor=12)
        stored = frappe.db.get_value(DOCTYPE, row.name, ["item_variant", "uom", "conversion_factor"], as_dict=True)
        self.assertEqual((stored.item_variant, stored.uom), (variant.name, uom.name))
        self.assertAlmostEqual(float(stored.conversion_factor), 12.0, places=3)

    def test_mandatory_fields_enforced(self):
        self._installed()
        base = self._factory()()
        for missing in ("item", "price_type", "price"):
            values = {"doctype": DOCTYPE, "item": base.item, "price_type": base.price_type, "price": 1,
                      "period": "2026-01-01 00:00:00"}
            values.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(frappe.MandatoryError):
                    frappe.get_doc(values).insert(ignore_permissions=True)

    def test_link_targets_must_exist(self):
        self._installed()
        base = self._factory()()
        values = {"doctype": DOCTYPE, "item": base.item, "price_type": base.price_type, "price": 1,
                  "period": "2026-01-01 00:00:00"}
        for field in ("item", "price_type", "item_variant", "uom"):
            with self.subTest(field=field):
                with self.assertRaises(frappe.LinkValidationError):
                    frappe.get_doc({**values, field: "Немає такого значення"}).insert(ignore_permissions=True)

    # ------------------------------------------------------------------ permissions: real actions per role

    def test_permission_matrix_json(self):
        rows = {}
        for row in self._doctype_json().get("permissions", []):
            rows.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        for role in READ_ROLES:
            self.assertTrue(rows.get(role, {}).get("read"), f"{role} reads prices")
        for role, row in rows.items():
            for right in WRITE_RIGHTS:
                self.assertFalse(row.get(right), f"{role}: {right} — рядки пише лише документ-реєстратор")

    def test_read_roles_can_read_rows(self):
        self._installed()
        row = self._factory()()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, row.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": row.name}, pluck="name"), [row.name])

    def test_user_without_read_role_cannot_read(self):
        self._installed()
        row = self._factory()()
        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=row.name))
            with self.assertRaises(PERM_ERRORS):
                frappe.get_list(DOCTYPE, filters={"name": row.name}, pluck="name")

    def test_nobody_writes_rows_by_hand(self):
        """docs: прямий запис у регістр заборонений; навіть керівник/адміністратор не пишуть вручну."""
        self._installed()
        row = self._factory()()
        values = {"doctype": DOCTYPE, "item": row.item, "price_type": row.price_type, "price": 5,
                  "period": "2026-02-01 00:00:00"}
        for role in ("Керівник", "Адміністратор", "Менеджер з продажу", "Бухгалтер-обліковець"):
            with self.subTest(role=role), self.as_user([role]):
                for right in WRITE_RIGHTS:
                    self.assertFalse(frappe.has_permission(DOCTYPE, right), f"{role} must not have {right}")
                with self.assertRaises(PERM_ERRORS):
                    frappe.get_doc(values).insert()
                changed = frappe.get_doc(DOCTYPE, row.name)
                changed.price = 999
                with self.assertRaises(PERM_ERRORS):
                    changed.save()
                with self.assertRaises(PERM_ERRORS):
                    frappe.delete_doc(DOCTYPE, row.name)
        self.assertEqual(Decimal(str(frappe.db.get_value(DOCTYPE, row.name, "price"))), Decimal(str(row.price)))

    def test_permission_hooks_registered_in_hooks_py(self):
        """Per-doctype permission logic is wired only through hooks.py."""
        from beeone_app import hooks

        self.assertIn(DOCTYPE, hooks.has_permission)
        target = hooks.has_permission[DOCTYPE]
        module_path, _, function = target.rpartition(".")
        self.assertTrue(callable(getattr(importlib.import_module(module_path), function)))

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.pricing.platform import DESK

        flat = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, flat)
        for kept in ("Discount Type", "Price Type", "Discount Card Type", "Discount Card", "Automatic Discount"):
            self.assertIn(kept, flat, "existing entries must be kept")

    def test_uk_translations(self):
        from frappe.translate import get_all_translations

        translations = get_all_translations("uk")
        labels = {DOCTYPE} | {f["label"] for f in self._doctype_json()["fields"] if f.get("label")}
        for label in sorted(labels):
            self.assertTrue(str(translations.get(label, "")).strip(), f"No uk translation for «{label}»")
        csv_path = self._app_root() / "pricing" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            mapping = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        self.assertEqual(mapping.get(DOCTYPE), "Ціни номенклатури")
