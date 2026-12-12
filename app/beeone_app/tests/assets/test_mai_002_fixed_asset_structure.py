# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Fixed Asset"
OPTION = "use_fixed_assets"
SUBSECTION = "Необоротні активи"
ALL_ROLES = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
READ_ONLY_ROLES = ["Менеджер з продажу", "Закупівельник", "Комірник", "Касир"]
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)

# Docs: майно/необоротні-активи.md, «Поля»: identifier -> (fieldtype, length, uk label)
FIELD_SPEC = {
    "code": ("Data", 9, "Код"),
    "title": ("Data", 100, "Найменування"),
    "is_group": ("Check", None, "Це група"),
    "parent_asset": ("Link", None, "Входить до групи"),
    "full_name": ("Data", 250, "Повне найменування"),
    "asset_group": ("Select", None, "Група НА"),
    "inventory_number": ("Data", 20, "Інвентарний номер"),
    "serial_number": ("Data", 50, "Заводський номер"),
    "manufacture_year": ("Int", None, "Рік виготовлення"),
    "manufacturer": ("Data", 100, "Виробник"),
    "depreciation_method": ("Select", None, "Метод амортизації за замовчуванням"),
    "useful_life_months": ("Int", None, "Строк корисного використання, міс."),
    "liquidation_value": ("Currency", None, "Ліквідаційна вартість за замовчуванням"),
    "asset_state": ("Select", None, "Стан"),
    "passport": ("Text", None, "Паспорт / технічні характеристики"),
    "comment": ("Text", None, "Коментар"),
    "deletion_mark": ("Check", None, "Позначка на видалення"),
}


