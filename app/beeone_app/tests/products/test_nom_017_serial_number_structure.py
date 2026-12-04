# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""NOM-017 contract: docs/номенклатура/серійні-номери.md, not task fields.

Structure/Fields -> schema, title, code; Field behaviour -> validation/copy;
Rights -> actual role actions; Structure -> unused-owner deletion and marking.
Team Lead D1: do not edit the approved task; its lines 19/23 conflict with docs.
Deferred without mocks: register state values/RLS, movement/use locks, warehouse
selection, document posting, receipt generation and shipment warranty calculation.
State is tested only for existence/read-only structure, as explicitly directed.
"""

import csv
from pathlib import Path

import frappe
from frappe.utils import add_days, nowdate

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.products import (
    make_item,
    make_item_batch,
    make_item_category,
    make_item_uom,
    make_item_variant,
)


class TestNom017SerialNumberStructure(HiveFirmTestCase):
    module = "Products"

    def setUp(self):
        super().setUp()
        self.assertTrue(
            frappe.db.exists("DocType", "Serial Number"),
            "DocType 'Serial Number' is not installed in the database",
        )
        # The feature's documented prerequisite; each test rolls this back.
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)

    def item(self, **values):
        return make_item(**{"item_type": "stock", "use_serial_numbers": 1, **values})

    def values(self, **values):
        if "item" not in values:
            values["item"] = self.item().name
        return {"doctype": "Serial Number", "serial_number": "SN-" + make_tag(), **values}

    def insert(self, **values):
        return frappe.get_doc(self.values(**values)).insert(ignore_permissions=True)

    def invalid(self, **values):
        with self.assertRaises(frappe.ValidationError):
            self.insert(**values)

    def test_serial_number_fields(self):
        meta = frappe.get_meta("Serial Number")
        self.assertFalse(meta.is_tree)
        self.assertFalse(meta.is_submittable)
        self.assertEqual(meta.title_field, "serial_number")
        for name, kind, options in (
            ("code", "Data", None), ("serial_number", "Data", None),
            ("item", "Link", "Item"), ("item_variant", "Link", "Item Variant"),
            ("batch", "Link", "Item Batch"), ("warranty_until", "Date", None),
            ("production_date", "Date", None), ("disabled", "Check", None),
        ):
            field = meta.get_field(name)
            self.assertIsNotNone(field, name)
            self.assertEqual(field.fieldtype, kind, name)
            if options:
                self.assertEqual(field.options, options)
        self.assertIn(meta.get_field("comment").fieldtype, ("Text", "Small Text", "Long Text"))
        self.assertEqual(int(meta.get_field("code").length), 11)
        self.assertTrue(meta.get_field("code").unique)
        self.assertTrue(meta.get_field("code").read_only)
        self.assertEqual(int(meta.get_field("serial_number").length), 100)
        self.assertFalse(meta.get_field("serial_number").unique)
        for name in ("serial_number", "item"):
            self.assertTrue(meta.get_field(name).reqd, name)
        for name in ("batch", "warranty_until", "production_date", "comment"):
            self.assertFalse(meta.get_field(name).reqd, name)
        self.assertIsNotNone(meta.get_field("state"))
        self.assertTrue(meta.get_field("state").read_only)
        for name in ("status", "warranty_months", "deletion_mark"):
            self.assertIsNone(meta.get_field(name), name)
        self.assertFalse(any(f.fieldtype in ("Table", "Table MultiSelect") for f in meta.fields))

    def test_create_defaults_code_and_title(self):
        first, second = self.insert(), self.insert()
        for doc in (first, second):
            saved = frappe.get_doc("Serial Number", doc.name)
            self.assertEqual(len(saved.code), 11)
            self.assertTrue(saved.code.isdigit())
            self.assertEqual(saved.get_title(), saved.serial_number)
            self.assertFalse(saved.disabled)
            self.assertFalse(saved.warranty_until)
            self.assertFalse(saved.production_date)
        self.assertNotEqual(first.code, second.code)

    def test_required_serial_number(self):
        for number in (None, "", "   "):
            with self.subTest(number=number):
                with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)) as error:
                    self.insert(serial_number=number)
                self.assertIn("Серійний номер", str(error.exception))

    def test_required_item(self):
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            self.insert(item=None)

    def test_serial_number_length(self):
        doc = self.insert(serial_number="я" * 100)
        self.assertEqual(frappe.db.get_value("Serial Number", doc.name, "serial_number"), "я" * 100)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self.insert(serial_number="я" * 101)

    def test_trim_and_unique_within_item(self):
        item = self.item()
        number = "SN-" + make_tag()
        first = self.insert(item=item.name, serial_number="  " + number + "  ")
        self.assertEqual(first.serial_number, number)
        with self.assertRaises(frappe.ValidationError) as error:
            self.insert(item=item.name, serial_number=number)
        self.assertIn("уже існує для номенклатури", str(error.exception))
        other = self.insert(serial_number=number)
        self.assertNotEqual(first.item, other.item)
        first.comment = "same row does not conflict with itself"
        first.save(ignore_permissions=True)

    def test_unique_within_variant(self):
        item = self.item(use_variants=1)
        a, b = make_item_variant(item=item.name), make_item_variant(item=item.name)
        first = self.insert(item=item.name, item_variant=a.name)
        second = self.insert(item=item.name, item_variant=b.name, serial_number=first.serial_number)
        self.invalid(item=item.name, item_variant=a.name, serial_number=first.serial_number)
        second.item_variant = a.name
        with self.assertRaises(frappe.ValidationError):
            second.save(ignore_permissions=True)

    def test_variant_required_when_enabled(self):
        self.invalid(item=self.item(use_variants=1).name)

    def test_variant_ownership_and_category_variant(self):
        item = self.item(use_variants=1)
        foreign = make_item_variant()
        self.invalid(item=item.name, item_variant=foreign.name)
        category = make_item_category(use_variants=1)
        shared = make_item_variant(item_category=category.name)
        member = self.item(category=category.name, use_variants=1)
        doc = self.insert(item=member.name, item_variant=shared.name)
        self.assertEqual(doc.item_variant, shared.name)
        self.invalid(item=item.name, item_variant=shared.name)

    def test_batch_ownership(self):
        item = self.item(use_batches=1)
        batch = make_item_batch(item=item.name)
        doc = self.insert(item=item.name, batch=batch.name)
        self.assertEqual(frappe.db.get_value("Serial Number", doc.name, "batch"), batch.name)
        self.invalid(item=item.name, batch=make_item_batch().name)

    def test_owner_requires_serial_accounting(self):
        self.invalid(item=self.item(use_serial_numbers=0).name)

    def test_owner_rejects_group_service_and_disabled(self):
        group = make_item(is_group=1)
        service = make_item(item_type="service", use_serial_numbers=0)
        disabled = self.item(disabled=1)
        for item in (group, service, disabled):
            with self.subTest(item=item.name):
                self.invalid(item=item.name)

    def test_disabled_links_rejected(self):
        item = self.item(use_variants=1, use_batches=1)
        variant = make_item_variant(item=item.name, disabled=1)
        active = make_item_variant(item=item.name)
        batch = make_item_batch(item=item.name, disabled=1)
        self.invalid(item=item.name, item_variant=variant.name)
        self.invalid(item=item.name, item_variant=active.name, batch=batch.name)

    def test_missing_links_rejected(self):
        for field in ("item", "item_variant", "batch"):
            with self.subTest(field=field):
                with self.assertRaises(frappe.ValidationError):
                    self.insert(**{field: "NO-SUCH-" + make_tag()})

    def test_dates_boundaries(self):
        today = nowdate()
        doc = self.insert(production_date=today, warranty_until=today)
        self.assertEqual(str(doc.production_date), today)
        with self.assertRaises(frappe.ValidationError) as error:
            self.insert(production_date=today, warranty_until=add_days(today, -1))
        self.assertIn("Гарантія спливає раніше дати виготовлення", str(error.exception))
        self.invalid(production_date=add_days(today, 1))
        for values in ({"production_date": today}, {"warranty_until": add_days(today, -1)}):
            self.assertTrue(self.insert(**values).name)

    def test_unused_number_can_be_edited(self):
        doc = self.insert()
        doc.serial_number = "EDIT-" + make_tag()
        doc.save(ignore_permissions=True)
        saved = frappe.get_doc("Serial Number", doc.name)
        self.assertEqual(saved.get_title(), doc.serial_number)

    def test_copy_contract(self):
        item = self.item(use_variants=1, use_batches=1)
        src = self.insert(
            item=item.name, item_variant=make_item_variant(item=item.name).name,
            batch=make_item_batch(item=item.name).name, production_date="2026-01-01",
            warranty_until="2027-01-01", comment="Copy me", disabled=1,
        )
        copied = frappe.copy_doc(src, ignore_no_copy=False)
        for field in ("item", "item_variant", "batch", "comment"):
            self.assertEqual(copied.get(field), src.get(field), field)
        self.assertFalse(copied.serial_number)
        self.assertFalse(copied.warranty_until)
        self.assertFalse(copied.disabled)
        copied.serial_number = "COPY-" + make_tag()
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, src.code)

    def test_owner_mark_and_delete_unused(self):
        doc = self.insert()
        owner = frappe.get_doc("Item", doc.item)
        owner.disabled = 1
        owner.save(ignore_permissions=True)
        self.assertTrue(frappe.db.get_value("Serial Number", doc.name, "disabled"))
        frappe.delete_doc("Item", owner.name, ignore_permissions=True)
        self.assertFalse(frappe.db.exists("Serial Number", doc.name))

    def test_factory_make_serial(self):
        from beeone_app.tests.factories import products

        self.assertTrue(callable(getattr(products, "make_serial_number", None)), "make_serial_number missing")
        doc = products.make_serial_number()
        self.assertTrue(frappe.db.exists("Serial Number", doc.name))
        self.assertTrue(frappe.db.get_value("Item", doc.item, "use_serial_numbers"))
        item = self.item()
        custom = products.make_serial_number(item=item.name, serial_number="CUSTOM-" + make_tag())
        self.assertEqual(custom.item, item.name)

    def test_existing_factories(self):
        for factory in (make_item, make_item_uom, make_item_variant, make_item_batch):
            doc = factory()
            self.assertTrue(frappe.db.exists(doc.doctype, doc.name))

    def role_actions(self, role, create=False, warranty=False):
        existing = self.insert(warranty_until="2027-01-01")
        values = self.values()
        with self.as_user([role]):
            frappe.get_doc("Serial Number", existing.name).check_permission("read")
            if create:
                created = frappe.get_doc(values).insert()
                self.assertTrue(frappe.db.exists("Serial Number", created.name))
            else:
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(values).insert()
            doc = frappe.get_doc("Serial Number", existing.name)
            doc.warranty_until = "2028-01-01"
            if warranty or create:
                doc.save()
                self.assertEqual(str(frappe.db.get_value("Serial Number", doc.name, "warranty_until")), "2028-01-01")
            else:
                with self.assertRaises(frappe.PermissionError):
                    doc.save()
            doc = frappe.get_doc("Serial Number", existing.name)
            doc.serial_number = "FORBIDDEN-" + make_tag()
            if create:
                doc.save()
            else:
                with self.assertRaises(frappe.PermissionError):
                    doc.save()
            self.assertEqual(frappe.db.get_value("Serial Number", existing.name, "serial_number"),
                             doc.serial_number if create else existing.serial_number)

    def test_storekeeper_actions(self):
        self.role_actions("Комірник", create=True)

    def test_purchaser_actions(self):
        self.role_actions("Закупівельник", create=True)

    def test_administrator_actions(self):
        self.role_actions("Адміністратор", create=True)

    def test_sales_manager_actions(self):
        self.role_actions("Менеджер з продажу", warranty=True)

    def test_director_actions(self):
        self.role_actions("Керівник", warranty=True)

    def test_cashier_actions(self):
        self.role_actions("Касир")

    def test_accountant_actions(self):
        self.role_actions("Бухгалтер")

    def test_unrelated_role_denied(self):
        existing = self.insert()
        values = self.values()
        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Serial Number", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(values).insert()
            doc = frappe.get_doc("Serial Number", existing.name)
            doc.warranty_until = "2028-01-01"
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_translations(self):
        root = Path(__file__).resolve().parents[2]
        translations = {}
        for folder in ("core", "products"):
            with (root / folder / "translations" / "uk.csv").open(encoding="utf-8") as stream:
                translations.update({row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2})
        for source in ("Serial Number", "Warranty Until", "Production Date"):
            self.assertTrue(translations.get(source), source)

    def set_option(self, name, value):
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        if not settings.accounting_currency:
            settings.accounting_currency = make_currency().name
        if not settings.accounting_start_date:
            settings.accounting_start_date = "2026-01-01"
        settings.set(name, value)
        # the accounting settings are changed by an administrator only (KOM-101), also when the test acts as a user
        previous = frappe.session.user
        frappe.set_user("Administrator")
        try:
            settings.save(ignore_permissions=True)
        finally:
            frappe.set_user(previous)

    def test_global_option_gates_real_actions_and_desktop(self):
        from beeone_app.core.platform import get_desk_sections

        self.set_option("use_serial_numbers", 1)
        values = self.values()
        with self.as_user(["Комірник"]):
            doc = frappe.get_doc(values).insert()
            doc.check_permission("read")
            self.assertTrue(any(
                entry.get("doctype") == "Serial Number"
                for entries in get_desk_sections().values() for entry in entries
            ))
            self.set_option("use_serial_numbers", 0)
            with self.assertRaises(frappe.PermissionError):
                doc.check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({**values, "serial_number": "OFF-" + make_tag()}).insert()
            self.assertFalse(frappe.get_list("Serial Number", filters={"name": doc.name}))
            self.assertFalse(any(
                entry.get("doctype") == "Serial Number"
                for entries in get_desk_sections().values() for entry in entries
            ))
        # Availability is a business rule even for imports using ignore_permissions.
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({**values, "serial_number": "IMPORT-" + make_tag()}).insert(ignore_permissions=True)
        self.set_option("use_serial_numbers", 1)
        with self.as_user(["Комірник"]):
            frappe.get_doc({**values, "serial_number": "ON-" + make_tag()}).insert()

    def choice_names(self, doc, field):
        from beeone_app.core.api import choice_filters

        target = frappe.get_meta("Serial Number").get_field(field).options
        return set(frappe.get_all(target, filters=choice_filters(doc, field), pluck="name"))

    def test_item_form_choices_exclude_ineligible_records(self):
        allowed = self.item()
        rejected = [
            self.item(disabled=1), self.item(use_serial_numbers=0),
            make_item(is_group=1), make_item(item_type="service"),
        ]
        with self.as_user(["Комірник"]):
            names = self.choice_names({"doctype": "Serial Number"}, "item")
        self.assertIn(allowed.name, names)
        for item in rejected:
            self.assertNotIn(item.name, names)

    def test_variant_and_batch_form_choices(self):
        category = make_item_category(use_variants=1)
        item = self.item(category=category.name, use_variants=1, use_batches=1)
        own = make_item_variant(item=item.name)
        shared = make_item_variant(item_category=category.name)
        foreign = make_item_variant()
        disabled = make_item_variant(item=item.name, disabled=1)
        batch = make_item_batch(item=item.name)
        foreign_batch = make_item_batch()
        disabled_batch = make_item_batch(item=item.name, disabled=1)
        doc = {"doctype": "Serial Number", "item": item.name}
        with self.as_user(["Комірник"]):
            self.assertEqual(self.choice_names(doc, "item_variant"), {own.name, shared.name})
            self.assertEqual(self.choice_names(doc, "batch"), {batch.name})
            self.assertFalse(self.choice_names({"doctype": "Serial Number"}, "item_variant"))
            self.assertFalse(self.choice_names({"doctype": "Serial Number"}, "batch"))
        for name in (foreign.name, disabled.name):
            self.assertNotIn(name, self.choice_names(doc, "item_variant"))
        for name in (foreign_batch.name, disabled_batch.name):
            self.assertNotIn(name, self.choice_names(doc, "batch"))

    def test_item_change_form_api_clears_foreign_links(self):
        from beeone_app.core.api import field_changed

        old = self.item(use_variants=1, use_batches=1)
        variant = make_item_variant(item=old.name)
        batch = make_item_batch(item=old.name)
        payload = {"doctype": "Serial Number", "item": old.name,
                   "item_variant": variant.name, "batch": batch.name}
        with self.as_user(["Комірник"]):
            unchanged = field_changed(dict(payload), "item")["doc"]
            self.assertEqual(unchanged["item_variant"], variant.name)
            self.assertEqual(unchanged["batch"], batch.name)
            payload["item"] = self.item().name
            changed = field_changed(payload, "item")["doc"]
            self.assertFalse(changed["item_variant"])
            self.assertFalse(changed["batch"])

    def test_form_accounting_context_and_availability(self):
        import json
        import subprocess

        from beeone_app.products.doctype.serial_number.serial_number_form import (
            get_form_context,
        )

        item = self.item(use_variants=1, use_batches=1)
        plain = self.item()
        self.set_option("use_item_variants", 1)
        self.set_option("use_batches", 1)
        contexts = [get_form_context(item.name), get_form_context(plain.name)]
        self.set_option("use_item_variants", 0)
        self.set_option("use_batches", 0)
        contexts.append(get_form_context(item.name))
        fields = {name: {key: frappe.get_meta("Serial Number").get_field(name).get(key)
                         for key in ("depends_on", "read_only_depends_on", "mandatory_depends_on")}
                  for name in ("item", "item_variant", "batch")}
        script = Path(__file__).with_name("serial_number_form_ui.cjs")
        result = subprocess.run(["node", str(script), json.dumps({"contexts": contexts, "fields": fields})],
                                check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
