# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-012: Одиниці виміру номенклатури — структура: DocType Item UOM.

Source of truth: docs/номенклатура/одиниці-виміру.md
Sections:
- «Структура»: без ієрархії; власник — номенклатура (item), лише елемент; код Рядок(11) автоматичний
  унікальний; найменування Рядок(50) унікальне в межах власника; подання в посиланнях — uom_name.
- «Поля»: uom_code, item, uom_name, uom, conversion_factor Число(15,3), weight, volume, disabled.
- «Поведінка полів» і «Перевірки при записі»: повідомлення про помилки.
- «Права»: Керівник, Закупівельник, Менеджер з продажу, Комірник — читання, створення, зміна;
  Касир, Бухгалтер — читання; інші — немає.

Defect notice:
Task spec tasks/номенклатура/NOM-012-одиниці-виміру-структура.md («Що зробити», пп. 2–3) contradicts the docs:
1. Spec fields item/uom/conversion_factor/deletion_mark; docs «Поля» add uom_code, uom_name, weight, volume
   and name the flag `disabled`.
2. Spec title_field = uom; docs «Структура»: подання в посиланнях — uom_name.
3. Spec rights «комірник та менеджери»; docs «Права» list the exact roles above.
4. Spec message «повинен бути більшим за 0»; docs: «Коефіцієнт має бути більшим за нуль».
Team Lead decision: tests follow the docs. Checks «після першого використання» (documents, barcodes, prices)
are deferred: those DocTypes do not exist yet (see handoff remark R1); no tests or stubs are made for them.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DEFECTIVE_FIELDS = ("deletion_mark",)


