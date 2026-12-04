# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestGro002CashFlowItemStructure(HiveFirmTestCase):
    """Червоні тести для GRO-002: Статті руху грошових коштів — структура: DocType Cash Flow Item."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "money"
            / "doctype"
            / "cash_flow_item"
            / "cash_flow_item.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Cash Flow Item' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.money.doctype.cash_flow_item.cash_flow_item"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "CashFlowItem controller is not implemented yet in "
                "beeone_app.money.doctype.cash_flow_item.cash_flow_item"
            ) from e

        cls = getattr(mod, "CashFlowItem", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'CashFlowItem' not found in "
                "beeone_app.money.doctype.cash_flow_item.cash_flow_item"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("beeone_app.tests.factories.money")
        except (ImportError, ModuleNotFoundError) as e:
            try:
                from beeone_app.tests.factories import make_cash_flow_item
                return make_cash_flow_item
            except (ImportError, ModuleNotFoundError, AttributeError):
                raise NotImplementedError(
                    "Factory 'make_cash_flow_item' is not implemented yet in "
                    "beeone_app.tests.factories.money"
                ) from e

        fn = getattr(mod, "make_cash_flow_item", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_cash_flow_item' not found in beeone_app.tests.factories.money"
            )
        return fn

    def _require_platform_desk(self) -> dict:
        try:
            mod = importlib.import_module("beeone_app.money.platform")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError("beeone_app.money.platform is not implemented yet") from e

        if not hasattr(mod, "DESK") or not getattr(mod, "DESK"):
            raise NotImplementedError("DESK is not defined or is empty in beeone_app.money.platform")
        return getattr(mod, "DESK")

    def _load_uk_translation_records(self) -> list[dict[str, str]]:
        csv_path = self._get_app_root() / "money" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return []
        records = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    rec = {
                        "source": row[0].strip(),
                        "translation": row[1].strip(),
                        "context": row[2].strip() if len(row) >= 3 else "",
                    }
                    records.append(rec)
        return records

    def _load_uk_translations(self) -> dict[str, str]:
        records = self._load_uk_translation_records()
        return {r["source"]: r["translation"] for r in records}

    # -------------------------------------------------------------------------
    # 1. test_doctype_fields (Вимога 1-2, AC1)
    # -------------------------------------------------------------------------
    def test_doctype_fields(self):
        """DocType має поля code, title, is_group, parent_item, direction, cash_flow_activity, comment, predefined_id, deletion_mark."""
        data = self._require_doctype_json()

        # Загальні атрибути DocType
        self.assertEqual(data.get("name"), "Cash Flow Item", "DocType name must be 'Cash Flow Item'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "money",
            "DocType module must be 'money' (or 'Money')",
        )

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_fieldnames = [
            "code",
            "title",
            "is_group",
            "parent_item",
            "direction",
            "cash_flow_activity",
            "comment",
            "predefined_id",
            "deletion_mark",
        ]
        for fieldname in expected_fieldnames:
            self.assertIn(
                fieldname,
                fields,
                f"Field '{fieldname}' must be defined in Cash Flow Item fields",
            )

        # 1. code: Data(9, reqd, read_only, unique)
        f_code = fields["code"]
        self.assertEqual(f_code.get("fieldtype"), "Data", "code must be Data")
        self.assertEqual(int(f_code.get("length") or 9), 9, "code length must be 9")
        self.assertTrue(bool(f_code.get("reqd")), "code must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_code.get("read_only")), "code must be read_only (read_only = 1)")
        self.assertTrue(bool(f_code.get("unique")), "code must be unique (unique = 1)")

        # 2. title: Data(100, reqd)
        f_title = fields["title"]
        self.assertEqual(f_title.get("fieldtype"), "Data", "title must be Data")
        self.assertEqual(int(f_title.get("length") or 100), 100, "title length must be 100")
        self.assertTrue(bool(f_title.get("reqd")), "title must be mandatory (reqd = 1)")

        # 3. is_group: Check(reqd)
        f_group = fields["is_group"]
        self.assertEqual(f_group.get("fieldtype"), "Check", "is_group must be Check")
        self.assertTrue(bool(f_group.get("reqd")), "is_group must be mandatory (reqd = 1)")

        # 4. parent_item: Link -> Cash Flow Item
        f_parent = fields["parent_item"]
        self.assertEqual(f_parent.get("fieldtype"), "Link", "parent_item must be Link")
        self.assertEqual(
            f_parent.get("options"),
            "Cash Flow Item",
            "parent_item options must link to 'Cash Flow Item'",
        )

        # 5. direction: Select
        f_dir = fields["direction"]
        self.assertEqual(f_dir.get("fieldtype"), "Select", "direction must be Select")

        # 6. cash_flow_activity: Select
        f_act = fields["cash_flow_activity"]
        self.assertEqual(f_act.get("fieldtype"), "Select", "cash_flow_activity must be Select")

        # 7. comment: Text
        f_comment = fields["comment"]
        self.assertIn(
            f_comment.get("fieldtype"),
            ("Text", "Small Text", "Long Text"),
            "comment must be of text type",
        )

        # 8. predefined_id: Data(40, read_only, hidden)
        f_pred = fields["predefined_id"]
        self.assertEqual(f_pred.get("fieldtype"), "Data", "predefined_id must be Data")
        self.assertEqual(int(f_pred.get("length") or 40), 40, "predefined_id length must be 40")
        self.assertTrue(bool(f_pred.get("read_only")), "predefined_id must be read_only")
        self.assertTrue(bool(f_pred.get("hidden")), "predefined_id must be hidden")

        # 9. deletion_mark: Check
        f_del = fields["deletion_mark"]
        self.assertEqual(f_del.get("fieldtype"), "Check", "deletion_mark must be Check")

    # -------------------------------------------------------------------------
    # 2. test_direction_options (Вимога 2, AC1, AC2)
    # -------------------------------------------------------------------------
    def test_direction_options(self):
        """Опції direction: порожнє, receipt, payment; підписи в uk: «Надходження», «Витрата», «Будь-який»."""
        data = self._require_doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        self.assertIn("direction", fields, "Field 'direction' must exist")

        f_dir = fields["direction"]
        raw_options = f_dir.get("options") or ""
        option_lines = [opt.strip() for opt in raw_options.split("\n")]

        self.assertIn("receipt", option_lines, "direction options must contain 'receipt'")
        self.assertIn("payment", option_lines, "direction options must contain 'payment'")

        # Порожнє значення: допустиме (перший рядок порожній, або в опціях є '', або поле не reqd)
        has_empty_option = (
            ("" in option_lines)
            or raw_options.startswith("\n")
            or not bool(f_dir.get("reqd"))
        )
        self.assertTrue(has_empty_option, "direction must permit an empty/unselected option ('Будь-який')")

        # Перевірка наявності перекладів у uk.csv: «Витрата» для payment, «Надходження», «Будь-який»
        records = self._load_uk_translation_records()
        uk_values = {r["translation"] for r in records}
        self.assertIn("Витрата", uk_values, "uk.csv must contain translation 'Витрата' (for payment)")
        self.assertIn("Надходження", uk_values, "uk.csv must contain translation 'Надходження' (for receipt)")
        self.assertIn("Будь-який", uk_values, "uk.csv must contain translation 'Будь-який' (for empty direction)")

    # -------------------------------------------------------------------------
    # 3. test_cash_flow_activity_options (Вимога 2, AC1)
    # -------------------------------------------------------------------------
    def test_cash_flow_activity_options(self):
        """Опції cash_flow_activity: operating, investing, financing (з GRO-001)."""
        data = self._require_doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        self.assertIn("cash_flow_activity", fields, "Field 'cash_flow_activity' must exist")

        f_act = fields["cash_flow_activity"]
        self.assertEqual(f_act.get("fieldtype"), "Select", "cash_flow_activity must be of type Select")

        raw_options = f_act.get("options") or ""
        act_options = [opt.strip() for opt in raw_options.splitlines() if opt.strip()]

        for expected in ("operating", "investing", "financing"):
            self.assertIn(
                expected,
                act_options,
                f"cash_flow_activity options must include '{expected}', got: {act_options}",
            )

        # Перевірка сумісності з enums підсистеми «гроші» (GRO-001)
        try:
            from beeone_app.money.enums import ids
            expected_ids = ids("cash_flow_activity")
            for eid in expected_ids:
                self.assertIn(
                    eid,
                    act_options,
                    f"cash_flow_activity must match GRO-001 enum value '{eid}'",
                )
        except (ImportError, KeyError):
            pass

    # -------------------------------------------------------------------------
    # 4. test_is_tree_and_title_field (Вимога 1, AC1)
    # -------------------------------------------------------------------------
    def test_is_tree_and_title_field(self):
        """is_tree істина, nsm_parent_field == 'parent_item', title_field == 'title', пошукові поля title і code."""
        data = self._require_doctype_json()

        self.assertTrue(
            bool(data.get("is_tree")),
            "DocType 'Cash Flow Item' must have is_tree = 1",
        )
        self.assertEqual(
            data.get("nsm_parent_field"),
            "parent_item",
            "nsm_parent_field must be 'parent_item'",
        )
        self.assertEqual(
            data.get("title_field"),
            "title",
            "title_field must be 'title'",
        )

        search_fields_raw = data.get("search_fields") or ""
        search_fields = [s.strip() for s in search_fields_raw.split(",") if s.strip()]
        self.assertIn(
            "title",
            search_fields,
            f"search_fields must include 'title', got: '{search_fields_raw}'",
        )
        self.assertIn(
            "code",
            search_fields,
            f"search_fields must include 'code', got: '{search_fields_raw}'",
        )

    # -------------------------------------------------------------------------
    # 5. test_class_and_no_child_tables (Вимога 1, AC1)
    # -------------------------------------------------------------------------
    def test_class_and_no_child_tables(self):
        """Клас CashFlowItem наслідує HiveFirmCatalog, табличних частин немає, не submittable."""
        data = self._require_doctype_json()

        self.assertFalse(
            bool(data.get("is_submittable")),
            "DocType 'Cash Flow Item' must not be submittable (is_submittable = 0)",
        )

        child_tables = [
            f for f in data.get("fields", []) if f.get("fieldtype") == "Table"
        ]
        self.assertEqual(
            len(child_tables),
            0,
            f"Cash Flow Item must have no child tables, found: {child_tables}",
        )

        controller_cls = self._require_controller_class()
        self.assertEqual(
            controller_cls.__name__,
            "CashFlowItem",
            "Controller class name must be 'CashFlowItem'",
        )

        try:
            from beeone_app.core.catalog import HiveFirmCatalog
            is_catalog_subclass = issubclass(controller_cls, HiveFirmCatalog)
        except (ImportError, ModuleNotFoundError):
            base_names = [base.__name__ for base in controller_cls.__mro__]
            is_catalog_subclass = "HiveFirmCatalog" in base_names

        self.assertTrue(
            is_catalog_subclass,
            "CashFlowItem must inherit from HiveFirmCatalog",
        )

    # -------------------------------------------------------------------------
    # 6. test_code_autonumber (Вимога 3, AC2)
    # -------------------------------------------------------------------------
    def test_code_autonumber(self):
        """Автонумерація code: перша стаття отримує code == '000000001', друга '000000002'; довжина 9 знаків."""
        make_cash_flow_item = self._require_factory()

        item1 = make_cash_flow_item(title="Оренда офісу", direction="payment")
        self.assertIsNotNone(item1, "make_cash_flow_item returned None for item1")
        code1 = getattr(item1, "code", None) or (
            item1.get("code") if isinstance(item1, dict) else None
        )
        self.assertIsNotNone(code1, "First cash flow item must have 'code'")
        code1_str = str(code1).strip()
        self.assertEqual(len(code1_str), 9, f"code must be 9 characters long, got '{code1_str}'")
        self.assertTrue(code1_str.isdigit(), f"code must be numeric digits, got '{code1_str}'")

        item2 = make_cash_flow_item(title="Оплата від покупця", direction="receipt")
        self.assertIsNotNone(item2, "make_cash_flow_item returned None for item2")
        code2 = getattr(item2, "code", None) or (
            item2.get("code") if isinstance(item2, dict) else None
        )
        self.assertIsNotNone(code2, "Second cash flow item must have 'code'")
        code2_str = str(code2).strip()
        self.assertEqual(len(code2_str), 9, f"code must be 9 characters long, got '{code2_str}'")
        self.assertTrue(code2_str.isdigit(), f"code must be numeric digits, got '{code2_str}'")

        self.assertNotEqual(code1_str, code2_str, "Generated codes must be unique")

        # Перевірка послідовності лічильника (наступний номер = попередній + 1)
        diff = int(code2_str) - int(code1_str)
        self.assertEqual(
            diff,
            1,
            f"Consecutive items must have sequential codes: got '{code1_str}' and '{code2_str}'",
        )

        # Якщо створюється з початкового стану лічильника
        if int(code1_str) == 1:
            self.assertEqual(code1_str, "000000001")
            self.assertEqual(code2_str, "000000002")

    # -------------------------------------------------------------------------
    # 7. test_permissions_matrix (Вимога 4, AC1)
    # -------------------------------------------------------------------------
    def test_permissions_matrix(self):
        """Матриця прав: Бухгалтер-обліковець і Керівник — read/create/write; Касир і Менеджер з продажу — read; Адміністратор — усе."""
        data = self._require_doctype_json()

        permissions = data.get("permissions", [])
        self.assertTrue(
            bool(permissions),
            "permissions array must be defined in Cash Flow Item doctype JSON",
        )

        perms_by_role: dict[str, dict] = {
            p.get("role"): p for p in permissions if p.get("role")
        }

        # 1. Адміністратор (read, create, write, delete)
        admin_roles = {"Адміністратор", "Administrator", "System Manager"}
        admin_found = [r for r in admin_roles if r in perms_by_role]
        self.assertTrue(
            len(admin_found) > 0,
            f"Admin role from {admin_roles} must be present in permissions. Found: {list(perms_by_role.keys())}",
        )
        admin_perm = perms_by_role[admin_found[0]]
        self.assertTrue(bool(admin_perm.get("read")), "Admin must have read permission")
        self.assertTrue(bool(admin_perm.get("create")), "Admin must have create permission")
        self.assertTrue(bool(admin_perm.get("write")), "Admin must have write permission")
        self.assertTrue(bool(admin_perm.get("delete")), "Admin must have delete permission")

        # 2. Бухгалтер-обліковець (read, create, write; delete заборонено)
        self.assertIn(
            "Бухгалтер-обліковець",
            perms_by_role,
            "Role 'Бухгалтер-обліковець' must be defined in permissions",
        )
        buh_perm = perms_by_role["Бухгалтер-обліковець"]
        self.assertTrue(bool(buh_perm.get("read")), "Бухгалтер-обліковець must have read")
        self.assertTrue(bool(buh_perm.get("create")), "Бухгалтер-обліковець must have create")
        self.assertTrue(bool(buh_perm.get("write")), "Бухгалтер-обліковець must have write")
        self.assertFalse(
            bool(buh_perm.get("delete")),
            "Бухгалтер-обліковець must NOT have physical delete permission",
        )

        # 3. Керівник (read, create, write; delete заборонено)
        self.assertIn(
            "Керівник",
            perms_by_role,
            "Role 'Керівник' must be defined in permissions",
        )
        boss_perm = perms_by_role["Керівник"]
        self.assertTrue(bool(boss_perm.get("read")), "Керівник must have read")
        self.assertTrue(bool(boss_perm.get("create")), "Керівник must have create")
        self.assertTrue(bool(boss_perm.get("write")), "Керівник must have write")
        self.assertFalse(
            bool(boss_perm.get("delete")),
            "Керівник must NOT have physical delete permission",
        )

        # 4. Касир (лише read)
        self.assertIn(
            "Касир",
            perms_by_role,
            "Role 'Касир' must be defined in permissions",
        )
        cashier_perm = perms_by_role["Касир"]
        self.assertTrue(bool(cashier_perm.get("read")), "Касир must have read")
        self.assertFalse(bool(cashier_perm.get("create")), "Касир must NOT have create")
        self.assertFalse(bool(cashier_perm.get("write")), "Касир must NOT have write")
        self.assertFalse(bool(cashier_perm.get("delete")), "Касир must NOT have delete")

        # 5. Менеджер з продажу (лише read)
        self.assertIn(
            "Менеджер з продажу",
            perms_by_role,
            "Role 'Менеджер з продажу' must be defined in permissions",
        )
        sales_perm = perms_by_role["Менеджер з продажу"]
        self.assertTrue(bool(sales_perm.get("read")), "Менеджер з продажу must have read")
        self.assertFalse(bool(sales_perm.get("create")), "Менеджер з продажу must NOT have create")
        self.assertFalse(bool(sales_perm.get("write")), "Менеджер з продажу must NOT have write")
        self.assertFalse(bool(sales_perm.get("delete")), "Менеджер з продажу must NOT have delete")

    # -------------------------------------------------------------------------
    # 8. test_desk_registration (Вимога 5, AC2)
    # -------------------------------------------------------------------------
    def test_desk_registration(self):
        """Cash Flow Item зареєстровано у DESK модуля money у platform.py."""
        desk = self._require_platform_desk()

        self.assertIn(
            "money",
            desk,
            f"'money' section must be defined in DESK in beeone_app/money/platform.py. Found keys: {list(desk.keys())}",
        )

        money_desk = desk["money"]
        if isinstance(money_desk, (list, tuple)):
            items = money_desk
        elif isinstance(money_desk, dict):
            items = money_desk.get("commands", money_desk.get("items", []))
        else:
            self.fail(f"Unexpected DESK['money'] type: {type(money_desk)}")

        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in items
        ]
        self.assertIn(
            "Cash Flow Item",
            str_items,
            f"'Cash Flow Item' not found in DESK['money']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 9. test_factory_make_cash_flow_item (Вимога 6, AC2)
    # -------------------------------------------------------------------------
    def test_factory_make_cash_flow_item(self):
        """Фабрика make_cash_flow_item створює елемент з code або групу без direction."""
        make_cash_flow_item = self._require_factory()

        # 1. Елемент: make_cash_flow_item(title='Оренда', direction='payment')
        item = make_cash_flow_item(title="Оренда", direction="payment")
        self.assertIsNotNone(item, "make_cash_flow_item(title='Оренда', direction='payment') returned None")

        item_title = getattr(item, "title", None) or (
            item.get("title") if isinstance(item, dict) else None
        )
        item_dir = getattr(item, "direction", None) or (
            item.get("direction") if isinstance(item, dict) else None
        )
        item_code = getattr(item, "code", None) or (
            item.get("code") if isinstance(item, dict) else None
        )
        item_is_group = getattr(item, "is_group", None) or (
            item.get("is_group") if isinstance(item, dict) else None
        )

        self.assertEqual(item_title, "Оренда")
        self.assertEqual(item_dir, "payment")
        self.assertTrue(bool(item_code), "Saved item must have a non-empty 'code'")
        self.assertFalse(bool(item_is_group), "Item must have is_group=False")

        # 2. Група: make_cash_flow_item(title='Група', is_group=True)
        group = make_cash_flow_item(title="Група", is_group=True)
        self.assertIsNotNone(group, "make_cash_flow_item(title='Група', is_group=True) returned None")

        group_title = getattr(group, "title", None) or (
            group.get("title") if isinstance(group, dict) else None
        )
        group_dir = getattr(group, "direction", None) or (
            group.get("direction") if isinstance(group, dict) else None
        )
        group_is_group = getattr(group, "is_group", None) or (
            group.get("is_group") if isinstance(group, dict) else None
        )

        self.assertEqual(group_title, "Група")
        self.assertTrue(bool(group_is_group), "Group must have is_group=True (or 1)")
        self.assertFalse(
            bool(group_dir),
            f"Group must not have direction set, got '{group_dir}'",
        )

        # 3. Підпорядкування групі через parent_item
        group_name = getattr(group, "name", None) or (
            group.get("name") if isinstance(group, dict) else None
        )
        child = make_cash_flow_item(
            title="Оренда складу",
            direction="payment",
            parent_item=group_name or "Група",
        )
        child_parent = getattr(child, "parent_item", None) or (
            child.get("parent_item") if isinstance(child, dict) else None
        )
        self.assertTrue(bool(child_parent), "Child item must retain parent_item reference")

    # -------------------------------------------------------------------------
    # 10. test_titles_uk (Вимога 7, AC2)
    # -------------------------------------------------------------------------
    def test_titles_uk(self):
        """DocType підписаний «Статті руху грошових коштів» / «Стаття руху грошових коштів», direction — «Вид руху», cash_flow_activity — «Вид діяльності»."""
        records = self._load_uk_translation_records()
        self.assertTrue(
            bool(records),
            "beeone_app/money/translations/uk.csv must exist and have records",
        )

        # Перевірка 3 колонок: source, translation, context. Frappe шукає переклад за контекстом DocType (0ab259d4),
        # тож контекст рядка Cash Flow Item — модуль 'money' або наявний DocType; «Витрата» — лише в Cash Flow Item.
        data = self._require_doctype_json()
        own = {"Cash Flow Item", "Cash Flow Items"}
        for field in data.get("fields", []):
            own.update(filter(None, (field.get("fieldname"), field.get("label"))))
            if field.get("fieldtype") == "Select":
                own.update(filter(None, (field.get("options") or "").split("\n")))
        own_rows = [rec for rec in records if rec.get("context") and rec["source"] in own]
        self.assertTrue(own_rows, "uk.csv must have context rows of Cash Flow Item")
        for rec in own_rows:
            self.assertTrue(
                rec["context"] == "money" or frappe.db.exists("DocType", rec["context"]),
                f"context must be 'money' or a DocType: {rec}",
            )
            if rec["source"] == "payment" and rec["translation"] == "Витрата":
                self.assertEqual(rec["context"], "Cash Flow Item", str(rec))
        self.assertIn(
            {"source": "payment", "translation": "Витрата", "context": "Cash Flow Item"},
            records,
            "the option 'payment' of Cash Flow Item.direction must be «Витрата» in its DocType context",
        )

        trans_map = {r["source"]: r["translation"] for r in records}

        # 1. DocType translation: «Стаття руху грошових коштів» або «Статті руху грошових коштів»
        has_doctype_title = False
        doctype_keys = ["Cash Flow Item", "Cash Flow Items"]
        for key in doctype_keys:
            if key in trans_map and trans_map[key] in (
                "Стаття руху грошових коштів",
                "Статті руху грошових коштів",
            ):
                has_doctype_title = True
                break

        self.assertTrue(
            has_doctype_title,
            "DocType 'Cash Flow Item' / 'Cash Flow Items' must be translated as "
            "'Стаття руху грошових коштів' or 'Статті руху грошових коштів' in uk.csv",
        )

        # 2. direction -> «Вид руху»
        dir_keys = ["direction", "Direction"]
        has_dir_title = any(trans_map.get(k) == "Вид руху" for k in dir_keys)
        self.assertTrue(
            has_dir_title,
            "Field 'direction' / 'Direction' must be translated as 'Вид руху' in uk.csv",
        )

        # 3. cash_flow_activity -> «Вид діяльності»
        act_keys = ["cash_flow_activity", "Cash Flow Activity"]
        has_act_title = any(trans_map.get(k) == "Вид діяльності" for k in act_keys)
        self.assertTrue(
            has_act_title,
            "Field 'cash_flow_activity' / 'Cash Flow Activity' must be translated as 'Вид діяльності' in uk.csv",
        )
