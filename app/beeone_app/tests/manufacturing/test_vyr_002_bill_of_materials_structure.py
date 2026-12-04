# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for VYR-002: Специфікації — структура: DocType Bill of Materials.

Source of truth: docs/виробництво/специфікації.md
Sections: «Структура», «Поля», «Табличні частини» (Матеріали), «Поведінка полів», «Перевірки при записі», «Права».

Defect notice:
Task spec tasks/виробництво/VYR-002-специфікації-структура.md («Що зробити», пп. 2–3) contradicts the docs:
1. Spec fields product / product_qty / is_default; docs «Поля»: item / qty / state (+ code, item_variant, uom,
   conversion_factor, valid_from, valid_to). The default BOM is `default_bom` on the Item, not a flag here.
2. Spec: title Data(100); docs «Структура»: Рядок(150), унікальне в межах продукції.
3. Spec materials columns idx/item/qty/uom; docs «Табличні частини»: also item_variant, qty_kind, conversion_factor,
   wastage_percent, nested_bom.
4. Spec «Тести» names test_bom_fields_exist and test_factory_make_bom; docs-based equivalents are below.
Team Lead decision: tests follow the docs. Deferred (no tests or stubs):
- ТЧ «Операції» (`operations`): needs the child DocType Bill of Materials Operation, which is outside this task's
  write set (spec lists only bill_of_materials and bill_of_materials_item);
- `Item.default_bom`, `use_item_variants`/`use_multiple_uom` constants, uom ownership checks, cycle checks,
  nested_bom owner checks, «Специфікація містить сама себе», confirmation on closing, deletion of used BOMs,
  approval by the manager only — dependencies or documents do not exist yet;
- algorithms А1–А3 and copy-suffix «(копія)» (UI/client actions).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DEFECTIVE_FIELDS = ("product", "product_qty", "is_default")
ROLES_WRITE = ("Технолог", "Керівник виробництва")
ROLES_READ = ("Закупівельник", "Комірник")


