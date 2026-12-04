# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-011: Номенклатура — структура: DocType Item.

Source of truth: docs/номенклатура/номенклатура.md
Sections:
- «Структура»: ієрархія груп і елементів (is_group, parent_item); код Рядок(11), унікальний,
  автоматичний послідовний; найменування Рядок(100) обов'язкове, унікальність не вимагається;
  подання в посиланнях — item_name; пошук за кодом, найменуванням, повним найменуванням, артикулом.
- «Поля»: is_group, parent_item, item_code, item_name, full_name Рядок(1024), sku Рядок(25),
  item_type (перерахування, обов'язкове для елемента), category, stock_uom (обов'язкове для елемента),
  vat_rate (обов'язкове для елемента), service_code, weight, standard_duration_hours, min_stock,
  order_multiple, replenishment_method, write_off_method, use_variants, use_batches,
  use_serial_numbers, description, image, comment, disabled.
- «Права»: Керівник — повні; Менеджер з продажу, Закупівельник — читання, створення, зміна;
  Комірник — читання, створення, решта реквізитів лише читання; Касир, Бухгалтер — читання.

Defect notice:
Task spec tasks/номенклатура/NOM-011-номенклатура-довідник-структура.md contradicts docs/номенклатура/номенклатура.md:
1. Field identifiers: spec asks code/title/article/base_uom/deletion_mark/use_serials; docs «Поля» define
   item_code/item_name/sku/stock_uom/disabled/use_serial_numbers.
2. Spec omits hierarchy (is_group, parent_item) that docs «Структура» require.
3. Spec says item_type options "inventory, service, work, bundle"; docs enumeration (NOM-001, enums.py)
   is stock, service, work, operation, bundle.
4. Spec says full_name Text, article Data(30), code Data(9); docs: Рядок(1024), Рядок(25), Рядок(11).
5. Spec says "повні права для комірника, менеджера з закупівель, керівника; читання для решти";
   docs «Права»: Комірник створює, але решта реквізитів лише читання; Менеджер з продажу також пише;
   Касир і Бухгалтер лише читають.
These tests enforce the docs and include negative assertions against the defective spec identifiers.
Links to DocTypes absent in main (UKTZED, exemption signs, BOM) are intentionally not asserted.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DEFECTIVE_FIELDS = ("code", "title", "article", "base_uom", "deletion_mark", "use_serials")


class TestNom011ItemStructure(HiveFirmTestCase):
    """Contract tests for DocType Item according to docs/номенклатура/номенклатура.md."""

    module = "Products"

    # ---------- helpers ----------

    def _json_path(self) -> Path:
        return Path(__file__).resolve().parents[2] / "products" / "doctype" / "item" / "item.json"

    def _doctype_json(self) -> dict:
        path = self._json_path()
        self.assertTrue(path.is_file(), f"DocType 'Item' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item"):
            self.fail("DocType 'Item' is not installed in the database")

    def _require_controller_class(self):
        try:
            mod = importlib.import_module("beeone_app.products.doctype.item.item")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Item controller module is missing: {exc}")
        cls = getattr(mod, "Item", None)
        self.assertIsNotNone(cls, "Class Item not found in beeone_app.products.doctype.item.item")
        return cls

    def _factory(self):
        try:
            from beeone_app.tests.factories.products import make_item
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item is missing: {exc}")
        return make_item

    def _load_uk_translations(self) -> dict:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _new_item_values(self, **extra) -> dict:
        from beeone_app.tests.factories.products import make_uom, make_vat_rate

        values = {
            "doctype": "Item",
            "item_name": f"Товар {make_tag()}",
            "item_type": "stock",
            "stock_uom": make_uom().name,
            "vat_rate": make_vat_rate().name,
        }
        values.update(extra)
        return values

    # ---------- schema ----------

    def test_item_fields_exist(self):
        """DocType Item має поля з документації та не містить хибних ідентифікаторів зі специфікації задачі."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Item")
        self.assertEqual(str(data.get("module")).strip().lower(), "products")
        self.assertFalse(bool(data.get("is_submittable")))
        fields = self._fields()

        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»; use the documented identifier")

        expected = [
            "is_group", "parent_item", "item_code", "item_name", "full_name", "sku", "item_type",
            "category", "stock_uom", "vat_rate", "service_code", "weight", "standard_duration_hours",
            "min_stock", "order_multiple", "replenishment_method", "write_off_method", "use_variants",
            "use_batches", "use_serial_numbers", "description", "image", "comment", "disabled",
        ]
        for name in expected:
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, довжини та посилання полів відповідають таблиці «Поля»."""
        f = self._fields()

        self.assertEqual(f["is_group"]["fieldtype"], "Check")
        self.assertEqual(f["parent_item"]["fieldtype"], "Link")
        self.assertEqual(f["parent_item"]["options"], "Item")

        self.assertEqual(f["item_code"]["fieldtype"], "Data")
        self.assertEqual(int(f["item_code"]["length"]), 11)
        self.assertTrue(bool(f["item_code"].get("unique")))

        self.assertEqual(f["item_name"]["fieldtype"], "Data")
        self.assertEqual(int(f["item_name"]["length"]), 100)
        self.assertTrue(bool(f["item_name"].get("reqd")))
        self.assertFalse(bool(f["item_name"].get("unique")), "item_name uniqueness is not required by docs")

        self.assertIn(f["full_name"]["fieldtype"], ("Data", "Small Text", "Text"))
        if f["full_name"]["fieldtype"] == "Data":
            self.assertEqual(int(f["full_name"]["length"]), 1024)

        self.assertEqual(f["sku"]["fieldtype"], "Data")
        self.assertEqual(int(f["sku"]["length"]), 25)
        self.assertFalse(bool(f["sku"].get("unique")), "sku uniqueness is a warning only per docs")

        self.assertEqual(f["item_type"]["fieldtype"], "Select")
        self.assertEqual(
            [o for o in f["item_type"]["options"].split("\n") if o],
            ["stock", "service", "work", "operation", "bundle"],
            "item_type options must equal beeone_app.products.enums item_type identifiers",
        )

        self.assertEqual(f["category"]["fieldtype"], "Link")
        self.assertEqual(f["category"]["options"], "Item Category")
        self.assertEqual(f["stock_uom"]["fieldtype"], "Link")
        self.assertEqual(f["stock_uom"]["options"], "UOM")
        self.assertEqual(f["vat_rate"]["fieldtype"], "Link")
        self.assertEqual(f["vat_rate"]["options"], "VAT Rate")

        self.assertEqual(f["service_code"]["fieldtype"], "Data")
        self.assertEqual(int(f["service_code"]["length"]), 15)
        for name, precision in (("weight", 3), ("min_stock", 3), ("order_multiple", 3), ("standard_duration_hours", 2)):
            self.assertIn(f[name]["fieldtype"], ("Float", "Decimal"), name)
            self.assertEqual(int(f[name].get("precision") or 0), precision, f"{name} precision")

        self.assertEqual(f["replenishment_method"]["fieldtype"], "Select")
        self.assertEqual(
            [o for o in f["replenishment_method"]["options"].split("\n") if o],
            ["purchase", "production", "processing"],
        )
        self.assertEqual(f["write_off_method"]["fieldtype"], "Select")
        self.assertEqual(
            [o for o in f["write_off_method"]["options"].split("\n") if o], ["average", "fifo"]
        )

        for name in ("use_variants", "use_batches", "use_serial_numbers", "disabled"):
            self.assertEqual(f[name]["fieldtype"], "Check", name)
        self.assertEqual(f["description"]["fieldtype"], "Text")
        self.assertEqual(f["comment"]["fieldtype"], "Text")
        self.assertEqual(f["image"]["fieldtype"], "Attach Image")

    def test_required_fields_for_element(self):
        """item_name обов'язкове завжди; item_type, stock_uom, vat_rate — для елемента (не для групи)."""
        f = self._fields()
        self.assertTrue(bool(f["item_name"].get("reqd")))
        for name in ("item_type", "stock_uom", "vat_rate"):
            conditional = "is_group" in str(f[name].get("mandatory_depends_on", ""))
            self.assertTrue(
                conditional,
                f"'{name}' is required only for an element: mandatory_depends_on must refer to is_group",
            )
            self.assertFalse(bool(f[name].get("reqd")), f"'{name}' must not be unconditionally required (groups)")

    def test_hierarchy_and_title_settings(self):
        """Ієрархія груп/елементів, title_field та пошук за кодом, найменуванням, повним найменуванням, артикулом."""
        data = self._doctype_json()
        self.assertTrue(bool(data.get("is_tree")), "Item is hierarchical (is_group, parent_item) per docs «Структура»")
        self.assertEqual(data.get("nsm_parent_field"), "parent_item")
        self.assertEqual(data.get("title_field"), "item_name")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        for name in ("item_code", "item_name", "sku"):
            self.assertIn(name, search)

    def test_base_class_and_title(self):
        """Контролер Item наслідує HiveFirmCatalog; подання в посиланнях — item_name."""
        cls = self._require_controller_class()
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})
        doc = frappe.get_doc({"doctype": "Item", "item_name": "Тестовий товар"})
        self.assertEqual(doc.get_title(), "Тестовий товар")

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в item.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._doctype_json().get("permissions", []) if p.get("role")}
        for role in ("Керівник", "Менеджер з продажу", "Закупівельник", "Комірник"):
            self.assertIn(role, perms, role)
            for right in ("read", "create", "write"):
                self.assertTrue(bool(perms[role].get(right)), f"{role} must have {right}")
        for role in ("Касир", "Бухгалтер"):
            if role in perms:
                self.assertTrue(bool(perms[role].get("read")))
                self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
                self.assertFalse(bool(perms[role].get("create")), f"{role} must not create")
        allowed_writers = {
            "Керівник", "Менеджер з продажу", "Закупівельник", "Комірник",
            "System Manager", "Адміністратор",
        }
        for role, p in perms.items():
            if p.get("write") or p.get("create"):
                self.assertIn(role, allowed_writers, f"Role '{role}' must not have write/create per docs «Права»")

    def test_role_actions_runtime(self):
        """Реальні дії під ролями: хто створює/змінює, а хто лише читає."""
        self._require_doctype()
        existing = frappe.get_doc(self._new_item_values()).insert(ignore_permissions=True)

        for role in ("Керівник", "Менеджер з продажу", "Закупівельник", "Комірник"):
            with self.as_user([role]):
                created = frappe.get_doc(self._new_item_values(item_name=f"{role} {make_tag()}")).insert()
                self.assertTrue(bool(created.name), role)

        for role in ("Керівник", "Менеджер з продажу", "Закупівельник"):
            with self.as_user([role]):
                doc = frappe.get_doc("Item", existing.name)
                doc.comment = f"changed by {role}"
                doc.save()
                self.assertEqual(frappe.get_doc("Item", existing.name).comment, f"changed by {role}")

        for role in ("Касир", "Бухгалтер"):
            with self.as_user([role]):
                doc = frappe.get_doc("Item", existing.name)
                self.assertEqual(doc.name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._new_item_values(item_name=f"{role} {make_tag()}")).insert()
                with self.assertRaises(frappe.PermissionError):
                    doc.comment = "x"
                    doc.save()

        # Комірник: решта реквізитів лише читання (ставка ПДВ, найменування).
        with self.as_user(["Комірник"]):
            doc = frappe.get_doc("Item", existing.name)
            self.assertEqual(doc.name, existing.name)
            doc.item_name = f"Змінено {make_tag()}"
            with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                doc.save()

    # ---------- behaviour ----------

    def test_title_and_uom_required(self):
        """Створення елемента без найменування або одиниці виміру викликає помилку."""
        self._require_doctype()
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(self._new_item_values(item_name="")).insert(ignore_permissions=True)
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(self._new_item_values(stock_uom=None)).insert(ignore_permissions=True)

    def test_code_is_assigned_sequentially(self):
        """item_code: 11 цифр, унікальний, присвоюється автоматично при першому записі."""
        make_item = self._factory()
        first = make_item()
        second = make_item()
        for doc in (first, second):
            self.assertEqual(len(doc.item_code), 11, doc.item_code)
            self.assertTrue(doc.item_code.isdigit(), doc.item_code)
        self.assertNotEqual(first.item_code, second.item_code)
        self.assertLess(int(first.item_code), int(second.item_code))

    def test_duplicate_name_is_allowed(self):
        """Унікальність найменування не вимагається (docs «Структура»)."""
        make_item = self._factory()
        name = f"Дубль {make_tag()}"
        a = make_item(item_name=name)
        b = make_item(item_name=name)
        self.assertNotEqual(a.name, b.name)

    def test_full_name_defaults_to_item_name(self):
        """Порожнє повне найменування дорівнює найменуванню; довге повне найменування (1024) зберігається."""
        make_item = self._factory()
        doc = make_item(item_name=f"Назва {make_tag()}", full_name=None)
        self.assertEqual(doc.full_name, doc.item_name)
        long_text = "я" * 1024
        doc = make_item(full_name=long_text)
        self.assertEqual(frappe.db.get_value("Item", doc.name, "full_name"), long_text)

    def test_defaults(self):
        """Група за замовчуванням ні, ознаки обліку та позначка на видалення вимкнені."""
        doc = self._factory()()
        for name in ("is_group", "use_variants", "use_batches", "use_serial_numbers", "disabled"):
            self.assertEqual(int(doc.get(name) or 0), 0, name)
        self.assertEqual(doc.item_type, "stock")

    def test_group_needs_no_element_attributes(self):
        """Група створюється лише з кодом, найменуванням; без типу, одиниці, ставки ПДВ."""
        self._require_doctype()
        group = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}
        ).insert(ignore_permissions=True)
        self.assertEqual(len(group.item_code), 11)
        self.assertFalse(group.stock_uom)
        self.assertFalse(group.vat_rate)

    def test_parent_must_be_group(self):
        """Батько — група; елемент не може бути батьком: «Батьківський елемент „{б}“ не є групою»."""
        make_item = self._factory()
        plain = make_item()
        with self.assertRaises(frappe.ValidationError):
            make_item(parent_item=plain.name)

        group = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}
        ).insert(ignore_permissions=True)
        child = make_item(parent_item=group.name)
        self.assertEqual(child.parent_item, group.name)

    def test_group_cannot_contain_itself(self):
        """Група не може входити сама в себе або у свою підгрупу."""
        self._require_doctype()
        root = frappe.get_doc({"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}).insert(
            ignore_permissions=True
        )
        sub = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Підгрупа {make_tag()}", "is_group": 1, "parent_item": root.name}
        ).insert(ignore_permissions=True)
        root.parent_item = sub.name
        with self.assertRaises(frappe.ValidationError):
            root.save(ignore_permissions=True)
        root.reload()
        root.parent_item = root.name
        with self.assertRaises(frappe.ValidationError):
            root.save(ignore_permissions=True)

    def test_is_group_cannot_change_after_save(self):
        """«Ознаку групи не можна змінити після запису»."""
        doc = self._factory()()
        doc.is_group = 1
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

    def test_service_code_only_for_service_or_work(self):
        """service_code (ДКПП) допустимий лише для типів «Послуга»/«Робота»."""
        make_item = self._factory()
        with self.assertRaises(frappe.ValidationError):
            make_item(item_type="stock", service_code="62.01.11")
        doc = make_item(item_type="service", service_code="62.01.11")
        self.assertEqual(doc.service_code, "62.01.11")
        with self.assertRaises(frappe.ValidationError):
            make_item(item_type="service", service_code="bad-code")

    def test_batches_and_serials_only_for_stock(self):
        """use_batches та use_serial_numbers лише для типу «Запас»; use_variants не для «Набір»."""
        make_item = self._factory()
        ok = make_item(item_type="stock", use_batches=1, use_serial_numbers=1, use_variants=1)
        self.assertEqual(int(ok.use_batches), 1)
        with self.assertRaises(frappe.ValidationError):
            make_item(item_type="service", use_batches=1)
        with self.assertRaises(frappe.ValidationError):
            make_item(item_type="service", use_serial_numbers=1)
        with self.assertRaises(frappe.ValidationError):
            make_item(item_type="bundle", use_variants=1)

    def test_link_validation_not_bypassed(self):
        """Неіснуючі категорія, одиниця виміру чи ставка ПДВ відхиляються."""
        make_item = self._factory()
        with self.assertRaises(frappe.LinkValidationError):
            make_item(category="NO-SUCH-CATEGORY")
        with self.assertRaises(frappe.LinkValidationError):
            make_item(stock_uom="NO-SUCH-UOM")
        with self.assertRaises(frappe.LinkValidationError):
            make_item(vat_rate="NO-SUCH-VAT")

    def test_factory_make_item(self):
        """Фабрика make_item створює збережену номенклатурну позицію."""
        make_item = self._factory()
        a = make_item()
        b = make_item()
        self.assertEqual(a.doctype, "Item")
        self.assertTrue(frappe.db.exists("Item", a.name))
        self.assertTrue(bool(a.item_name))
        self.assertTrue(bool(a.stock_uom))
        self.assertTrue(bool(a.vat_rate))
        self.assertNotEqual(a.name, b.name)
        self.assertNotEqual(a.item_code, b.item_code)
        override = make_item(item_name="Свій", item_type="service")
        self.assertEqual(override.item_name, "Свій")
        self.assertEqual(override.item_type, "service")

    # ---------- registration and translations ----------

    def test_desk_registration(self):
        """Item зареєстровано в DESK['Номенклатура'], Item Category збережено."""
        from beeone_app.products.platform import DESK

        self.assertIn("Item", DESK.get("inventory", []))
        self.assertIn("Item Category", desk_names(DESK["inventory"]), "existing DESK entries must be preserved")
        self.assertIn("UOM", DESK.get("sales", []))

    def test_translations_uk(self):
        """Назва DocType і підписи всіх полів Item присутні в uk.csv; чинні переклади збережені."""
        translations = self._load_uk_translations()
        self.assertIn("Item", translations)
        for fieldname, field in self._fields().items():
            label = field.get("label")
            self.assertTrue(bool(label), f"Field '{fieldname}' has no label")
            self.assertIn(label, translations, f"Translation for label '{label}' is missing in uk.csv")
        for kept in ("Item Category", "VAT Rate", "stock", "item_type"):
            self.assertIn(kept, translations, f"Existing translation '{kept}' must be preserved")
