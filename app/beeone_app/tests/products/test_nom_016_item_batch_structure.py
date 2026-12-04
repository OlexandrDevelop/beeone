# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-016: Партії номенклатури — структура: DocType Item Batch.

Source of truth: docs/номенклатура/партії.md
Sections:
- «Структура»: без ієрархії; власник — item (лише елемент з use_batches); найменування batch_no Рядок(100),
  унікальне в межах власника; подання в посиланнях — batch_no.
- «Поля»: item, batch_no, manufacturing_date, expiry_date, supplier, source_document, comment, disabled.
- «Поведінка полів» і «Перевірки при записі»: повідомлення про помилки.
- «Права»: Керівник, Закупівельник, Комірник — читання, створення, зміна; Менеджер з продажу — читання, створення;
  Касир, Бухгалтер — читання; інші — немає.

Defect notice:
Task spec tasks/номенклатура/NOM-016-партії-структура.md («Що зробити», пп. 2–3) contradicts the docs:
1. Spec fields batch_number / production_date / certificate / deletion_mark and title_field = title;
   docs «Поля»: batch_no / manufacturing_date / supplier / source_document / comment / disabled; «Структура»:
   подання в посиланнях — batch_no. Сертифікатів у docs немає.
2. Spec: Data(50) for the number; docs: Рядок(100).
3. Spec rights are not listed; docs «Права» give the exact roles above (Менеджер з продажу: без зміни).
Team Lead decision: tests follow the docs. Deferred (no tests or stubs, dependencies do not exist yet):
- source_document (Складений: прибуткова накладна | оприбуткування | виробництво | початкові залишки) and its
  check «Документ не містить номенклатури» — the documents are not implemented;