class TestNom012ItemUomStructure(HiveFirmTestCase):
    """Contract tests for DocType Item UOM according to docs/номенклатура/одиниці-виміру.md."""

    module = "Products"

    # ---------- helpers ----------

    def _json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2] / "products" / "doctype" / "item_uom" / "item_uom.json"
        )

    def _doctype_json(self) -> dict:
        path = self._json_path()
        self.assertTrue(path.is_file(), f"DocType 'Item UOM' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item UOM"):
            self.fail("DocType 'Item UOM' is not installed in the database")

    def _factory(self):
        try:
            from beeone_app.tests.factories.products import make_item_uom
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item_uom is missing: {exc}")
        return make_item_uom

    def _load_uk_translations(self) -> dict:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _values(self, item=None, **extra) -> dict:
        from beeone_app.tests.factories.products import make_item, make_uom

        values = {
            "doctype": "Item UOM",
            "item": (item or make_item()).name,
            "uom": make_uom().name,
            "conversion_factor": 12,
        }
        values.update(extra)
        return values

    def _insert(self, item=None, **extra):
        self._require_doctype()
        return frappe.get_doc(self._values(item, **extra)).insert(ignore_permissions=True)

    def _assert_invalid(self, fragment, callable_, *args, **kwargs):
        with self.assertRaises(frappe.ValidationError) as ctx:
            callable_(*args, **kwargs)
        self.assertIn(fragment, str(ctx.exception))

    # ---------- schema ----------

    def test_item_uom_fields(self):
        """Item UOM містить поля з docs «Поля» і не містить хибного deletion_mark зі специфікації задачі."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Item UOM")
        self.assertEqual(str(data.get("module")).strip().lower(), "products")
        self.assertFalse(bool(data.get("is_submittable")))
        self.assertFalse(bool(data.get("is_tree")), "docs «Структура»: ієрархії немає")
        fields = self._fields()
        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»; use 'disabled'")
        for name in ("uom_code", "item", "uom_name", "uom", "conversion_factor", "weight", "volume", "disabled"):
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, довжини, посилання й обов'язковість полів відповідають таблиці «Поля»."""
        f = self._fields()

        self.assertEqual(f["uom_code"]["fieldtype"], "Data")
        self.assertEqual(int(f["uom_code"]["length"]), 11)
        self.assertTrue(bool(f["uom_code"].get("unique")))
        self.assertTrue(bool(f["uom_code"].get("read_only")), "код видимий лише для читання")

        self.assertEqual(f["item"]["fieldtype"], "Link")
        self.assertEqual(f["item"]["options"], "Item")
        self.assertTrue(bool(f["item"].get("reqd")))

        self.assertEqual(f["uom_name"]["fieldtype"], "Data")
        self.assertEqual(int(f["uom_name"]["length"]), 50)
        # Заповнюється автоматично, коли порожнє, тож reqd у JSON допустиме лише разом з перевіркою на сервері.
        self.assertFalse(bool(f["uom_name"].get("unique")), "uom_name унікальне лише в межах власника")

        self.assertEqual(f["uom"]["fieldtype"], "Link")
        self.assertEqual(f["uom"]["options"], "UOM")
        self.assertTrue(bool(f["uom"].get("reqd")))

        self.assertIn(f["conversion_factor"]["fieldtype"], ("Float", "Decimal"))
        self.assertEqual(int(f["conversion_factor"].get("precision") or 0), 3)
        self.assertTrue(bool(f["conversion_factor"].get("reqd")))

        for name in ("weight", "volume"):
            self.assertIn(f[name]["fieldtype"], ("Float", "Decimal"), name)
            self.assertEqual(int(f[name].get("precision") or 0), 3, name)
            self.assertFalse(bool(f[name].get("reqd")), name)

        self.assertEqual(f["disabled"]["fieldtype"], "Check")

    def test_title_and_search_settings(self):
        """title_field = uom_name; пошук за найменуванням."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "uom_name")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("uom_name", search)

    def test_base_class_and_title(self):
        """Контролер Item UOM наслідує HiveFirmCatalog; подання в посиланнях — uom_name."""
        try:
            mod = importlib.import_module("beeone_app.products.doctype.item_uom.item_uom")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Item UOM controller module is missing: {exc}")
        cls = getattr(mod, "ItemUOM", None)
        self.assertIsNotNone(cls, "Class ItemUOM not found in beeone_app.products.doctype.item_uom.item_uom")
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})
        doc = frappe.get_doc({"doctype": "Item UOM", "uom_name": "кор (12 шт)"})
        self.assertEqual(doc.get_title(), "кор (12 шт)")

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в item_uom.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._doctype_json().get("permissions", []) if p.get("role")}
        for role in ("Керівник", "Закупівельник", "Менеджер з продажу", "Комірник"):
            self.assertIn(role, perms, role)
            for right in ("read", "create", "write"):
                self.assertTrue(bool(perms[role].get(right)), f"{role} must have {right}")
        for role in ("Касир", "Бухгалтер"):
            self.assertIn(role, perms, role)
            self.assertTrue(bool(perms[role].get("read")))
            self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
            self.assertFalse(bool(perms[role].get("create")), f"{role} must not create")
        allowed_writers = {
            "Керівник", "Закупівельник", "Менеджер з продажу", "Комірник", "System Manager", "Адміністратор",
        }
        for role, p in perms.items():
            if p.get("write") or p.get("create"):
                self.assertIn(role, allowed_writers, f"Role '{role}' must not write per docs «Права»")

    def test_role_actions_runtime(self):
        """Реальні дії під ролями: хто створює/змінює, хто лише читає, кому доступу немає."""
        existing = self._insert()

        for role in ("Керівник", "Закупівельник", "Менеджер з продажу", "Комірник"):
            with self.as_user([role]):
                created = frappe.get_doc(self._values()).insert()
                self.assertTrue(bool(created.name), role)
                doc = frappe.get_doc("Item UOM", existing.name)
                doc.weight = 2.5
                doc.save()
                self.assertEqual(float(frappe.get_doc("Item UOM", existing.name).weight), 2.5)
                doc.disabled = 1
                doc.save()
                doc.disabled = 0
                doc.save()

        for role in ("Касир", "Бухгалтер"):
            with self.as_user([role]):
                self.assertEqual(frappe.get_doc("Item UOM", existing.name).name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._values()).insert()
                doc = frappe.get_doc("Item UOM", existing.name)
                doc.weight = 9
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Item UOM", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values()).insert()

    # ---------- behaviour ----------

    def test_factory_make_item_uom(self):
        """Фабрика створює одиницю з власником, одиницею за класифікатором і коефіцієнтом."""
        doc = self._factory()()
        self.assertTrue(frappe.db.exists("Item UOM", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        self.assertTrue(frappe.db.exists("UOM", doc.uom))
        self.assertGreater(float(doc.conversion_factor), 0)
        self.assertTrue(doc.uom_name)

        from beeone_app.tests.factories.products import make_item, make_uom

        item = make_item()
        unit = make_uom()
        custom = self._factory()(item=item.name, uom=unit.name, conversion_factor=40, uom_name=f"Ящик {make_tag()}")
        self.assertEqual((custom.item, custom.uom, float(custom.conversion_factor)), (item.name, unit.name, 40.0))

    def test_existing_factories_still_work(self):
        """make_item і make_vat_rate з NOM-011 не зламані."""
        from beeone_app.tests.factories.products import make_item, make_vat_rate

        self.assertTrue(frappe.db.exists("Item", make_item().name))
        self.assertTrue(frappe.db.exists("VAT Rate", make_vat_rate().name))

    def test_code_is_assigned_and_unique(self):
        """uom_code: 11 символів, присвоюється при першому записі, унікальний у всьому довіднику."""
        a = self._insert()
        b = self._insert()
        for doc in (a, b):
            self.assertEqual(len(doc.uom_code), 11, doc.uom_code)
        self.assertNotEqual(a.uom_code, b.uom_code)

    def test_code_not_copied(self):
        """При копіюванні код порожній, а інші реквізити беруться з оригіналу."""
        src = self._insert(weight=1.5, volume=0.2)
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertFalse(copy.get("uom_code"))
        self.assertEqual(float(copy.conversion_factor), float(src.conversion_factor))
        self.assertEqual(copy.uom, src.uom)
        self.assertEqual(float(copy.weight), 1.5)

    def test_defaults(self):
        """Коефіцієнт за замовчуванням 1, вага й об'єм порожні (0), позначка вимкнена."""
        self._require_doctype()
        doc = frappe.new_doc("Item UOM")
        self.assertEqual(float(doc.conversion_factor or 0), 1.0)
        self.assertEqual(int(doc.disabled or 0), 0)
        self.assertEqual(float(doc.weight or 0), 0.0)
        self.assertEqual(float(doc.volume or 0), 0.0)

    def test_auto_name_from_unit_and_factor(self):
        """Порожнє найменування формується як «{скорочення} ({коефіцієнт} {скорочення базової})»."""
        from beeone_app.tests.factories.products import make_item, make_uom

        base = make_uom()
        item = make_item(stock_uom=base.name)
        unit = make_uom()
        doc = self._insert(item=item, uom=unit.name, conversion_factor=12, uom_name=None)
        self.assertEqual(doc.uom_name, f"{unit.symbol} (12 {base.symbol})")

    def test_explicit_name_is_kept_and_limited(self):
        """Задане користувачем найменування зберігається без змін (до 50 символів)."""
        name = f"Коробка {make_tag()}"
        doc = self._insert(uom_name=name)
        self.assertEqual(frappe.db.get_value("Item UOM", doc.name, "uom_name"), name)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self._insert(uom_name="я" * 51)

    def test_conversion_factor_positive(self):
        """Коефіцієнт має бути більшим за нуль."""
        for bad in (0, -1):
            self._assert_invalid("Коефіцієнт має бути більшим за нуль", self._insert, conversion_factor=bad)
        ok = self._insert(conversion_factor=0.5)
        self.assertEqual(float(ok.conversion_factor), 0.5)

    def test_weight_and_volume_not_negative(self):
        """Вага й об'єм ≥ 0 з повідомленнями з docs."""
        self._assert_invalid("Вага не може бути від'ємною", self._insert, weight=-1)
        self._assert_invalid("Об'єм не може бути від'ємним", self._insert, volume=-0.1)
        ok = self._insert(weight=0, volume=0)
        self.assertEqual(float(ok.weight), 0.0)

    def test_required_fields(self):
        """Порожні item, uom не зберігаються; помилка називає поле."""
        self._require_doctype()
        for field in ("item", "uom"):
            values = self._values()
            values[field] = None
            with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
                frappe.get_doc(values).insert(ignore_permissions=True)

    def test_unit_cannot_equal_base_unit(self):
        """uom не збігається з базовою одиницею власника."""
        from beeone_app.tests.factories.products import make_item

        item = make_item()
        self._assert_invalid("є базовою для номенклатури", self._insert, item=item, uom=item.stock_uom)

    def test_unique_unit_per_item(self):
        """Дві упаковки з однаковою одиницею в межах власника не допускаються, навіть з різним коефіцієнтом."""
        from beeone_app.tests.factories.products import make_item, make_uom

        item = make_item()
        unit = make_uom()
        self._insert(item=item, uom=unit.name, conversion_factor=12)
        self._assert_invalid(
            "уже є в номенклатури", self._insert, item=item, uom=unit.name, conversion_factor=24,
            uom_name=f"Інша {make_tag()}",
        )
        # В іншої номенклатури та сама одиниця дозволена.
        other = self._insert(item=make_item(), uom=unit.name, conversion_factor=12)
        self.assertEqual(other.uom, unit.name)

    def test_unique_unit_ignores_disabled(self):
        """Унікальність одиниці перевіряється серед не позначених на видалення."""
        from beeone_app.tests.factories.products import make_item, make_uom

        item = make_item()
        unit = make_uom()
        first = self._insert(item=item, uom=unit.name)
        first.disabled = 1
        first.save(ignore_permissions=True)
        second = self._insert(item=item, uom=unit.name, conversion_factor=24, uom_name=f"Нова {make_tag()}")
        self.assertEqual(second.uom, unit.name)

    def test_unique_name_per_item(self):
        """uom_name унікальне в межах власника, але повторюється в різних власників."""
        from beeone_app.tests.factories.products import make_item

        item = make_item()
        name = f"Упаковка {make_tag()}"
        self._insert(item=item, uom_name=name)
        self._assert_invalid("уже є одиниця", self._insert, item=item, uom_name=name)
        other = self._insert(item=make_item(), uom_name=name)
        self.assertEqual(other.uom_name, name)

    def test_owner_must_be_element_not_group(self):
        """Власник — елемент, не група."""
        self._require_doctype()
        group = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}
        ).insert(ignore_permissions=True)
        values = self._values()
        values["item"] = group.name
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Власником одиниці має бути елемент номенклатури, не група", str(ctx.exception))

    def test_link_validation_not_bypassed(self):
        """Неіснуючі номенклатура та одиниця відхиляються."""
        self._require_doctype()
        for field, bad in (("item", "NO-SUCH-ITEM"), ("uom", "NO-SUCH-UOM")):
            values = self._values()
            values[field] = bad
            with self.assertRaises(frappe.LinkValidationError):
                frappe.get_doc(values).insert(ignore_permissions=True)

    # ---------- translations ----------

    def test_translations(self):
        """Назви DocType і нових полів перекладені в products/translations/uk.csv."""
        tr = self._load_uk_translations()
        for source in ("Item UOM", "uom_code", "conversion_factor"):
            self.assertIn(source, tr, f"'{source}' must be translated in uk.csv")
            self.assertTrue(tr[source])