class TestVyr002BillOfMaterialsStructure(HiveFirmTestCase):
    """Contract tests for DocType Bill of Materials according to docs/виробництво/специфікації.md."""

    # ---------- helpers ----------

    def _json(self, name="bill_of_materials") -> dict:
        path = Path(__file__).resolve().parents[2] / "manufacturing" / "doctype" / name / f"{name}.json"
        self.assertTrue(path.is_file(), f"DocType JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, name="bill_of_materials") -> dict:
        return {f["fieldname"]: f for f in self._json(name).get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        for doctype in ("Bill of Materials", "Bill of Materials Item"):
            if not frappe.db.exists("DocType", doctype):
                self.fail(f"DocType '{doctype}' is not installed in the database")

    def _factory(self):
        try:
            from beeone_app.tests.factories.manufacturing import make_bill_of_materials
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_bill_of_materials is missing: {exc}")
        return make_bill_of_materials

    def _item(self, **extra):
        from beeone_app.tests.factories.products import make_item

        return make_item(**extra)

    def _row(self, **extra) -> dict:
        row = {"item": self._item().name, "qty": 2}
        row.update(extra)
        return row

    def _values(self, **extra) -> dict:
        values = {
            "doctype": "Bill of Materials",
            "title": f"Специфікація {make_tag()}",
            "qty": 1,
        }
        if "item" not in extra:
            values["item"] = self._item().name
        if "materials" not in extra:
            values["materials"] = [self._row()]
        values.update(extra)
        return values

    def _insert(self, **extra):
        self._require_doctype()
        return frappe.get_doc(self._values(**extra)).insert(ignore_permissions=True)

    def _assert_invalid(self, fragment, callable_, *args, **kwargs):
        with self.assertRaises(frappe.ValidationError) as ctx:
            callable_(*args, **kwargs)
        self.assertIn(fragment, str(ctx.exception))

    # ---------- schema ----------

    def test_bom_fields_exist(self):
        """Bill of Materials містить поля з docs «Поля» і таблицю матеріалів; хибних полів зі специфікації задачі немає."""
        data = self._json()
        self.assertEqual(data.get("name"), "Bill of Materials")
        self.assertEqual(str(data.get("module")).strip().lower(), "manufacturing")
        self.assertFalse(bool(data.get("is_submittable")))
        self.assertFalse(bool(data.get("is_tree")), "docs «Структура»: ієрархії немає")
        self.assertEqual(data.get("title_field"), "title")
        fields = self._fields()
        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»")
        for name in (
            "code", "title", "item", "item_variant", "qty", "uom", "conversion_factor", "state",
            "valid_from", "valid_to", "comment", "deletion_mark", "materials",
        ):
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, довжини, посилання й обов'язковість полів шапки відповідають таблиці «Поля»."""
        from beeone_app.manufacturing import enums

        f = self._fields()

        self.assertEqual(f["code"]["fieldtype"], "Data")
        self.assertEqual(int(f["code"]["length"]), 9)
        self.assertTrue(bool(f["code"].get("read_only")), "docs «Код»: лише для читання")

        self.assertEqual(f["title"]["fieldtype"], "Data")
        self.assertEqual(int(f["title"]["length"]), 150)
        self.assertTrue(bool(f["title"].get("reqd")))
        self.assertFalse(bool(f["title"].get("unique")), "title унікальний лише в межах продукції")

        self.assertEqual(f["item"]["fieldtype"], "Link")
        self.assertEqual(f["item"]["options"], "Item")
        self.assertTrue(bool(f["item"].get("reqd")))

        self.assertEqual(f["item_variant"]["fieldtype"], "Link")
        self.assertEqual(f["item_variant"]["options"], "Item Variant")
        self.assertFalse(bool(f["item_variant"].get("reqd")), "обов'язковість характеристики — умовна")

        self.assertEqual(f["qty"]["fieldtype"], "Float")
        self.assertEqual(int(f["qty"]["precision"]), 3)
        self.assertTrue(bool(f["qty"].get("reqd")))
        self.assertEqual(float(f["qty"].get("default")), 1.0)

        self.assertEqual(f["uom"]["fieldtype"], "Link")
        self.assertEqual(f["uom"]["options"], "UOM")
        self.assertEqual(f["conversion_factor"]["fieldtype"], "Float")

        self.assertEqual(f["state"]["fieldtype"], "Select")
        self.assertTrue(bool(f["state"].get("reqd")))
        self.assertEqual(f["state"]["options"].split("\n"), enums.ids("bom_state"))

        for name in ("valid_from", "valid_to"):
            self.assertEqual(f[name]["fieldtype"], "Date", name)
            self.assertFalse(bool(f[name].get("reqd")), name)

        self.assertIn(f["comment"]["fieldtype"], ("Text", "Small Text", "Long Text"))
        self.assertEqual(f["deletion_mark"]["fieldtype"], "Check")

        self.assertEqual(f["materials"]["fieldtype"], "Table")
        self.assertEqual(f["materials"]["options"], "Bill of Materials Item")

    def test_materials_child_table_fields(self):
        """ТЧ «Матеріали»: колонки, типи й обов'язковість за docs «Табличні частини»."""
        from beeone_app.manufacturing import enums

        data = self._json("bill_of_materials_item")
        self.assertEqual(data.get("name"), "Bill of Materials Item")
        self.assertTrue(bool(data.get("istable")))
        self.assertEqual(str(data.get("module")).strip().lower(), "manufacturing")
        f = self._fields("bill_of_materials_item")

        self.assertEqual(f["item"]["fieldtype"], "Link")
        self.assertEqual(f["item"]["options"], "Item")
        self.assertTrue(bool(f["item"].get("reqd")))

        self.assertEqual(f["item_variant"]["fieldtype"], "Link")
        self.assertEqual(f["item_variant"]["options"], "Item Variant")

        self.assertEqual(f["qty_kind"]["fieldtype"], "Select")
        self.assertTrue(bool(f["qty_kind"].get("reqd")))
        self.assertEqual(f["qty_kind"]["options"].split("\n"), enums.ids("bom_qty_kind"))

        self.assertEqual(f["qty"]["fieldtype"], "Float")
        self.assertEqual(int(f["qty"]["precision"]), 3)
        self.assertTrue(bool(f["qty"].get("reqd")))

        self.assertEqual(f["uom"]["fieldtype"], "Link")
        self.assertEqual(f["uom"]["options"], "UOM")
        self.assertEqual(f["conversion_factor"]["fieldtype"], "Float")

        self.assertEqual(f["wastage_percent"]["fieldtype"], "Float")
        self.assertEqual(int(f["wastage_percent"]["precision"]), 2)
        self.assertFalse(bool(f["wastage_percent"].get("reqd")))

        self.assertEqual(f["nested_bom"]["fieldtype"], "Link")
        self.assertEqual(f["nested_bom"]["options"], "Bill of Materials")
        self.assertFalse(bool(f["nested_bom"].get("reqd")))

    def test_search_settings(self):
        """Пошук за code і title (docs «Подання в посиланнях»)."""
        search = [s.strip() for s in str(self._json().get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("code", search)
        self.assertIn("title", search)

    def test_base_class(self):
        """Контролер Bill of Materials наслідує HiveFirmCatalog."""
        try:
            mod = importlib.import_module("beeone_app.manufacturing.doctype.bill_of_materials.bill_of_materials")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Bill of Materials controller module is missing: {exc}")
        cls = getattr(mod, "BillOfMaterials", None)
        self.assertIsNotNone(cls, "Class BillOfMaterials not found")
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})

    def test_desk_registration(self):
        """DocType зареєстрований у DESK підсистеми виробництва."""
        from beeone_app.manufacturing.platform import DESK

        self.assertIn("Bill of Materials", desk_names(DESK["manufacturing"]))
        self.assertIn("Operation", desk_names(DESK["manufacturing"]), "існуючу реєстрацію не видаляти")

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в bill_of_materials.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._json().get("permissions", []) if p.get("role")}
        for role in ROLES_WRITE:
            self.assertIn(role, perms, role)
            for right in ("read", "create", "write"):
                self.assertTrue(bool(perms[role].get(right)), f"{role} must have {right}")
        for role in ROLES_READ:
            self.assertIn(role, perms, role)
            self.assertTrue(bool(perms[role].get("read")))
            self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
            self.assertFalse(bool(perms[role].get("create")), f"{role} must not create")
        allowed_writers = set(ROLES_WRITE) | {"System Manager", "Адміністратор"}
        for role, p in perms.items():
            if p.get("write") or p.get("create"):
                self.assertIn(role, allowed_writers, f"Role '{role}' must not write per docs «Права»")

    def test_role_actions_runtime(self):
        """Реальні дії під ролями: хто створює/змінює, хто лише читає, кому доступу немає."""
        existing = self._insert()

        for role in ROLES_WRITE:
            with self.as_user([role]):
                created = frappe.get_doc(self._values()).insert()
                self.assertTrue(bool(created.name), role)
                doc = frappe.get_doc("Bill of Materials", existing.name)
                doc.comment = f"Коментар {role}"
                doc.save()
                self.assertEqual(frappe.get_doc("Bill of Materials", existing.name).comment, f"Коментар {role}")

        for role in ROLES_READ:
            with self.as_user([role]):
                self.assertEqual(frappe.get_doc("Bill of Materials", existing.name).name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._values()).insert()
                doc = frappe.get_doc("Bill of Materials", existing.name)
                doc.comment = "заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Bill of Materials", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values()).insert()

    # ---------- factory ----------

    def test_factory_make_bom(self):
        """Фабрика створює збережену специфікацію з продукцією, кількістю випуску й рядком матеріалів."""
        doc = self._factory()()
        self.assertEqual(doc.doctype, "Bill of Materials")
        self.assertTrue(frappe.db.exists("Bill of Materials", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        self.assertEqual(float(doc.qty), 1.0)
        self.assertEqual(len(doc.materials), 1)

        item = self._item()
        material = self._item()
        custom = self._factory()(
            item=item.name,
            title=f"Своя {make_tag()}",
            qty=5,
            materials=[{"item": material.name, "qty": 3}],
        )
        saved = frappe.get_doc("Bill of Materials", custom.name)
        self.assertEqual(saved.item, item.name)
        self.assertEqual(float(saved.qty), 5.0)
        self.assertEqual(saved.materials[0].item, material.name)
        self.assertEqual(float(saved.materials[0].qty), 3.0)

    def test_factory_is_repeatable(self):
        """Два виклики фабрики не конфліктують (унікальні назви)."""
        factory = self._factory()
        first, second = factory(), factory()
        self.assertNotEqual(first.name, second.name)

    # ---------- behaviour ----------

    def test_defaults(self):
        """Заповнення при створенні: стан «Чернетка», кількість 1, позначка вимкнена."""
        self._require_doctype()
        doc = frappe.new_doc("Bill of Materials")
        self.assertEqual(doc.state, "draft")
        self.assertEqual(float(doc.qty), 1.0)
        self.assertEqual(int(doc.deletion_mark or 0), 0)
        self.assertFalse(doc.get("valid_from"))
        self.assertFalse(doc.get("valid_to"))

    def test_material_defaults(self):
        """Вид кількості матеріалу за замовчуванням — «На одиницю продукції», відходи 0."""
        saved = self._insert()
        row = frappe.get_doc("Bill of Materials", saved.name).materials[0]
        self.assertEqual(row.qty_kind, "per_unit")
        self.assertEqual(float(row.wastage_percent or 0), 0.0)
        self.assertEqual(row.idx, 1)

    def test_material_rows_roundtrip(self):
        """Рядки матеріалів зберігаються з позицією, кількістю, відходами й видом кількості."""
        first, second = self._item(), self._item()
        saved = self._insert(
            materials=[
                {"item": first.name, "qty": 1.5, "wastage_percent": 10.5},
                {"item": second.name, "qty": 4, "qty_kind": "fixed"},
            ]
        )
        rows = frappe.get_doc("Bill of Materials", saved.name).materials
        self.assertEqual([r.idx for r in rows], [1, 2])
        self.assertEqual([r.item for r in rows], [first.name, second.name])
        self.assertEqual(float(rows[0].qty), 1.5)
        self.assertEqual(float(rows[0].wastage_percent), 10.5)
        self.assertEqual(rows[1].qty_kind, "fixed")

    def test_code_assigned_on_first_save(self):
        """Код присвоюється автоматично при першому записі, до 9 символів, унікальний."""
        first, second = self._insert(), self._insert()
        for doc in (first, second):
            code = frappe.db.get_value("Bill of Materials", doc.name, "code")
            self.assertTrue(code, "code must be assigned on first save")
            self.assertLessEqual(len(code), 9)
        self.assertNotEqual(
            frappe.db.get_value("Bill of Materials", first.name, "code"),
            frappe.db.get_value("Bill of Materials", second.name, "code"),
        )

    def test_title_required(self):
        """Порожнє найменування не зберігається."""
        self._require_doctype()
        values = self._values()
        values.pop("title")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Найменування", str(ctx.exception))

    def test_item_required(self):
        """Продукція обов'язкова."""
        self._require_doctype()
        values = self._values()
        values.pop("item")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Продукція", str(ctx.exception))

    def test_title_length_limit(self):
        """Найменування до 150 символів."""
        ok = self._insert(title="я" * 150)
        self.assertEqual(len(frappe.db.get_value("Bill of Materials", ok.name, "title")), 150)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self._insert(title="я" * 151)

    def test_qty_must_be_positive(self):
        """Кількість продукції > 0 з повідомленням з docs."""
        for bad in (0, -1):
            with self.subTest(qty=bad):
                self._assert_invalid("Кількість продукції має бути більшою за нуль", self._insert, qty=bad)

    def test_item_must_be_stock(self):
        """Продукція — номенклатура типу «Запас»."""
        service = self._item(item_type="service")
        self._assert_invalid(
            f"Номенклатура „{service.name}“ не є запасом, специфікацію не можна створити",
            self._insert,
            item=service.name,
        )

    def test_link_validation_not_bypassed(self):
        """Неіснуюча продукція й неіснуючий матеріал відхиляються."""
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            frappe.get_doc(self._values(item="NO-SUCH-ITEM")).insert(ignore_permissions=True)
        with self.assertRaises(frappe.LinkValidationError):
            frappe.get_doc(self._values(materials=[{"item": "NO-SUCH-ITEM", "qty": 1}])).insert(
                ignore_permissions=True
            )

    def test_title_unique_per_item(self):
        """Найменування унікальне в межах продукції, але повторюється в різних продукцій."""
        item = self._item()
        title = f"Специфікація {make_tag()}"
        self._insert(item=item.name, title=title)
        self._assert_invalid(
            f"Специфікація „{title}“ для „{item.name}“ уже існує", self._insert, item=item.name, title=title
        )
        other = self._insert(item=self._item().name, title=title)
        self.assertEqual(other.title, title)

    def test_valid_dates_order(self):
        """valid_to ≥ valid_from; рівні дати дозволені."""
        self._assert_invalid(
            "Кінець строку дії раніше за початок", self._insert, valid_from="2026-06-01", valid_to="2026-05-01"
        )
        same = self._insert(valid_from="2026-06-01", valid_to="2026-06-01")
        self.assertEqual(str(same.valid_to), "2026-06-01")

    def test_material_qty_must_be_positive(self):
        """Кількість матеріалу > 0 з номером рядка."""
        self._assert_invalid(
            "Кількість матеріалу в рядку 1 має бути більшою за нуль",
            self._insert,
            materials=[self._row(qty=0)],
        )

    def test_wastage_percent_range(self):
        """Відсоток відходів 0…100."""
        for bad in (-1, 100.5):
            with self.subTest(wastage=bad):
                self._assert_invalid(
                    "Відсоток відходів у рядку 1 поза діапазоном 0…100",
                    self._insert,
                    materials=[self._row(wastage_percent=bad)],
                )
        for good in (0, 100):
            with self.subTest(wastage=good):
                self._insert(materials=[self._row(wastage_percent=good)])

    def test_active_requires_materials(self):
        """У стані «Діюча» потрібен хоча б один рядок матеріалів; чернетка без рядків дозволена."""
        self._assert_invalid("У специфікації немає матеріалів", self._insert, state="active", materials=[])
        draft = self._insert(state="draft", materials=[])
        self.assertEqual(draft.state, "draft")
        active = self._insert(state="active")
        self.assertEqual(active.state, "active")

    def test_deletion_mark_keeps_record(self):
        """Позначка на видалення зберігається; запис лишається в базі."""
        doc = self._insert()
        doc.deletion_mark = 1
        doc.save(ignore_permissions=True)
        self.assertEqual(int(frappe.db.get_value("Bill of Materials", doc.name, "deletion_mark")), 1)

    # ---------- translations ----------

    def test_translations(self):
        """Назви DocType і нових полів перекладені в manufacturing/translations/uk.csv."""
        csv_path = Path(__file__).resolve().parents[2] / "manufacturing" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        labels = {"Bill of Materials", "Bill of Materials Item"}
        for name in ("bill_of_materials", "bill_of_materials_item"):
            labels |= {f["label"] for f in self._json(name)["fields"] if f.get("label")}
        for source in sorted(labels):
            self.assertIn(source, translations, f"'{source}' must be translated in uk.csv")
            self.assertTrue(translations[source])
