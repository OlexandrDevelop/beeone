# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Storage Bin"
OWNER_DOCTYPE = "Business Unit"
BIN_MANAGER = "Bin Manager"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Комірник", "Менеджер з продажу", "Керівник", "Бухгалтер-обліковець", "Адміністратор"]
WRITE_ROLES = ["Керівник", "Адміністратор"]

# Docs: склад/комірки.md, «Поля» (+ «Відкриті питання» for capacity): identifier -> (fieldtype, length, uk label)
FIELD_SPEC = {
    "code": ("Data", 9, "Код"),
    "title": ("Data", 50, "Найменування"),
    "warehouse": ("Link", None, "Склад"),
    "parent_bin": ("Link", None, "Група"),
    "is_group": ("Check", None, "Це група"),
    "barcode": ("Data", 50, "Штрихкод"),
    "is_default": ("Check", None, "Основна комірка складу"),
    "capacity": ("Float", None, "Місткість"),
    "comment": ("Text", None, "Коментар"),
    "deletion_mark": ("Check", None, "Позначка на видалення"),
}
# Labels shared with other modules: their uk row must carry the module context
GENERIC_LABELS = ("Is Group", "Deletion Mark")


class TestSkl002StorageBinStructure(BeeOneTestCase):
    """Structure, tree, owner, permission, desk and factory contracts for SKL-002: Storage Bin,
    written from docs/склад/комірки.md (the spec says «Organizational Unit» and role «Бухгалтер»;
    the app has «Business Unit» and «Бухгалтер-обліковець», see the handoff)."""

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
        settings.set("use_storage_bins", value)
        settings.save(ignore_permissions=True)

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "inventory" / "doctype" / "storage_bin" / "storage_bin.json"
        self.assertTrue(path.is_file(), f"DocType 'Storage Bin' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Storage Bin is not installed")

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.inventory")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.inventory cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make(self, **values):
        return self._factory("make_storage_bin")(**values)

    def _warehouse(self, **values):
        from beeone_app.tests.factories.company import make_business_unit

        values.setdefault("unit_type", "warehouse")
        values.setdefault("use_bins", 1)
        return make_business_unit(**values)

    def _values(self, warehouse=None, **overrides):
        """Values for a direct insert; the warehouse is created before any role switch."""
        self._installed()
        values = {
            "doctype": DOCTYPE,
            "title": "Комірка " + frappe.generate_hash(length=8),
            "warehouse": warehouse or self._warehouse().name,
        }
        values.update(overrides)
        return values

    def _insert_raw(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _require_bin_manager_role(self):
        self.assertTrue(frappe.db.exists("Role", BIN_MANAGER), "Role 'Bin Manager' does not exist")

    @contextmanager
    def _restricted_user(self, roles, warehouses):
        """Session user with the roles and a User Permission on each of the warehouses."""
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for warehouse in warehouses:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": OWNER_DOCTYPE, "for_value": warehouse}
            ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_doctype_is_tree_catalog(self):
        """Storage Bin: дерево за parent_bin, клас — BeeOneCatalog, не проводиться."""
        self._installed()
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "inventory")
        self.assertTrue(int(data.get("is_tree") or 0), "is_tree must be 1")
        self.assertEqual(data.get("nsm_parent_field"), "parent_bin")
        self.assertFalse(int(data.get("is_submittable") or 0), "a catalog is not submittable")
        self.assertEqual(data.get("title_field"), "title")
        meta = frappe.get_meta(DOCTYPE)
        self.assertTrue(int(meta.is_tree or 0))
        self.assertEqual(meta.nsm_parent_field, "parent_bin")
        self.assertFalse(int(meta.is_submittable or 0))
        try:
            mod = importlib.import_module("beeone_app.inventory.doctype.storage_bin.storage_bin")
        except ImportError as exc:
            self.fail(f"Storage Bin controller module is missing: {exc}")
        from beeone_app.core.catalog import BeeOneCatalog

        cls = getattr(mod, "StorageBin", None)
        self.assertIsNotNone(cls, "Class StorageBin is missing")
        self.assertTrue(issubclass(cls, BeeOneCatalog))
        self.assertIsInstance(frappe.new_doc(DOCTYPE), BeeOneCatalog)

    def test_fields_present_with_types(self):
        """Усі 10 полів є із заявленими типами, довжинами й посиланнями."""
        self._installed()
        fields = self._fields()
        for fieldname, (fieldtype, length, _label) in FIELD_SPEC.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)
        self.assertEqual(fields["warehouse"].get("options"), OWNER_DOCTYPE)
        self.assertEqual(fields["parent_bin"].get("options"), DOCTYPE)
        self.assertEqual(str(fields["capacity"].get("precision")), "3")
        self.assertTrue(bool(fields["code"].get("unique")), "code must be unique")

    def test_required_fields(self):
        """Обов'язкові лише title і warehouse; code — лише читання (присвоюється при записі)."""
        self._installed()
        fields = self._fields()
        required = {name for name, f in fields.items() if f.get("reqd")}
        self.assertEqual(required, {"title", "warehouse"})
        self.assertTrue(bool(fields["code"].get("read_only")), "code must be read-only")
        for name in ("title", "warehouse"):
            with self.subTest(name=name):
                values = self._values()
                values.pop(name)
                with self.assertRaises(frappe.ValidationError):
                    frappe.get_doc(values).insert(ignore_permissions=True)

    def test_search_fields(self):
        """Пошук за title, code і штрихкодом комірки; живий пошук у Link знаходить за кожним."""
        self._installed()
        data = self._doctype_json()
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        for name in ("title", "code", "barcode"):
            self.assertIn(name, search)

        from frappe.desk.search import search_link

        tag = frappe.generate_hash(length=8).upper()
        doc = self._insert_raw(title="Полиця " + tag, barcode="BC" + tag)
        with self.as_user(["Керівник"]):
            for label, text in (("title", tag), ("barcode", "BC" + tag), ("code", doc.code)):
                with self.subTest(search=label):
                    found = [row.get("value") for row in search_link(DOCTYPE, text)]
                    self.assertIn(doc.name, found)

    def test_owner_hierarchy_by_warehouse(self):
        """Запис Catalog: групи й власник-склад (has_owner_hierarchy, owner_hierarchy_field = warehouse)."""
        self._installed()
        rows = frappe.get_all(
            "Catalog",
            filters={"catalog_doctype": DOCTYPE},
            fields=["has_groups", "has_owner_hierarchy", "owner_hierarchy_field"],
        )
        self.assertEqual(len(rows), 1, "Catalog record for Storage Bin is missing")
        self.assertTrue(rows[0].has_groups)
        self.assertTrue(rows[0].has_owner_hierarchy)
        self.assertEqual(rows[0].owner_hierarchy_field, "warehouse")

    def test_no_child_tables_no_predefined(self):
        """Табличних частин немає; предвизначених елементів немає («Без комірки» — порожній вимір)."""
        self._installed()
        tables = [
            f for f in self._doctype_json().get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")
        ]
        self.assertEqual(tables, [])
        self.assertFalse(frappe.get_all(DOCTYPE, filters={"title": ["in", ["Без комірки", "Without bin"]]}))

    def test_code_autonumber_and_hierarchy_save(self):
        """code присвоюється при першому записі (≤ 9 символів, name == code); група з елементом у ній записуються."""
        self._installed()
        warehouse = self._warehouse().name
        group = self._insert_raw(warehouse=warehouse, is_group=1)
        element = self._insert_raw(warehouse=warehouse, parent_bin=group.name)
        for doc in (group, element):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.code)
                self.assertLessEqual(len(doc.code), 9)
                self.assertEqual(doc.name, doc.code)
        self.assertNotEqual(group.code, element.code)
        stored = frappe.db.get_value(DOCTYPE, element.name, ["parent_bin", "warehouse", "is_group"], as_dict=True)
        self.assertEqual(stored.parent_bin, group.name)
        self.assertEqual(stored.warehouse, warehouse)
        self.assertFalse(int(stored.is_group or 0))
        self.assertTrue(int(frappe.db.get_value(DOCTYPE, group.name, "is_group")))

    def test_copy_clears_code_per_docs(self):
        """При копіюванні code порожній, deletion_mark — ні, решта полів — з оригіналу."""
        fields = self._fields()
        for name in ("code", "deletion_mark"):
            with self.subTest(no_copy=name):
                self.assertTrue(bool(fields[name].get("no_copy")), f"{name} must be no_copy")
        for name in ("title", "warehouse", "parent_bin", "is_group", "comment"):
            with self.subTest(copied=name):
                self.assertFalse(bool(fields[name].get("no_copy")), f"{name} must be copied from the original")

        warehouse = self._warehouse().name
        group = self._insert_raw(warehouse=warehouse, is_group=1)
        src = self._insert_raw(warehouse=warehouse, parent_bin=group.name, comment="Коментар")
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertFalse(copy.get("code"), "code must be cleared in a copy")
        self.assertFalse(int(copy.deletion_mark or 0))
        self.assertEqual((copy.warehouse, copy.parent_bin, copy.comment), (warehouse, group.name, "Коментар"))

    # ------------------------------------------------------------------ permissions

    def test_roles_read_for_storekeeper_and_sales(self):
        """Читають «Комірник», «Менеджер з продажу», «Керівник», «Бухгалтер-обліковець», «Адміністратор»."""
        doc = self._insert_raw()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc.name))
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_sales_manager_cannot_write(self):
        """«Менеджер з продажу» лише читає: створення й зміна → PermissionError."""
        existing = self._insert_raw()
        values = self._values()
        with self.as_user(["Менеджер з продажу"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=existing.name))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(values).insert()
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.comment = "змінено"
            with self.assertRaises(PERMISSION_ERRORS):
                doc.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, existing.name, "comment"))

    def test_roles_write_requires_bin_manager(self):
        """«Комірник» без ролі Bin Manager не створює й не змінює комірку; з нею — може."""
        self._require_bin_manager_role()
        existing = self._insert_raw()
        values = self._values()
        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(values).insert()
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.comment = "без права"
            with self.assertRaises(PERMISSION_ERRORS):
                doc.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, existing.name, "comment"))

        with self.as_user(["Комірник", BIN_MANAGER]):
            created = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, created.name))
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.comment = "з правом"
            doc.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, existing.name, "comment"), "з правом")

    def test_manager_and_administrator_create_and_change(self):
        """«Керівник» і «Адміністратор» створюють і змінюють комірку."""
        for role in WRITE_ROLES:
            values = self._values()
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                doc.comment = "змінено " + role
                doc.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено " + role)

    def test_deletion_mark_only_manager(self):
        """deletion_mark: «Керівник» ставить; «Комірник» (навіть з Bin Manager) — PermissionError, значення не змінюється."""
        self._require_bin_manager_role()
        perms = self._doctype_json().get("permissions", [])
        write_roles = {p["role"] for p in perms if int(p.get("permlevel") or 0) == 1 and p.get("write")}
        self.assertIn("Керівник", write_roles)
        self.assertFalse(write_roles & {"Комірник", BIN_MANAGER, "Менеджер з продажу"}, write_roles)
        self.assertEqual(int(self._fields()["deletion_mark"].get("permlevel") or 0), 1)

        doc = self._insert_raw()
        with self.as_user(["Керівник"]):
            marked = frappe.get_doc(DOCTYPE, doc.name)
            marked.deletion_mark = 1
            marked.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

        other = self._insert_raw()
        with self.as_user(["Комірник", BIN_MANAGER]):
            changed = frappe.get_doc(DOCTYPE, other.name)
            changed.comment = "дозволено"
            changed.save()
            blocked = frappe.get_doc(DOCTYPE, other.name)
            blocked.deletion_mark = 1
            with self.assertRaises(PERMISSION_ERRORS):
                blocked.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, other.name, "deletion_mark")), 0)
        self.assertEqual(frappe.db.get_value(DOCTYPE, other.name, "comment"), "дозволено")

    def test_rls_by_warehouse(self):
        """Користувач з User Permission лише на склад А бачить комірки А, не бачить комірок складу Б і не створює їх."""
        warehouse_a = self._warehouse()
        warehouse_b = self._warehouse()
        bin_a = self._insert_raw(warehouse=warehouse_a.name)
        bin_b = self._insert_raw(warehouse=warehouse_b.name)
        values_b = self._values(warehouse=warehouse_b.name)

        with self._restricted_user(["Керівник"], [warehouse_a.name]):
            visible = frappe.get_list(DOCTYPE, filters={"name": ["in", [bin_a.name, bin_b.name]]}, pluck="name")
            self.assertEqual(visible, [bin_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=bin_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=bin_b.name))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(values_b).insert()
            created = frappe.get_doc(self._values(warehouse=warehouse_a.name)).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, created.name))

        with self._restricted_user(["Керівник"], [warehouse_a.name, warehouse_b.name]):
            visible = frappe.get_list(DOCTYPE, filters={"name": ["in", [bin_a.name, bin_b.name]]}, pluck="name")
            self.assertEqual(sorted(visible), sorted([bin_a.name, bin_b.name]))

    # ------------------------------------------------------------------ platform

    def test_in_desk_inventory(self):
        """Storage Bin є в DESK['inventory'] модуля inventory, видимий комірнику; відсутній у POSTED_EDITABLE."""
        self._installed()
        platform = importlib.import_module("beeone_app.inventory.platform")
        items = getattr(platform, "DESK", {}).get("inventory", [])
        names = [i if isinstance(i, str) else (i.get("doctype") or i.get("target")) for i in items]
        self.assertIn(DOCTYPE, names, "Storage Bin is not registered in DESK['inventory']")
        self.assertNotIn(DOCTYPE, getattr(platform, "POSTED_EDITABLE", []))

        from beeone_app.core.platform import get_posted_editable

        self.assertNotIn(DOCTYPE, get_posted_editable())

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Комірник"]):
            mine = [i for i in get_desk_sections(user=frappe.session.user).get("inventory", []) if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Storage Bin is not visible in the desk section «Склад»")

    # ------------------------------------------------------------------ factory

    def test_factory_make_storage_bin(self):
        """make_storage_bin() повертає записану комірку-елемент зі складом use_bins = 1; два виклики дають різні title."""
        doc = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertFalse(int(doc.is_group or 0))
        self.assertTrue(doc.title)
        warehouse = frappe.db.get_value(
            OWNER_DOCTYPE, doc.warehouse, ["unit_type", "use_bins", "is_group"], as_dict=True
        )
        self.assertEqual(warehouse.unit_type, "warehouse")
        self.assertTrue(int(warehouse.use_bins))
        self.assertFalse(int(warehouse.is_group or 0))

        second = self._make()
        self.assertNotEqual(second.name, doc.name)
        self.assertNotEqual(second.title, doc.title)

    def test_factory_overrides(self):
        """Перевизначення title, warehouse, is_group, parent_bin працюють; склад не створюється зайвий."""
        warehouse = self._warehouse()
        before = frappe.db.count(OWNER_DOCTYPE)
        group = self._make(warehouse=warehouse.name, is_group=1, title="Стелаж А")
        child = self._make(warehouse=warehouse.name, parent_bin=group.name)
        self.assertEqual(frappe.db.count(OWNER_DOCTYPE), before)
        self.assertEqual(group.title, "Стелаж А")
        self.assertTrue(int(group.is_group))
        self.assertEqual(child.parent_bin, group.name)
        self.assertEqual(frappe.db.get_value(DOCTYPE, child.name, "warehouse"), warehouse.name)

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Storage Bin') = «Комірка» (T-2938: the catalog in the menu and the list is «Комірки»); мітки всіх полів — за таблицею docs; усі рядки мають ≥ 2 колонки."""
        self._installed()
        csv_path = self._app_root() / "inventory" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], []).append(row)

        def translations(source):
            return {r[1] for r in by_source.get(source, []) if len(r) >= 2}

        self.assertIn("Комірка", translations(DOCTYPE))
        fields = self._fields()
        for fieldname, (_type, _length, uk_label) in FIELD_SPEC.items():
            label = fields[fieldname].get("label")
            with self.subTest(label_of=fieldname):
                self.assertTrue(label, f"{fieldname} has no label")
                if uk_label:
                    self.assertIn(uk_label, translations(label))
                else:
                    self.assertTrue(translations(label), f"No uk translation for label '{label}'")
        for label in GENERIC_LABELS:
            with self.subTest(context_of=label):
                self.assertTrue(
                    # Frappe looks a context up as a DocType ("Is Group:Storage Bin"), not a module tag (0ab259d4)
                    [r for r in by_source.get(label, []) if len(r) >= 3 and r[2] == DOCTYPE],
                    f"Row for '{label}' must carry the DocType context '{DOCTYPE}'",
                )
        for row in rows:
            with self.subTest(row=row[0]):
                self.assertGreaterEqual(len(row), 2)
                self.assertTrue(row[1].strip())

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="inventory"), "Комірка")
        finally:
            if previous:
                frappe.local.lang = previous