- owner lock «Власника партії не можна змінити: партія використовується» and deletion of a used batch;
- fill «Партія {номер документа} від {дата}» and the «(копія)» suffix on UI copy (client/document actions);
- option «Партії» and the expired-sale constant block_expired_batch_sale.
"""

import csv
import importlib
import json
from datetime import timedelta
from pathlib import Path

import frappe
from frappe.utils import add_days, getdate, nowdate
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DEFECTIVE_FIELDS = ("batch_number", "production_date", "certificate", "deletion_mark", "title")
ROLES_WRITE = ("Керівник", "Закупівельник", "Комірник")
ROLES_CREATE_ONLY = ("Менеджер з продажу",)
ROLES_READ = ("Касир", "Бухгалтер")


class TestNom016ItemBatchStructure(HiveFirmTestCase):
    """Contract tests for DocType Item Batch according to docs/номенклатура/партії.md."""

    module = "Products"

    # ---------- helpers ----------

    def _json_path(self, name="item_batch") -> Path:
        return Path(__file__).resolve().parents[2] / "products" / "doctype" / name / f"{name}.json"

    def _doctype_json(self, name="item_batch") -> dict:
        path = self._json_path(name)
        self.assertTrue(path.is_file(), f"DocType JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item Batch"):
            self.fail("DocType 'Item Batch' is not installed in the database")

    def _factory(self):
        try:
            from beeone_app.tests.factories.products import make_item_batch
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item_batch is missing: {exc}")
        return make_item_batch

    def _load_uk_translations(self) -> dict:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _item(self, **extra):
        from beeone_app.tests.factories.products import make_item

        extra.setdefault("use_batches", 1)
        return make_item(**extra)

    def _values(self, **extra) -> dict:
        values = {"doctype": "Item Batch", "batch_no": f"Партія {make_tag()}"}
        if "item" not in extra:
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

    def test_item_batch_fields(self):
        """Item Batch містить поля з docs «Поля» і не містить хибних полів зі специфікації задачі."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Item Batch")
        self.assertEqual(str(data.get("module")).strip().lower(), "products")
        self.assertFalse(bool(data.get("is_submittable")))
        self.assertFalse(bool(data.get("is_tree")), "docs «Структура»: ієрархії немає")
        fields = self._fields()
        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»")
        for name in ("item", "batch_no", "manufacturing_date", "expiry_date", "supplier", "comment", "disabled"):
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, довжини, посилання й обов'язковість полів відповідають таблиці «Поля»."""
        f = self._fields()

        self.assertEqual(f["item"]["fieldtype"], "Link")
        self.assertEqual(f["item"]["options"], "Item")
        self.assertTrue(bool(f["item"].get("reqd")))

        self.assertEqual(f["batch_no"]["fieldtype"], "Data")
        self.assertEqual(int(f["batch_no"]["length"]), 100)
        self.assertTrue(bool(f["batch_no"].get("reqd")))
        self.assertFalse(bool(f["batch_no"].get("unique")), "batch_no унікальний лише в межах власника")

        for name in ("manufacturing_date", "expiry_date"):
            self.assertEqual(f[name]["fieldtype"], "Date", name)
            self.assertFalse(bool(f[name].get("reqd")), name)

        self.assertEqual(f["supplier"]["fieldtype"], "Link")
        self.assertEqual(f["supplier"]["options"], "Counterparty")
        self.assertFalse(bool(f["supplier"].get("reqd")))

        self.assertIn(f["comment"]["fieldtype"], ("Text", "Small Text", "Long Text"))
        self.assertFalse(bool(f["comment"].get("reqd")))
        self.assertEqual(f["disabled"]["fieldtype"], "Check")

    def test_title_and_search_settings(self):
        """title_field = batch_no; пошук за номером партії."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "batch_no")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("batch_no", search)

    def test_base_class_and_title(self):
        """Контролер Item Batch наслідує HiveFirmCatalog; подання в посиланнях — batch_no."""
        try:
            mod = importlib.import_module("beeone_app.products.doctype.item_batch.item_batch")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Item Batch controller module is missing: {exc}")
        cls = getattr(mod, "ItemBatch", None)
        self.assertIsNotNone(cls, "Class ItemBatch not found in beeone_app.products.doctype.item_batch.item_batch")
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})
        doc = frappe.get_doc({"doctype": "Item Batch", "batch_no": "ПАРТІЯ-1"})
        self.assertEqual(doc.get_title(), "ПАРТІЯ-1")

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в item_batch.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._doctype_json().get("permissions", []) if p.get("role")}
        for role in ROLES_WRITE:
            self.assertIn(role, perms, role)
            for right in ("read", "create", "write"):
                self.assertTrue(bool(perms[role].get(right)), f"{role} must have {right}")
        for role in ROLES_CREATE_ONLY:
            self.assertIn(role, perms, role)
            self.assertTrue(bool(perms[role].get("read")))
            self.assertTrue(bool(perms[role].get("create")))
            self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
        for role in ROLES_READ:
            self.assertIn(role, perms, role)
            self.assertTrue(bool(perms[role].get("read")))
            self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
            self.assertFalse(bool(perms[role].get("create")), f"{role} must not create")
        allowed_writers = set(ROLES_WRITE) | set(ROLES_CREATE_ONLY) | {"System Manager", "Адміністратор"}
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
                doc = frappe.get_doc("Item Batch", existing.name)
                doc.comment = f"Коментар {role}"
                doc.save()
                self.assertEqual(frappe.get_doc("Item Batch", existing.name).comment, f"Коментар {role}")
                doc.disabled = 1
                doc.save()
                doc.disabled = 0
                doc.save()

        for role in ROLES_CREATE_ONLY:
            with self.as_user([role]):
                created = frappe.get_doc(self._values()).insert()
                self.assertTrue(bool(created.name), role)
                doc = frappe.get_doc("Item Batch", existing.name)
                doc.comment = "заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        for role in ROLES_READ:
            with self.as_user([role]):
                self.assertEqual(frappe.get_doc("Item Batch", existing.name).name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._values()).insert()
                doc = frappe.get_doc("Item Batch", existing.name)
                doc.comment = "заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Item Batch", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values()).insert()

    # ---------- behaviour ----------

    def test_factory_make_batch(self):
        """Фабрика створює партію номенклатури з власником, що веде облік за партіями."""
        doc = self._factory()()
        self.assertTrue(frappe.db.exists("Item Batch", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        self.assertTrue(doc.batch_no)
        self.assertTrue(frappe.db.get_value("Item", doc.item, "use_batches"))

        item = self._item()
        custom = self._factory()(
            item=item.name, batch_no=f"Серія {make_tag()}", manufacturing_date="2026-01-10", expiry_date="2027-01-10"
        )
        self.assertEqual(custom.item, item.name)
        self.assertTrue(custom.batch_no.startswith("Серія"))
        saved = frappe.get_doc("Item Batch", custom.name)
        self.assertEqual(str(saved.manufacturing_date), "2026-01-10")
        self.assertEqual(str(saved.expiry_date), "2027-01-10")

    def test_existing_factories_still_work(self):
        """make_item, make_item_uom, make_item_variant, make_vat_rate не зламані."""
        from beeone_app.tests.factories.products import make_item, make_item_uom, make_item_variant, make_vat_rate

        self.assertTrue(frappe.db.exists("Item", make_item().name))
        self.assertTrue(frappe.db.exists("Item UOM", make_item_uom().name))
        self.assertTrue(frappe.db.exists("Item Variant", make_item_variant().name))
        self.assertTrue(frappe.db.exists("VAT Rate", make_vat_rate().name))

    def test_defaults(self):
        """Позначка вимкнена, дати порожні."""
        self._require_doctype()
        doc = frappe.new_doc("Item Batch")
        self.assertEqual(int(doc.disabled or 0), 0)
        self.assertFalse(doc.get("manufacturing_date"))
        self.assertFalse(doc.get("expiry_date"))

    def test_copy_semantics(self):
        """При копіюванні дати й коментар беруться з оригіналу, disabled скинуто, документ надходження порожній."""
        src = self._insert(manufacturing_date="2026-01-10", expiry_date="2027-01-10", comment="Опис")
        src.disabled = 1
        src.save(ignore_permissions=True)
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertEqual(copy.item, src.item)
        self.assertEqual(str(copy.manufacturing_date), "2026-01-10")
        self.assertEqual(str(copy.expiry_date), "2027-01-10")
        self.assertEqual(copy.comment, "Опис")
        self.assertEqual(int(copy.disabled or 0), 0)
        self.assertFalse(copy.get("source_document"))

    def test_item_required(self):
        """Номенклатура обов'язкова."""
        self._require_doctype()
        values = self._values()
        values.pop("item")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Номенклатура", str(ctx.exception))

    def test_batch_no_required(self):
        """Порожній номер партії не зберігається."""
        self._require_doctype()
        values = self._values()
        values.pop("batch_no")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Номер партії", str(ctx.exception))

    def test_batch_no_length_limit(self):
        """Номер партії до 100 символів."""
        ok = self._insert(batch_no="я" * 100)
        self.assertEqual(len(frappe.db.get_value("Item Batch", ok.name, "batch_no")), 100)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self._insert(batch_no="я" * 101)

    def test_owner_must_use_batches(self):
        """Номенклатура без обліку за партіями відхиляється з повідомленням з docs."""
        item = self._item(use_batches=0)
        self._assert_invalid(
            f"Для номенклатури „{item.name}“ облік за партіями не ведеться", self._insert, item=item.name
        )

    def test_owner_must_be_element_not_group(self):
        """Власник — елемент, не група."""
        self._require_doctype()
        group = frappe.get_doc(
            {"doctype": "Item", "item_name": f"Група {make_tag()}", "is_group": 1}
        ).insert(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(self._values(item=group.name)).insert(ignore_permissions=True)

    def test_owner_must_be_stock_item(self):
        """Власник — номенклатура типу «Запас»."""
        # Item.validate (NOM-011) forbids use_batches for non-stock types, so set the flag directly.
        service = self._item(item_type="service", use_batches=0)
        frappe.db.set_value("Item", service.name, "use_batches", 1)
        with self.assertRaises(frappe.ValidationError):
            self._insert(item=service.name)

    def test_link_validation_not_bypassed(self):
        """Неіснуюча номенклатура й неіснуючий постачальник відхиляються."""
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            frappe.get_doc(self._values(item="NO-SUCH-ITEM")).insert(ignore_permissions=True)
        with self.assertRaises(frappe.LinkValidationError):
            frappe.get_doc(self._values(supplier="NO-SUCH-COUNTERPARTY")).insert(ignore_permissions=True)

    def test_unique_batch_no_per_owner(self):
        """batch_no унікальний у межах власника, але повторюється в різних власників."""
        item = self._item()
        number = f"Серія {make_tag()}"
        self._insert(item=item.name, batch_no=number)
        self._assert_invalid(
            f"У номенклатури „{item.name}“ уже є партія „{number}“", self._insert, item=item.name, batch_no=number
        )
        other = self._insert(item=self._item().name, batch_no=number)
        self.assertEqual(other.batch_no, number)

    def test_unique_check_on_owner_change(self):
        """Зміна власника перевіряє унікальність номера в межах нового власника."""
        number = f"Серія {make_tag()}"
        first = self._insert(batch_no=number)
        second = self._insert(batch_no=number)
        second.item = first.item
        with self.assertRaises(frappe.ValidationError) as ctx:
            second.save(ignore_permissions=True)
        self.assertIn("уже є партія", str(ctx.exception))

    def test_dates_order(self):
        """Дата виготовлення не пізніша за термін придатності."""
        self._assert_invalid(
            "Дата виготовлення пізніша за термін придатності",
            self._insert,
            manufacturing_date="2026-06-01",
            expiry_date="2026-05-01",
        )
        same = self._insert(manufacturing_date="2026-06-01", expiry_date="2026-06-01")
        self.assertEqual(str(same.expiry_date), "2026-06-01")

    def test_manufacturing_date_not_in_future(self):
        """Дата виготовлення не може бути у майбутньому; сьогодні дозволено."""
        tomorrow = add_days(nowdate(), 1)
        self._assert_invalid("Дата виготовлення не може бути у майбутньому", self._insert, manufacturing_date=tomorrow)
        today = self._insert(manufacturing_date=nowdate())
        self.assertEqual(getdate(today.manufacturing_date), getdate(nowdate()))

    def test_expired_expiry_date_allowed(self):
        """Прострочений термін придатності зберігається (лише попередження в документах)."""
        past = str(getdate(nowdate()) - timedelta(days=30))
        doc = self._insert(expiry_date=past)
        self.assertEqual(str(frappe.db.get_value("Item Batch", doc.name, "expiry_date")), past)

    def test_only_expiry_or_only_manufacturing_date(self):
        """Кожна з дат необов'язкова окремо."""
        a = self._insert(expiry_date="2030-01-01")
        b = self._insert(manufacturing_date="2026-01-01")
        self.assertFalse(frappe.db.get_value("Item Batch", a.name, "manufacturing_date"))
        self.assertFalse(frappe.db.get_value("Item Batch", b.name, "expiry_date"))

    def test_supplier_must_be_supplier(self):
        """Контрагент без ознаки «Постачальник» відхиляється; постачальник приймається."""
        from beeone_app.tests.factories.counterparties import make_counterparty

        customer = make_counterparty(is_customer=1, is_supplier=0)
        self._assert_invalid(
            f"Контрагент „{customer.name}“ не є постачальником", self._insert, supplier=customer.name
        )
        supplier = make_counterparty(is_customer=0, is_supplier=1)
        doc = self._insert(supplier=supplier.name)
        self.assertEqual(frappe.db.get_value("Item Batch", doc.name, "supplier"), supplier.name)

    def test_disabled_batch_is_kept_and_unique_scope(self):
        """Позначка на видалення зберігається; партія лишається в базі."""
        doc = self._insert()
        doc.disabled = 1
        doc.save(ignore_permissions=True)
        self.assertEqual(int(frappe.db.get_value("Item Batch", doc.name, "disabled")), 1)

    # ---------- cascade ----------

    def test_owner_deletion_removes_unused_batches(self):
        """При видаленні номенклатури-власника її невикористані партії видаляються разом із нею."""
        batch = self._factory()()
        item_name = batch.item
        frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
        self.assertFalse(frappe.db.exists("Item Batch", batch.name))

    # ---------- translations ----------

    def test_translations(self):
        """Назва DocType і нових полів перекладені в products/translations/uk.csv."""
        tr = self._load_uk_translations()
        for source in ("Item Batch", "Batch No", "Manufacturing Date", "Expiry Date", "Supplier"):
            self.assertIn(source, tr, f"'{source}' must be translated in uk.csv")
            self.assertTrue(tr[source])
