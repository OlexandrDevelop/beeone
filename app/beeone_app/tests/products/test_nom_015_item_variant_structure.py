# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-015: Характеристики номенклатури — структура: DocType Item Variant.

Source of truth: docs/номенклатура/характеристики.md
Sections:
- «Структура»: без ієрархії; власник — рівно одне з item / item_category; код Рядок(11) автоматичний унікальний;
  найменування Рядок(150) унікальне в межах власника; подання в посиланнях — variant_name.
- «Поля» і «Табличні частини»: variant_code, item, item_category, variant_name, description, disabled;
  ТЧ «Значення властивостей» (attributes): attribute, value.
- «Поведінка полів» і «Перевірки при записі»: повідомлення про помилки.
- «Права»: Керівник, Менеджер з продажу, Закупівельник, Комірник — читання, створення, зміна;
  Касир, Бухгалтер — читання; інші — немає.

Defect notice:
Task spec tasks/номенклатура/NOM-015-характеристики-структура.md («Що зробити», пп. 2–3) contradicts the docs:
1. Spec fields item/title/article/comment/deletion_mark; docs «Поля»: variant_code, item, item_category,
   variant_name, description, disabled (+ ТЧ attributes). Docs «Відкриті питання»: власного артикулу немає.
2. Spec title_field = title; docs «Структура»: подання в посиланнях — variant_name.
3. Spec makes item mandatory; docs: item або item_category — рівно одне.
4. Spec has no rights section details; docs «Права» list the exact roles above.
Team Lead decision: tests follow the docs. Deferred (no tests or stubs, dependencies do not exist yet):
- «після першого використання» owner/attribute lock (documents, registers, barcodes);
- ТЧ «Властивості характеристик» категорії: auto-filled rows, «не передбачена категорією», обов'язковість значення;
- type check of value against the attribute kind («не відповідає типу властивості»);
- warning «Характеристика з такими значеннями вже існує»; deletion of a used variant (адміністрування).
"""

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DEFECTIVE_FIELDS = ("title", "article", "comment", "deletion_mark")
ROLES_WRITE = ("Керівник", "Менеджер з продажу", "Закупівельник", "Комірник")
ROLES_READ = ("Касир", "Бухгалтер")


class TestNom015ItemVariantStructure(HiveFirmTestCase):
    """Contract tests for DocType Item Variant according to docs/номенклатура/характеристики.md."""

    module = "Products"

    # ---------- helpers ----------

    def _json_path(self, name="item_variant") -> Path:
        return Path(__file__).resolve().parents[2] / "products" / "doctype" / name / f"{name}.json"

    def _doctype_json(self, name="item_variant") -> dict:
        path = self._json_path(name)
        self.assertTrue(path.is_file(), f"DocType JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item Variant"):
            self.fail("DocType 'Item Variant' is not installed in the database")

    def _factory(self):
        try:
            from beeone_app.tests.factories.products import make_item_variant
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item_variant is missing: {exc}")
        return make_item_variant

    def _load_uk_translations(self) -> dict:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _kind(self):
        from beeone_app.tests.factories.company import make_additional_attribute_kind

        return make_additional_attribute_kind(scope="item_variant")

    def _item(self):
        from beeone_app.tests.factories.products import make_item

        return make_item(use_variants=1)

    def _values(self, **extra) -> dict:
        values = {"doctype": "Item Variant", "variant_name": f"Варіант {make_tag()}"}
        if "item" not in extra and "item_category" not in extra:
            values["item"] = self._item().name
        values.update(extra)
        return {k: v for k, v in values.items() if v is not None}

    def _insert(self, **extra):
        self._require_doctype()
        return frappe.get_doc(self._values(**extra)).insert(ignore_permissions=True)

    def _assert_invalid(self, fragment, callable_, *args, **kwargs):
        with self.assertRaises(frappe.ValidationError) as ctx:
            callable_(*args, **kwargs)
        self.assertIn(fragment, str(ctx.exception))

    # ---------- schema ----------

    def test_item_variant_fields(self):
        """Item Variant містить поля з docs «Поля» і не містить хибних полів зі специфікації задачі."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Item Variant")
        self.assertEqual(str(data.get("module")).strip().lower(), "products")
        self.assertFalse(bool(data.get("is_submittable")))
        self.assertFalse(bool(data.get("is_tree")), "docs «Структура»: ієрархії немає")
        fields = self._fields()
        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»")
        for name in ("variant_code", "item", "item_category", "variant_name", "description", "disabled", "attributes"):
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, довжини, посилання й обов'язковість полів відповідають таблиці «Поля»."""
        f = self._fields()

        self.assertEqual(f["variant_code"]["fieldtype"], "Data")
        self.assertEqual(int(f["variant_code"]["length"]), 11)
        self.assertTrue(bool(f["variant_code"].get("unique")))
        self.assertTrue(bool(f["variant_code"].get("read_only")), "код видимий лише для читання")

        self.assertEqual(f["item"]["fieldtype"], "Link")
        self.assertEqual(f["item"]["options"], "Item")
        self.assertFalse(bool(f["item"].get("reqd")), "item обов'язковий лише за умови порожньої категорії")

        self.assertEqual(f["item_category"]["fieldtype"], "Link")
        self.assertEqual(f["item_category"]["options"], "Item Category")
        self.assertFalse(bool(f["item_category"].get("reqd")))

        self.assertEqual(f["variant_name"]["fieldtype"], "Data")
        self.assertEqual(int(f["variant_name"]["length"]), 150)
        self.assertFalse(bool(f["variant_name"].get("unique")), "variant_name унікальне лише в межах власника")

        self.assertIn(f["description"]["fieldtype"], ("Text", "Small Text", "Long Text"))
        self.assertFalse(bool(f["description"].get("reqd")))
        self.assertEqual(f["disabled"]["fieldtype"], "Check")

        self.assertEqual(f["attributes"]["fieldtype"], "Table")

    def test_attributes_child_table(self):
        """ТЧ «Значення властивостей»: рядок із властивістю (вид додаткового реквізиту) і значенням."""
        child_name = self._fields()["attributes"]["options"]
        self.assertTrue(child_name)
        child = self._doctype_json(frappe.scrub(child_name))
        self.assertTrue(bool(child.get("istable")))
        rows = {f["fieldname"]: f for f in child.get("fields", []) if f.get("fieldname")}
        self.assertIn("attribute", rows)
        self.assertEqual(rows["attribute"]["fieldtype"], "Link")
        self.assertEqual(rows["attribute"]["options"], "Additional Attribute Kind")
        self.assertTrue(bool(rows["attribute"].get("reqd")))
        self.assertIn("value", rows)
        self.assertFalse(bool(rows["value"].get("reqd")), "обов'язковість значення залежить від категорії")

    def test_title_and_search_settings(self):
        """title_field = variant_name; пошук за найменуванням."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "variant_name")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("variant_name", search)

    def test_base_class_and_title(self):
        """Контролер Item Variant наслідує HiveFirmCatalog; подання в посиланнях — variant_name."""
        try:
            mod = importlib.import_module("beeone_app.products.doctype.item_variant.item_variant")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Item Variant controller module is missing: {exc}")
        cls = getattr(mod, "ItemVariant", None)
        self.assertIsNotNone(cls, "Class ItemVariant not found in beeone_app.products.doctype.item_variant.item_variant")
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})
        doc = frappe.get_doc({"doctype": "Item Variant", "variant_name": "Червоний, XL"})
        self.assertEqual(doc.get_title(), "Червоний, XL")

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в item_variant.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._doctype_json().get("permissions", []) if p.get("role")}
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
                doc = frappe.get_doc("Item Variant", existing.name)
                doc.description = f"Опис {role}"
                doc.save()
                self.assertEqual(frappe.get_doc("Item Variant", existing.name).description, f"Опис {role}")
                doc.disabled = 1
                doc.save()
                doc.disabled = 0
                doc.save()

        for role in ROLES_READ:
            with self.as_user([role]):
                self.assertEqual(frappe.get_doc("Item Variant", existing.name).name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._values()).insert()
                doc = frappe.get_doc("Item Variant", existing.name)
                doc.description = "заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Item Variant", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values()).insert()

    # ---------- behaviour ----------

    def test_factory_make_variant(self):
        """Фабрика створює характеристику з власником-номенклатурою; власник і назва передаються."""
        doc = self._factory()()
        self.assertTrue(frappe.db.exists("Item Variant", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        self.assertTrue(doc.variant_name)
        self.assertTrue(frappe.db.get_value("Item", doc.item, "use_variants"))

        item = self._item()
        custom = self._factory()(item=item.name, variant_name=f"Синій {make_tag()}")
        self.assertEqual(custom.item, item.name)
        self.assertTrue(custom.variant_name.startswith("Синій"))

    def test_factory_category_owner(self):
        """Фабрика приймає категорію-власника."""
        from beeone_app.tests.factories.products import make_item_category

        category = make_item_category(use_variants=1)
        doc = self._factory()(item_category=category.name)
        self.assertEqual(doc.item_category, category.name)
        self.assertFalse(doc.get("item"))

    def test_existing_factories_still_work(self):
        """make_item, make_item_uom, make_vat_rate не зламані."""
        from beeone_app.tests.factories.products import make_item, make_item_uom, make_vat_rate

        self.assertTrue(frappe.db.exists("Item", make_item().name))
        self.assertTrue(frappe.db.exists("Item UOM", make_item_uom().name))
        self.assertTrue(frappe.db.exists("VAT Rate", make_vat_rate().name))

    def test_code_is_assigned_and_unique(self):
        """variant_code: 11 символів, присвоюється при першому записі, унікальний у всьому довіднику."""
        a = self._insert()
        b = self._insert()
        for doc in (a, b):
            self.assertEqual(len(doc.variant_code), 11, doc.variant_code)
        self.assertNotEqual(a.variant_code, b.variant_code)

    def test_code_not_copied(self):
        """При копіюванні код порожній, disabled скинуто, решта береться з оригіналу."""
        src = self._insert(description="Опис")
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertFalse(copy.get("variant_code"))
        self.assertEqual(copy.item, src.item)
        self.assertEqual(copy.variant_name, src.variant_name)
        self.assertEqual(copy.description, "Опис")
        self.assertEqual(int(copy.disabled or 0), 0)

    def test_defaults(self):
        """Позначка вимкнена, ТЧ порожня."""
        self._require_doctype()
        doc = frappe.new_doc("Item Variant")
        self.assertEqual(int(doc.disabled or 0), 0)
        self.assertEqual(len(doc.get("attributes") or []), 0)

    def test_exactly_one_owner(self):
        """Власник рівно один: ні item, ні item_category — помилка; обидва — теж."""
        from beeone_app.tests.factories.products import make_item_category

        msg = "Вкажіть одного власника характеристики: номенклатуру або категорію"
        self._require_doctype()
        values = {"doctype": "Item Variant", "variant_name": f"Без власника {make_tag()}"}
        self._assert_invalid(msg, lambda: frappe.get_doc(values).insert(ignore_permissions=True))
        both = self._values(item=self._item().name, item_category=make_item_category(use_variants=1).name)
        self._assert_invalid(msg, lambda: frappe.get_doc(both).insert(ignore_permissions=True))

    def test_category_owner(self):
        """Власник-категорія з use_variants зберігається без номенклатури."""
        from beeone_app.tests.factories.products import make_item_category

        category = make_item_category(use_variants=1)
        doc = self._insert(item_category=category.name)
        self.assertEqual(frappe.db.get_value("Item Variant", doc.name, "item_category"), category.name)
        self.assertFalse(frappe.db.get_value("Item Variant", doc.name, "item"))

    def test_owner_must_use_variants(self):
        """Власник без обліку за характеристиками відхиляється з повідомленням з docs."""
        from beeone_app.tests.factories.products import make_item, make_item_category

        item = make_item(use_variants=0)
        self._assert_invalid(
            f"Для номенклатури „{item.name}“ облік за характеристиками не ведеться",
            self._insert, item=item.name,
        )
        category = make_item_category(use_variants=0)
        self._assert_invalid("облік за характеристиками не ведеться", self._insert, item_category=category.name)

    def test_owner_must_be_element_not_group(self):
        """Власник — елемент, не група."""
        self._require_doctype()
        group = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}
        ).insert(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(self._values(item=group.name)).insert(ignore_permissions=True)

    def test_link_validation_not_bypassed(self):
        """Неіснуючі номенклатура й категорія відхиляються."""
        self._require_doctype()
        for field, bad in (("item", "NO-SUCH-ITEM"), ("item_category", "NO-SUCH-CATEGORY")):
            with self.assertRaises(frappe.LinkValidationError):
                frappe.get_doc(self._values(**{field: bad})).insert(ignore_permissions=True)

    def test_name_required(self):
        """Порожнє найменування без значень властивостей не зберігається."""
        self._require_doctype()
        values = self._values()
        values.pop("variant_name")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Найменування", str(ctx.exception))

    def test_name_length_limit(self):
        """Найменування до 150 символів."""
        ok = self._insert(variant_name="я" * 150)
        self.assertEqual(len(frappe.db.get_value("Item Variant", ok.name, "variant_name")), 150)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self._insert(variant_name="я" * 151)

    def test_unique_name_per_owner(self):
        """variant_name унікальне в межах власника, але повторюється в різних власників."""
        item = self._item()
        name = f"Розмір {make_tag()}"
        self._insert(item=item.name, variant_name=name)
        self._assert_invalid("уже є характеристика", self._insert, item=item.name, variant_name=name)
        other = self._insert(item=self._item().name, variant_name=name)
        self.assertEqual(other.variant_name, name)

    def test_unique_name_ignores_disabled(self):
        """Унікальність найменування перевіряється серед не позначених на видалення."""
        item = self._item()
        name = f"Колір {make_tag()}"
        first = self._insert(item=item.name, variant_name=name)
        first.disabled = 1
        first.save(ignore_permissions=True)
        second = self._insert(item=item.name, variant_name=name)
        self.assertEqual(second.variant_name, name)

    def test_attribute_rows_and_auto_name(self):
        """Порожнє найменування формується зі значень властивостей через «, » у порядку рядків."""
        color, size = self._kind(), self._kind()
        doc = self._insert(
            variant_name=None,
            attributes=[
                {"attribute": color.name, "value": "Червоний"},
                {"attribute": size.name, "value": "XL"},
            ],
        )
        self.assertEqual(doc.variant_name, "Червоний, XL")
        saved = frappe.get_doc("Item Variant", doc.name)
        self.assertEqual([r.attribute for r in saved.attributes], [color.name, size.name])
        self.assertEqual([r.idx for r in saved.attributes], [1, 2])

    def test_explicit_name_is_kept(self):
        """Задане вручну найменування не перезаписується значеннями властивостей."""
        kind = self._kind()
        name = f"Власна {make_tag()}"
        doc = self._insert(variant_name=name, attributes=[{"attribute": kind.name, "value": "Зелений"}])
        self.assertEqual(frappe.db.get_value("Item Variant", doc.name, "variant_name"), name)

    def test_duplicate_attribute_rejected(self):
        """Властивість у ТЧ не повторюється."""
        kind = self._kind()
        self._assert_invalid(
            "повторюється",
            self._insert,
            attributes=[{"attribute": kind.name, "value": "S"}, {"attribute": kind.name, "value": "M"}],
        )

    def test_attribute_required_in_row(self):
        """Рядок ТЧ без властивості не зберігається."""
        self._require_doctype()
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(self._values(attributes=[{"value": "S"}])).insert(ignore_permissions=True)

    # ---------- cascade ----------

    def test_owner_deletion_removes_unused_variants(self):
        """При видаленні номенклатури-власника її невикористані характеристики видаляються разом із нею."""
        variant = self._factory()()
        item_name = variant.item
        frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
        self.assertFalse(frappe.db.exists("Item Variant", variant.name))

    # ---------- translations ----------

    def test_translations(self):
        """Назви DocType і нових полів перекладені в products/translations/uk.csv."""
        tr = self._load_uk_translations()
        for source in ("Item Variant", "variant_code", "variant_name"):
            self.assertIn(source, tr, f"'{source}' must be translated in uk.csv")
            self.assertTrue(tr[source])
