# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-005: periodic information register «Counterparty Item Price» (Ціни номенклатури контрагентів).

Source of truth: docs/ціноутворення/ціни-контрагентів.md («Структура», «Хто пише», «Контроль»,
«Підсумки та продуктивність»).

Defect notice: tasks/ціноутворення/CIN-005-ціни-контрагентів-структура.md lists only two dimensions, the resource
`price` and the attribute `price_date`. The docs win (rule #249158): the documented `period` (Datetime), `registrar`,
`counterparty` (dimension with restrict_rows), `item_variant`, resources `uom` and `conversion_factor`, and the
attribute `supplier_sku` (Data 100) are asserted present, and the task-only `price_date` is asserted ABSENT.
The spec's «Права» are absent from the docs; the rights follow «Хто пише» (only the registrar document writes).

Deferred (the objects they depend on do not exist yet; no stubs are created):
- `registrar` as a Link to «Price Setting» / «Purchase Invoice» and cascade delete on cancelling the document;
- registrar write checks (price type owned by the counterparty, price >= 0, duplicate key, deleted price type);
- price-slice queries and COPY bulk writes.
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

DOCTYPE = "Counterparty Item Price"
PERM_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Закупівельник", "Керівник", "Адміністратор"]
WRITE_RIGHTS = ("write", "create", "delete")


class TestCin005CounterpartyItemPriceStructure(HiveFirmTestCase):
    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "pricing" / "doctype" / "counterparty_item_price" / "counterparty_item_price.json"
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
        fn = getattr(module, "make_counterparty_item_price", None)
        self.assertIsNotNone(fn, "make_counterparty_item_price is missing in beeone_app.tests.factories.pricing")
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
        self._installed()
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Pricing")
        for field in data.get("fields", []):
            self.assertNotIn(field["fieldtype"], ("Table", "Table MultiSelect"), "docs: табличних частин немає")
        module = importlib.import_module(
            "beeone_app.pricing.doctype.counterparty_item_price.counterparty_item_price"
        )
        self.assertTrue(issubclass(module.CounterpartyItemPrice, frappe.model.document.Document))

    def test_counterparty_price_fields(self):
        """Виміри: вид цін контрагента, товар, контрагент, характеристика; ресурс ціни (docs «Структура»)."""
        fields = self._fields()
        self.assertNotIn("price_date", fields, "price_date comes from the defective task, not docs")

        self.assertEqual(fields["period"]["fieldtype"], "Datetime")
        self.assertTrue(fields["period"].get("reqd"))

        self.assertEqual(fields["counterparty_price_type"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty_price_type"]["options"], "Counterparty Price Type")
        self.assertTrue(fields["counterparty_price_type"].get("reqd"))

        self.assertEqual(fields["item"]["fieldtype"], "Link")
        self.assertEqual(fields["item"]["options"], "Item")
        self.assertTrue(fields["item"].get("reqd"))

        self.assertEqual(fields["counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty"]["options"], "Counterparty")

        self.assertEqual(fields["item_variant"]["fieldtype"], "Link")
        self.assertEqual(fields["item_variant"]["options"], "Item Variant")
        self.assertFalse(fields["item_variant"].get("reqd"))

        self.assertEqual(fields["price"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["price"].get("precision")), "2")
        self.assertTrue(fields["price"].get("reqd"))
        self.assertEqual(fields["uom"]["fieldtype"], "Link")
        self.assertEqual(fields["uom"]["options"], "UOM")
        self.assertEqual(fields["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(str(fields["conversion_factor"].get("precision")), "3")

        self.assertEqual(fields["supplier_sku"]["fieldtype"], "Data")
        self.assertEqual(int(fields["supplier_sku"].get("length") or 140), 100)
        self.assertFalse(fields["supplier_sku"].get("reqd"))

        self.assertIn("registrar", fields)
        self.assertTrue(fields["registrar"].get("read_only"))
        self.assertFalse(fields["registrar"].get("reqd"), "registrar documents do not exist yet")

    def test_register_is_periodic_information_register(self):
        self._installed()
        self.assertTrue(frappe.db.exists("Register", DOCTYPE), f"Register '{DOCTYPE}' is not registered")
        reg = frappe.get_doc("Register", DOCTYPE)
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "period")
        self.assertEqual(reg.registrar_field, "registrar")
        self.assertIn(reg.totals, (None, False, "", "None"), "docs: підсумки не потрібні")

        by_name = {f.fieldname: f for f in reg.fields}
        for name in ("counterparty", "counterparty_price_type", "item", "item_variant"):
            self.assertEqual(by_name[name].role, "Dimension", name)
        self.assertTrue(bool(by_name["counterparty"].restrict_rows), "docs: обмеження прав за виміром counterparty — так")
        for name in ("counterparty_price_type", "item", "item_variant"):
            self.assertFalse(bool(by_name[name].restrict_rows), name)
        for name in ("price", "uom", "conversion_factor"):
            self.assertEqual(by_name[name].role, "Resource", name)

    def test_register_indexes(self):
        """Індекси docs: (cpt,item,item_variant,period), (counterparty,item), (registrar)."""
        self._installed()
        indexes = self._index_columns()
        for expected in (
            ["counterparty_price_type", "item", "item_variant", "period"],
            ["counterparty", "item"],
            ["registrar"],
        ):
            self.assertTrue(
                any(cols[: len(expected)] == expected for cols in indexes),
                f"No index starting with {expected}: {indexes}",
            )

    # ------------------------------------------------------------------ factory and stored values

    def test_factory_entry(self):
        """Фабрика записує ціну постачальника."""
        self._installed()
        make = self._factory()
        doc = make()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("Counterparty Price Type", doc.counterparty_price_type))
        owner = frappe.db.get_value("Counterparty Price Type", doc.counterparty_price_type, "counterparty")
        self.assertEqual(doc.counterparty, owner, "counterparty duplicates the owner of the price type")
        self.assertFalse(doc.item_variant)
        self.assertGreater(Decimal(str(doc.price)), 0)
        self.assertTrue(doc.period)

        second = make()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.item, second.item)

        custom = make(
            item=doc.item,
            counterparty_price_type=doc.counterparty_price_type,
            price=12.5,
            period="2026-03-01 10:15:30",
            supplier_sku="SKU-1",
        )
        stored = frappe.db.get_value(DOCTYPE, custom.name, ["price", "period", "supplier_sku"], as_dict=True)
        self.assertEqual(Decimal(str(stored.price)), Decimal("12.50"))
        self.assertEqual(str(stored.period)[:19], "2026-03-01 10:15:30")
        self.assertEqual(stored.supplier_sku, "SKU-1")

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
        for missing in ("item", "counterparty_price_type", "price"):
            values = {"doctype": DOCTYPE, "item": base.item, "counterparty_price_type": base.counterparty_price_type,
                      "price": 1, "period": "2026-01-01 00:00:00"}
            values.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(frappe.MandatoryError):
                    frappe.get_doc(values).insert(ignore_permissions=True)

    def test_link_targets_must_exist(self):
        self._installed()
        base = self._factory()()
        values = {"doctype": DOCTYPE, "item": base.item, "counterparty_price_type": base.counterparty_price_type,
                  "price": 1, "period": "2026-01-01 00:00:00"}
        for field in ("item", "counterparty_price_type", "item_variant", "uom"):
            with self.subTest(field=field):
                with self.assertRaises(frappe.LinkValidationError):
                    frappe.get_doc({**values, field: "Немає такого значення"}).insert(ignore_permissions=True)

    # ------------------------------------------------------------------ permissions: real actions per role

    def test_permission_matrix_json(self):
        rows = {}
        for row in self._doctype_json().get("permissions", []):
            rows.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        for role in READ_ROLES:
            self.assertTrue(rows.get(role, {}).get("read"), f"{role} reads supplier prices")
        for role, row in rows.items():
            for right in WRITE_RIGHTS:
                self.assertFalse(row.get(right), f"{role}: {right} — рядки пише лише документ-реєстратор")

    def test_read_roles_can_read_rows(self):
        self._installed()
        row = self._factory()()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read"))
        with self.as_user(["Адміністратор"]):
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
        """docs: ціни вводяться лише документами; навіть керівник/адміністратор не пишуть вручну."""
        self._installed()
        row = self._factory()()
        values = {"doctype": DOCTYPE, "item": row.item, "counterparty_price_type": row.counterparty_price_type,
                  "price": 5, "period": "2026-02-01 00:00:00"}
        for role in ("Керівник", "Адміністратор", "Закупівельник"):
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
        from beeone_app import hooks

        self.assertIn(DOCTYPE, hooks.has_permission)
        module_path, _, function = hooks.has_permission[DOCTYPE].rpartition(".")
        self.assertTrue(callable(getattr(importlib.import_module(module_path), function)))

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.pricing.platform import DESK

        flat = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, flat)
        for kept in ("Price Type", "Item Price", "Counterparty Price Type", "Automatic Discount"):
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
        self.assertEqual(mapping.get(DOCTYPE), "Ціни контрагентів")