class TestMai002FixedAssetStructure(BeeOneTestCase):
    """Structure, hierarchy, permission, desk and factory contracts for MAI-002: Fixed Asset,
    written from docs/майно/необоротні-активи.md (the task spec differs; see the handoff)."""

    def setUp(self):
        super().setUp()
        self.set_option(1)

    # ------------------------------------------------------------------ helpers

    def set_option(self, value):
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        if not settings.accounting_currency:
            settings.accounting_currency = make_currency().name
        if not settings.accounting_start_date:
            settings.accounting_start_date = "2026-01-01"
        settings.set(OPTION, value)
        settings.save(ignore_permissions=True)

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "assets" / "doctype" / "fixed_asset" / "fixed_asset.json"
        self.assertTrue(path.is_file(), f"DocType 'Fixed Asset' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _options(self, fieldname):
        return [o.strip() for o in (self._fields()[fieldname].get("options") or "").split("\n") if o.strip()]

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Fixed Asset is not installed")

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.assets")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.assets cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make(self, **values):
        return self._factory("make_fixed_asset")(**values)

    def _values(self, **overrides):
        self._installed()
        values = {
            "doctype": DOCTYPE,
            "title": "Актив тест " + frappe.generate_hash(length=8),
            "asset_group": "machinery",
            "depreciation_method": "straight_line",
            "useful_life_months": 60,
        }
        values.update(overrides)
        if values["asset_group"] == "intangible" and "intangible_tax_group" not in overrides:
            # an intangible asset has its group of the tax code: «Вкажіть групу НМА за ПКУ» (T-2284)
            from beeone_app.assets import enums

            values["intangible_tax_group"] = enums.ids("intangible_tax_group")[0]
        return values

    def _insert_raw(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _raises_validation(self, values_or_doc, fragment=None, save=False):
        with self.assertRaises(frappe.ValidationError) as ctx:
            if save:
                values_or_doc.save(ignore_permissions=True)
            else:
                frappe.get_doc(values_or_doc).insert(ignore_permissions=True)
        if fragment:
            self.assertIn(fragment, str(ctx.exception))

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля таблиці «Поля» є із заявленими типами, довжинами й обов'язковістю."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "assets")
        fields = self._fields()
        for fieldname, (fieldtype, length, _label) in FIELD_SPEC.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)
        self.assertEqual(str(fields["liquidation_value"].get("precision")), "2")
        self.assertTrue(bool(fields["code"].get("read_only")), "code must be read-only")
        self.assertTrue(bool(fields["code"].get("unique")), "code must be unique")
        self.assertTrue(bool(fields["title"].get("reqd")), "title must be required")
        self.assertTrue(bool(fields["asset_state"].get("read_only")), "asset_state is computed, read-only")
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)

    def test_conditional_requirements_not_in_structure(self):
        """«Так для елемента» / «за умови» перевіряються кодом: у JSON ці поля не reqd (група зберігається без них)."""
        fields = self._fields()
        for name in (
            "asset_group", "inventory_number", "depreciation_method", "useful_life_months",
            "full_name", "parent_asset", "serial_number", "manufacturer", "passport", "comment",
        ):
            with self.subTest(name=name):
                self.assertFalse(bool(fields[name].get("reqd")), f"{name} must not be required in the JSON")

    def test_spec_fields_that_docs_do_not_have(self):
        """Організації, підрозділу й відповідального в довіднику немає: їх дає регістр «Майно» (docs, «Структура»)."""
        fields = self._fields()
        for name in ("organization", "department", "responsible_person"):
            with self.subTest(name=name):
                self.assertNotIn(name, fields)
        self.assertFalse(
            [f["fieldname"] for f in fields.values() if f.get("options") in ("Organization", "Business Unit", "User")]
        )

    def test_inventory_number_is_not_database_unique(self):
        """Унікальність інвентарного номера — у межах організації на дату при прийнятті, не в базі."""
        self.assertFalse(bool(self._fields()["inventory_number"].get("unique")))
        self._installed()
        number = "INV-" + frappe.generate_hash(length=6)
        first = self._insert_raw(inventory_number=number)
        second = self._insert_raw(inventory_number=number)
        self.assertNotEqual(first.name, second.name)

    def test_title_search_fields_and_controller(self):
        """title_field = title; пошук за title, code, inventory_number, serial_number; контролер — BeeOneCatalog."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        self.assertTrue(bool(data.get("show_title_field_in_link")))
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertEqual(search, ["title", "code", "inventory_number", "serial_number"])
        try:
            mod = importlib.import_module("beeone_app.assets.doctype.fixed_asset.fixed_asset")
        except ImportError as exc:
            self.fail(f"Fixed Asset controller module is missing: {exc}")
        from beeone_app.core.catalog import BeeOneCatalog

        cls = getattr(mod, "FixedAsset", None)
        self.assertIsNotNone(cls, "Class FixedAsset is missing")
        self.assertTrue(issubclass(cls, BeeOneCatalog))

    def test_link_search_by_all_search_fields(self):
        """Живий пошук у Link знаходить актив за найменуванням, кодом, інвентарним і заводським номером."""
        from frappe.desk.search import search_link

        self._installed()
        tag = frappe.generate_hash(length=8).upper()
        doc = self._insert_raw(title="Верстат " + tag, inventory_number="IN" + tag, serial_number="SN" + tag)
        with self.as_user(["Керівник"]):
            for label, text in (
                ("title", tag),
                ("inventory_number", "IN" + tag),
                ("serial_number", "SN" + tag),
                ("code", doc.code),
            ):
                with self.subTest(search=label):
                    found = [row.get("value") for row in search_link(DOCTYPE, text)]
                    self.assertIn(doc.name, found)

    def test_links_and_select_options_use_enums(self):
        """Select-поля беруть значення з перерахувань MAI-001; parent_asset посилається на цей же довідник."""
        from beeone_app.assets import enums

        self.assertEqual(self._fields()["parent_asset"].get("options"), DOCTYPE)
        for fieldname, enum_name in (
            ("asset_group", "asset_group"),
            ("depreciation_method", "depreciation_method"),
            ("asset_state", "asset_state"),
        ):
            with self.subTest(fieldname=fieldname):
                self.assertEqual(self._options(fieldname), enums.ids(enum_name))

    def test_no_child_tables(self):
        """Табличних частин немає."""
        tables = [
            f for f in self._doctype_json().get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")
        ]
        self.assertEqual(tables, [])

    def test_catalog_has_groups_no_owner(self):
        """Запис Catalog: групи й елементи, без власника."""
        self._installed()
        rows = frappe.get_all(
            "Catalog", filters={"catalog_doctype": DOCTYPE}, fields=["has_groups", "has_owner_hierarchy"]
        )
        self.assertEqual(len(rows), 1, "Catalog record for Fixed Asset is missing")
        self.assertTrue(rows[0].has_groups)
        self.assertFalse(rows[0].has_owner_hierarchy)
        fields = self._fields()
        for name in ("owner_type", "owner_doctype", "owner"):
            self.assertNotIn(name, fields)

    def test_copy_clears_per_docs(self):
        """При копіюванні code, inventory_number, serial_number і deletion_mark порожні, решта — з оригіналу."""
        fields = self._fields()
        for name in ("code", "inventory_number", "serial_number", "deletion_mark"):
            with self.subTest(no_copy=name):
                self.assertTrue(bool(fields[name].get("no_copy")), f"{name} must be no_copy")
        for name in (
            "is_group", "parent_asset", "full_name", "asset_group", "manufacture_year", "manufacturer",
            "depreciation_method", "useful_life_months", "liquidation_value", "passport", "comment",
        ):
            with self.subTest(copied=name):
                self.assertFalse(bool(fields[name].get("no_copy")), f"{name} must be copied from the original")

        group = self._insert_raw(is_group=1, asset_group=None, depreciation_method=None, useful_life_months=None)
        src = self._insert_raw(
            parent_asset=group.name, inventory_number="INV-" + frappe.generate_hash(length=6),
            serial_number="SN-" + frappe.generate_hash(length=6), manufacture_year=2020,
            manufacturer="Виробник", liquidation_value=150.5, passport="Паспорт", comment="Коментар",
            full_name="Повна назва",
        )
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        for name in ("code", "inventory_number", "serial_number"):
            self.assertFalse(copy.get(name), f"{name} must be cleared in a copy")
        self.assertFalse(int(copy.deletion_mark or 0))
        self.assertEqual(copy.parent_asset, group.name)
        self.assertEqual(copy.asset_group, "machinery")
        self.assertEqual(copy.depreciation_method, "straight_line")
        self.assertEqual(int(copy.useful_life_months), 60)
        self.assertEqual(int(copy.manufacture_year), 2020)
        self.assertEqual(copy.manufacturer, "Виробник")
        self.assertEqual(float(copy.liquidation_value), 150.5)
        self.assertEqual((copy.passport, copy.comment, copy.full_name), ("Паспорт", "Коментар", "Повна назва"))

    # ------------------------------------------------------------------ defaults, autonumbering

    def test_code_autonumber(self):
        """Перші два активи: 00000001, 00000002; name == code."""
        self._installed()
        frappe.db.delete(DOCTYPE)
        first = self._make()
        second = self._make()
        self.assertEqual(first.code, "00000001")
        self.assertEqual(first.name, first.code)
        self.assertEqual(second.code, "00000002")
        self.assertEqual(second.name, second.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, "00000001"))

    def test_new_doc_defaults(self):
        """Новий актив: елемент, «Машини та обладнання», «Не прийнято до обліку», ліквідаційна вартість 0."""
        self._installed()
        doc = frappe.new_doc(DOCTYPE)
        self.assertFalse(int(doc.is_group or 0))
        self.assertEqual(doc.asset_group, "machinery")
        self.assertEqual(doc.asset_state, "not_accepted")
        self.assertEqual(float(doc.liquidation_value or 0), 0)
        saved = self._insert_raw()
        self.assertEqual(frappe.db.get_value(DOCTYPE, saved.name, "asset_state"), "not_accepted")
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, saved.name, "liquidation_value")), 0)

    def test_full_name_defaults_to_title(self):
        """При порожньому full_name він дорівнює найменуванню; заданий вручну зберігається."""
        auto = self._insert_raw(title="Токарний верстат " + frappe.generate_hash(length=6))
        self.assertEqual(frappe.db.get_value(DOCTYPE, auto.name, "full_name"), auto.title)
        manual = self._insert_raw(full_name="Верстат токарний повний")
        self.assertEqual(frappe.db.get_value(DOCTYPE, manual.name, "full_name"), "Верстат токарний повний")

    def test_group_saves_without_element_fields(self):
        """Група записується лише з найменуванням і ознакою групи."""
        doc = frappe.get_doc(
            {"doctype": DOCTYPE, "title": "Автотранспорт " + frappe.generate_hash(length=6), "is_group": 1}
        ).insert(ignore_permissions=True)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertFalse(doc.inventory_number)

    # ------------------------------------------------------------------ hierarchy and checks

    def test_unique_title_within_group(self):
        """Найменування унікальне в межах parent_asset: у тій самій групі — помилка, в іншій — можна."""
        group_a = self._insert_raw(is_group=1, asset_group=None, depreciation_method=None, useful_life_months=None)
        group_b = self._insert_raw(is_group=1, asset_group=None, depreciation_method=None, useful_life_months=None)
        self._insert_raw(title="Ноутбук Х", parent_asset=group_a.name)
        self._raises_validation(self._values(title="Ноутбук Х", parent_asset=group_a.name), "вже є в групі")
        other = self._insert_raw(title="Ноутбук Х", parent_asset=group_b.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, other.name))
        self._insert_raw(title="Ноутбук Х")
        self._raises_validation(self._values(title="Ноутбук Х"), "вже є в групі")

    def test_parent_must_be_group(self):
        """Батьківський актив — лише група."""
        element = self._insert_raw()
        self._raises_validation(self._values(parent_asset=element.name), "Батьківський актив має бути групою")

    def test_group_cannot_be_own_descendant(self):
        """Цикли заборонені: група не може входити у власного нащадка чи в себе."""
        blank = {"is_group": 1, "asset_group": None, "depreciation_method": None, "useful_life_months": None}
        top = self._insert_raw(**blank)
        middle = self._insert_raw(parent_asset=top.name, **blank)
        top = frappe.get_doc(DOCTYPE, top.name)
        top.parent_asset = middle.name
        self._raises_validation(top, "Група не може бути власним нащадком", save=True)
        top = frappe.get_doc(DOCTYPE, top.name)
        top.parent_asset = top.name
        self._raises_validation(top, save=True)

    def test_is_group_cannot_change_with_children(self):
        """Ознаку групи не можна змінити, якщо є підлеглі."""
        group = self._insert_raw(is_group=1, asset_group=None, depreciation_method=None, useful_life_months=None)
        self._insert_raw(parent_asset=group.name)
        group = frappe.get_doc(DOCTYPE, group.name)
        group.is_group = 0
        self._raises_validation(group, "Неможливо змінити ознаку групи: є пов'язані об'єкти", save=True)

    def test_parent_choice_offers_only_live_groups(self):
        """Вибір «Входить до групи»: лише групи, не позначені на видалення."""
        from beeone_app.core.choice import get_choice_fields

        self._installed()
        importlib.import_module("beeone_app.assets.doctype.fixed_asset.fixed_asset")
        self.assertIn("parent_asset", get_choice_fields(DOCTYPE))
        blank = {"is_group": 1, "asset_group": None, "depreciation_method": None, "useful_life_months": None}
        live = self._insert_raw(**blank)
        marked = self._insert_raw(**blank)
        frappe.db.set_value(DOCTYPE, marked.name, "deletion_mark", 1)
        element = self._insert_raw()

        from beeone_app.core.api import choice_filters

        with self.as_user(["Керівник"]):
            filters = choice_filters(frappe.new_doc(DOCTYPE), "parent_asset")
        names = set(frappe.get_all(DOCTYPE, filters=filters, pluck="name"))
        self.assertIn(live.name, names)
        self.assertNotIn(marked.name, names)
        self.assertNotIn(element.name, names)

    def test_manufacture_year_range(self):
        """Рік виготовлення: 1900…поточний, «не заповнено» дозволено."""
        current = frappe.utils.getdate(frappe.utils.nowdate()).year
        for year in (1899, current + 1):
            with self.subTest(year=year):
                self._raises_validation(self._values(manufacture_year=year), "Рік виготовлення некоректний")
        for year in (0, 1900, current):
            with self.subTest(year=year):
                self.assertTrue(frappe.db.exists(DOCTYPE, self._insert_raw(manufacture_year=year).name))

    def test_useful_life_range(self):
        """Строк корисного використання — ціле 1…1200 міс."""
        message = "Строк корисного використання має бути від 1 до 1200 міс."
        for months in (-1, 1201):
            with self.subTest(months=months):
                self._raises_validation(self._values(useful_life_months=months), message)
        for months in (1, 1200):
            with self.subTest(months=months):
                self.assertTrue(frappe.db.exists(DOCTYPE, self._insert_raw(useful_life_months=months).name))

    def test_liquidation_value_not_negative(self):
        self._raises_validation(self._values(liquidation_value=-0.01), "Ліквідаційна вартість не може бути відʼємною")
        self.assertTrue(frappe.db.exists(DOCTYPE, self._insert_raw(liquidation_value=0).name))

    def test_depreciation_method_allowed_by_group(self):
        """Обмеження методу за групою; сервер: «Метод „{м}“ неприпустимий для групи „{г}“»."""
        rejected = [
            ("land", "straight_line"),
            ("land", "once_100"),
            ("low_value", "reducing_balance"),
            ("low_value", "production"),
        ]
        for group, method in rejected:
            with self.subTest(group=group, method=method):
                self._raises_validation(
                    self._values(asset_group=group, depreciation_method=method), "неприпустимий для групи"
                )
        accepted = [
            ("land", "none", None),
            ("low_value", "once_100", None),
            ("low_value", "once_50_50", None),
            ("low_value", "straight_line", 12),
            ("intangible", "production", 120),
            ("intangible", "straight_line", 120),
            ("machinery", "reducing_balance", 60),
        ]
        for group, method, months in accepted:
            with self.subTest(group=group, method=method):
                doc = self._insert_raw(asset_group=group, depreciation_method=method, useful_life_months=months, liquidation_value=100)
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_deletion_mark_blocked_for_asset_in_use(self):
        """Позначити на видалення актив «В експлуатації» не можна."""
        doc = self._insert_raw()
        frappe.db.set_value(DOCTYPE, doc.name, "asset_state", "in_use")
        doc = frappe.get_doc(DOCTYPE, doc.name)
        doc.deletion_mark = 1
        self._raises_validation(doc, "Актив в експлуатації, спочатку спишіть", save=True)
        idle = self._insert_raw()
        idle.deletion_mark = 1
        idle.save(ignore_permissions=True)
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, idle.name, "deletion_mark")), 1)

    # ------------------------------------------------------------------ permissions

    def test_all_roles_can_read(self):
        """Усі 7 ролей читають (МВО бачить свої активи — окремо, після регістру «Майно»)."""
        doc = self._insert_raw()
        for role in ALL_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc.name))
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_write_roles_create_and_change(self):
        """«Бухгалтер-обліковець», «Керівник», «Адміністратор» створюють і змінюють актив."""
        for role in WRITE_ROLES:
            values = self._values()
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                doc.comment = "змінено " + role
                doc.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено " + role)

    def test_other_roles_cannot_write(self):
        """Інші ролі лише читають: створення і зміна → PermissionError."""
        existing = self._insert_raw()
        for role in READ_ONLY_ROLES:
            values = self._values()
            with self.subTest(role=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=existing.name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(values).insert()
                doc = frappe.get_doc(DOCTYPE, existing.name)
                doc.comment = "змінено " + role
                with self.assertRaises(PERMISSION_ERRORS):
                    doc.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, existing.name, "comment"))

    def test_delete_only_manager_and_administrator(self):
        """Видаляють «Керівник» і «Адміністратор»; «Бухгалтер-обліковець» — ні."""
        doc = self._insert_raw()
        for role, allowed in (("Керівник", True), ("Адміністратор", True), ("Бухгалтер-обліковець", False)):
            with self.subTest(role=role), self.as_user([role]):
                self.assertEqual(bool(frappe.has_permission(DOCTYPE, "delete", doc=doc.name)), allowed)
        with self.as_user(["Бухгалтер-обліковець"]):
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.delete_doc(DOCTYPE, doc.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        with self.as_user(["Керівник"]):
            frappe.delete_doc(DOCTYPE, doc.name)
        self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

    def test_deletion_mark_roles(self):
        """deletion_mark: permlevel 1 — читають і пишуть лише Бухгалтер-обліковець, Керівник, Адміністратор."""
        perms = self._doctype_json().get("permissions", [])
        for right in ("read", "write"):
            roles = {p["role"] for p in perms if int(p.get("permlevel") or 0) == 1 and p.get(right)}
            self.assertEqual(roles, set(WRITE_ROLES), f"permlevel 1 {right} roles")

        for role in WRITE_ROLES:
            doc = self._insert_raw()
            with self.subTest(role=role), self.as_user([role]):
                other = frappe.get_doc(DOCTYPE, doc.name)
                other.deletion_mark = 1
                other.save()
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

        for role in READ_ONLY_ROLES:
            doc = self._insert_raw()
            with self.subTest(role=role), self.as_user([role]):
                other = frappe.get_doc(DOCTYPE, doc.name)
                other.deletion_mark = 1
                with self.assertRaises(PERMISSION_ERRORS):
                    other.save()
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 0)

    # ------------------------------------------------------------------ functional option

    def test_option_off_blocks_real_actions(self):
        """Довідник доступний лише при use_fixed_assets: вимкнено — читання й створення заборонені."""
        values = self._values()
        doc = self._insert_raw()
        self.set_option(0)
        with self.as_user(["Керівник"]):
            with self.assertRaises(PERMISSION_ERRORS + (frappe.ValidationError,)):
                frappe.get_doc(values).insert()
            self.assertFalse(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"))
        self.set_option(1)
        with self.as_user(["Керівник"]):
            created = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, created.name))

    # ------------------------------------------------------------------ platform

    def test_desk_item(self):
        """Fixed Asset у підрозділі «Необоротні активи» розділу «Майно» за умови use_fixed_assets."""
        self._installed()
        from beeone_app.assets.platform import DESK

        found = None
        for item in DESK["assets"]:
            if item == DOCTYPE:
                self.fail("Fixed Asset must be placed in the subsection, not directly in the section")
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == DOCTYPE:
                found = item
        self.assertIsNotNone(found, "Fixed Asset is not registered in DESK['Майно']")
        self.assertEqual(found.get("subsection") or found.get("group"), SUBSECTION)
        self.assertEqual(found.get("functional_option"), OPTION)

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Бухгалтер-обліковець"]):
            mine = [i for i in get_desk_sections(user=frappe.session.user).get("assets", []) if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Fixed Asset is not visible in the desk with the option on")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

        self.set_option(0)
        with self.as_user(["Керівник"]):
            hidden = [i for i in get_desk_sections(user=frappe.session.user).get("assets", []) if i.get("doctype") == DOCTYPE]
        self.assertFalse(hidden, "Fixed Asset must be hidden when use_fixed_assets is off")

    # ------------------------------------------------------------------ factory

    def test_make_fixed_asset(self):
        """Фабрика повертає записаний актив-елемент без організації; перевизначення працюють."""
        doc = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(doc.title.startswith("Актив "))
        self.assertFalse(int(doc.is_group or 0))
        self.assertEqual(doc.asset_group, "machinery")
        self.assertTrue(doc.depreciation_method)

        second = self._make()
        self.assertNotEqual(second.name, doc.name)
        self.assertNotEqual(second.title, doc.title)

        custom = self._make(title="Мій актив", asset_group="vehicles", manufacturer="Ford")
        self.assertEqual(custom.title, "Мій актив")
        self.assertEqual(frappe.db.get_value(DOCTYPE, custom.name, "asset_group"), "vehicles")
        self.assertEqual(frappe.db.get_value(DOCTYPE, custom.name, "manufacturer"), "Ford")

        group = self._make(is_group=1)
        self.assertTrue(int(group.is_group))
        child = self._make(parent_asset=group.name)
        self.assertEqual(child.parent_asset, group.name)

    def test_make_fixed_asset_requires_create_permission(self):
        """Фабрика не обходить права: «Комірник» не створює актив."""
        self._installed()
        make = self._factory("make_fixed_asset")
        with self.as_user(["Комірник"]):
            with self.assertRaises(PERMISSION_ERRORS):
                make()

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Fixed Asset') = «Майно»; мітки всіх полів — за таблицею docs; усі рядки мають 2 колонки."""
        csv_path = self._app_root() / "assets" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        mapping = {row[0]: row[1] for row in rows if len(row) >= 2}

        self.assertEqual(mapping.get(DOCTYPE), "Майно")
        fields = self._fields()
        for fieldname, (_type, _length, uk_label) in FIELD_SPEC.items():
            label = fields[fieldname].get("label")
            with self.subTest(label_of=fieldname):
                self.assertTrue(label, f"{fieldname} has no label")
                self.assertEqual(mapping.get(label), uk_label)
        for fieldname, field in fields.items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break"):
                with self.subTest(translated=fieldname):
                    self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")
        for row in rows:
            if row:
                with self.subTest(row=row[0]):
                    self.assertGreaterEqual(len(row), 2)
                    self.assertTrue(row[1].strip())

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="assets"), "Майно")
        finally:
            if previous:
                frappe.local.lang = previous
