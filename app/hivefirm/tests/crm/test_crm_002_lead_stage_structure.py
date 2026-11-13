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
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestCrm002LeadStageStructure(HiveFirmTestCase):
    """Червоні тести для CRM-002: Етапи воронки продажів — структура: DocType Lead Stage."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "crm"
            / "doctype"
            / "lead_stage"
            / "lead_stage.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Lead Stage' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.crm.doctype.lead_stage.lead_stage"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "LeadStage controller is not implemented yet in hivefirm.crm.doctype.lead_stage.lead_stage"
            ) from e

        cls = getattr(mod, "LeadStage", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'LeadStage' not found in hivefirm.crm.doctype.lead_stage.lead_stage"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("hivefirm.tests.factories.crm")
        except (ImportError, ModuleNotFoundError) as e:
            try:
                from hivefirm.tests.factories import make_lead_stage
                return make_lead_stage
            except (ImportError, ModuleNotFoundError, AttributeError):
                raise NotImplementedError(
                    "Factory 'make_lead_stage' is not implemented yet in hivefirm.tests.factories.crm"
                ) from e

        fn = getattr(mod, "make_lead_stage", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_lead_stage' not found in hivefirm.tests.factories.crm"
            )
        return fn

    def _require_platform_desk(self) -> dict:
        try:
            mod = importlib.import_module("hivefirm.crm.platform")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError("hivefirm.crm.platform is not implemented yet") from e

        if not hasattr(mod, "DESK") or not getattr(mod, "DESK"):
            raise NotImplementedError("DESK is not defined or is empty in hivefirm.crm.platform")
        return getattr(mod, "DESK")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "crm" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    # -------------------------------------------------------------------------
    # 1. test_lead_stage_fields (Вимога 1-2, AC1, специфікація CRM-002)
    # -------------------------------------------------------------------------
    def test_lead_stage_fields(self):
        """DocType Lead Stage містить обов'язкові поля: title, stage_order, stage_type, color, deletion_mark."""
        data = self._require_doctype_json()

        # Загальні параметри DocType
        self.assertEqual(
            data.get("name"), "Lead Stage", "DocType name must be 'Lead Stage'"
        )
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "crm",
            "DocType module must be 'crm' (or 'CRM')",
        )
        self.assertFalse(
            bool(data.get("is_submittable")),
            "DocType 'Lead Stage' must not be submittable (is_submittable = 0)",
        )

        # Перевірка базового класу контролера LeadStage(HiveFirmCatalog)
        controller_cls = self._require_controller_class()
        try:
            from hivefirm.core.catalog import HiveFirmCatalog
            self.assertTrue(
                issubclass(controller_cls, HiveFirmCatalog),
                "LeadStage must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError):
            base_names = [base.__name__ for base in controller_cls.__mro__]
            self.assertIn(
                "HiveFirmCatalog",
                base_names,
                "LeadStage must inherit from HiveFirmCatalog",
            )

        # Отримуємо словник полів
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_fields = [
            "title",
            "stage_order",
            "stage_type",
            "color",
            "deletion_mark",
        ]
        for fieldname in expected_fields:
            self.assertIn(
                fieldname,
                fields,
                f"Field '{fieldname}' must be defined in Lead Stage fields",
            )

        # 1. title: Data(50, обов'язкове)
        f_title = fields["title"]
        self.assertEqual(f_title.get("fieldtype"), "Data", "title must be of type Data")
        self.assertEqual(int(f_title.get("length") or 50), 50, "title length must be 50")
        self.assertTrue(bool(f_title.get("reqd")), "title must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_title.get("in_list_view")), "title must be visible in list view")

        # 2. stage_order: Int (обов'язкове)
        f_order = fields["stage_order"]
        self.assertEqual(f_order.get("fieldtype"), "Int", "stage_order must be of type Int")
        self.assertTrue(bool(f_order.get("reqd")), "stage_order must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_order.get("in_list_view")), "stage_order must be visible in list view")

        # 3. stage_type: Select (in_progress, won, lost)
        f_type = fields["stage_type"]
        self.assertEqual(f_type.get("fieldtype"), "Select", "stage_type must be of type Select")
        self.assertTrue(bool(f_type.get("reqd")), "stage_type must be mandatory (reqd = 1)")
        raw_options = f_type.get("options") or ""
        type_options = [opt.strip() for opt in raw_options.splitlines() if opt.strip()]
        self.assertIn(
            "in_progress",
            type_options,
            f"stage_type options must include 'in_progress', got: {type_options}",
        )
        self.assertIn(
            "won",
            type_options,
            f"stage_type options must include 'won', got: {type_options}",
        )
        self.assertIn(
            "lost",
            type_options,
            f"stage_type options must include 'lost', got: {type_options}",
        )
        self.assertTrue(bool(f_type.get("in_list_view")), "stage_type must be visible in list view")

        # 4. color: Data(20)
        f_color = fields["color"]
        self.assertEqual(f_color.get("fieldtype"), "Data", "color must be of type Data")
        self.assertEqual(int(f_color.get("length") or 20), 20, "color length must be 20")
        self.assertFalse(bool(f_color.get("reqd")), "color must not be mandatory")

        # 5. deletion_mark: Check
        f_del = fields["deletion_mark"]
        self.assertEqual(f_del.get("fieldtype"), "Check", "deletion_mark must be of type Check")
        self.assertTrue(bool(f_del.get("hidden")), "deletion_mark must be hidden")

    # -------------------------------------------------------------------------
    # 2. test_title_and_search_fields (Вимога 1, AC1)
    # -------------------------------------------------------------------------
    def test_title_and_search_fields(self):
        """title_field = title; search_fields містить title."""
        data = self._require_doctype_json()

        self.assertEqual(
            data.get("title_field"),
            "title",
            "title_field must be 'title'",
        )

        search_fields_raw = data.get("search_fields", "")
        search_fields = [s.strip() for s in search_fields_raw.split(",") if s.strip()]
        self.assertIn(
            "title",
            search_fields,
            f"search_fields must include 'title', got: '{search_fields_raw}'",
        )

    # -------------------------------------------------------------------------
    # 3. test_roles_permissions (Вимога 1, docs/crm/етапи-воронки.md)
    # -------------------------------------------------------------------------
    def test_roles_permissions(self):
        """Перевірка прав доступу: читання для всіх ролей CRM, зміна для Керівник та Адміністратор."""
        data = self._require_doctype_json()

        permissions = data.get("permissions", [])
        self.assertTrue(
            bool(permissions),
            "permissions array must be defined in Lead Stage doctype JSON",
        )

        perms_by_role: dict[str, dict] = {}
        for p in permissions:
            role = p.get("role")
            if role:
                perms_by_role[role] = p

        # Керівник / Адміністратор має повні права або права на створення і редагування
        admin_roles = {
            "Адміністратор",
            "Administrator",
            "System Manager",
            "Керівник",
        }
        matching_roles = [r for r in admin_roles if r in perms_by_role]
        self.assertTrue(
            len(matching_roles) > 0,
            f"At least one admin or director role {admin_roles} must be in permissions. Found: {list(perms_by_role.keys())}",
        )

        # Перевірка наявності ролі з правами запису (create, write)
        has_write_role = any(
            bool(p.get("write")) and bool(p.get("create")) for p in permissions
        )
        self.assertTrue(
            has_write_role,
            "At least one role must have write and create permissions on Lead Stage",
        )

        # Роль Менеджер з продажу (або Sales User / Manager): читання дозволено, зміна заборонена
        sales_roles = {"Менеджер з продажу", "Sales User", "Sales Manager"}
        sales_role_found = None
        for sr in sales_roles:
            if sr in perms_by_role:
                sales_role_found = sr
                break

        if sales_role_found:
            sales_perm = perms_by_role[sales_role_found]
            self.assertTrue(
                bool(sales_perm.get("read")),
                f"{sales_role_found} must have read permission",
            )
            self.assertFalse(
                bool(sales_perm.get("write")),
                f"{sales_role_found} must NOT have write permission",
            )
            self.assertFalse(
                bool(sales_perm.get("create")),
                f"{sales_role_found} must NOT have create permission",
            )
            self.assertFalse(
                bool(sales_perm.get("delete")),
                f"{sales_role_found} must NOT have delete permission",
            )

    # -------------------------------------------------------------------------
    # 4. test_desk_entry (Вимога 4, AC2)
    # -------------------------------------------------------------------------
    def test_desk_entry(self):
        """Lead Stage зареєстровано у DESK модуля crm: DESK = {"crm": ["Lead Stage"]}."""
        desk = self._require_platform_desk()

        self.assertIn(
            "crm",
            desk,
            f"'crm' section must be defined in DESK in hivefirm/crm/platform.py. Found keys: {list(desk.keys())}",
        )

        crm_desk = desk["crm"]
        if isinstance(crm_desk, dict):
            items = crm_desk.get("commands", crm_desk.get("items", []))
        elif isinstance(crm_desk, (list, tuple)):
            items = crm_desk
        else:
            self.fail(f"Unexpected DESK['crm'] structure type: {type(crm_desk)}")

        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in items
        ]
        self.assertIn(
            "Lead Stage",
            str_items,
            f"'Lead Stage' not found in DESK['crm']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 5. test_factory_make_stage (Вимога 3, AC2, специфікація CRM-002)
    # -------------------------------------------------------------------------
    def test_factory_make_stage(self):
        """Фабрика make_lead_stage(**values) створює етап воронки."""
        make_lead_stage = self._require_factory()

        # 1. Створення зі значеннями за замовчуванням
        stage1 = make_lead_stage()
        self.assertIsNotNone(stage1, "make_lead_stage() returned None")

        stage1_title = getattr(stage1, "title", None) or (
            stage1.get("title") if isinstance(stage1, dict) else None
        )
        stage1_order = getattr(stage1, "stage_order", None) or (
            stage1.get("stage_order") if isinstance(stage1, dict) else None
        )
        stage1_type = getattr(stage1, "stage_type", None) or (
            stage1.get("stage_type") if isinstance(stage1, dict) else None
        )

        self.assertTrue(bool(stage1_title), "stage1 must have a non-empty 'title'")
        self.assertIsNotNone(stage1_order, "stage1 must have 'stage_order'")
        self.assertIn(
            stage1_type,
            ("in_progress", "won", "lost"),
            f"stage1 stage_type must be in ('in_progress', 'won', 'lost'), got '{stage1_type}'",
        )

        # 2. Двічі підряд створює два записи з різними назвами
        stage2 = make_lead_stage()
        self.assertIsNotNone(stage2, "second make_lead_stage() returned None")
        stage2_title = getattr(stage2, "title", None) or (
            stage2.get("title") if isinstance(stage2, dict) else None
        )
        self.assertNotEqual(
            stage1_title,
            stage2_title,
            f"make_lead_stage() must generate unique titles: got '{stage1_title}' for both",
        )

        # 3. Перевірка передачі власних параметрів
        custom_title = f"Qualification {stage1_title}"
        stage3 = make_lead_stage(
            title=custom_title,
            stage_order=2,
            stage_type="in_progress",
            color="#2196f3",
        )
        stage3_title = getattr(stage3, "title", None) or (
            stage3.get("title") if isinstance(stage3, dict) else None
        )
        stage3_order = getattr(stage3, "stage_order", None) or (
            stage3.get("stage_order") if isinstance(stage3, dict) else None
        )
        stage3_type = getattr(stage3, "stage_type", None) or (
            stage3.get("stage_type") if isinstance(stage3, dict) else None
        )
        stage3_color = getattr(stage3, "color", None) or (
            stage3.get("color") if isinstance(stage3, dict) else None
        )

        self.assertEqual(stage3_title, custom_title)
        self.assertEqual(int(stage3_order), 2)
        self.assertEqual(stage3_type, "in_progress")
        self.assertEqual(stage3_color, "#2196f3")

        # 4. Перевірка створення фінальних етапів (won, lost)
        won_stage = make_lead_stage(
            title=f"Won {stage2_title}",
            stage_order=100,
            stage_type="won",
            color="#4caf50",
        )
        won_type = getattr(won_stage, "stage_type", None) or (
            won_stage.get("stage_type") if isinstance(won_stage, dict) else None
        )
        self.assertEqual(won_type, "won")

        lost_stage = make_lead_stage(
            title=f"Lost {stage2_title}",
            stage_order=101,
            stage_type="lost",
            color="#f44336",
        )
        lost_type = getattr(lost_stage, "stage_type", None) or (
            lost_stage.get("stage_type") if isinstance(lost_stage, dict) else None
        )
        self.assertEqual(lost_type, "lost")

    # -------------------------------------------------------------------------
    # 6. test_translations (Вимога 5, AC2)
    # -------------------------------------------------------------------------
    def test_translations(self):
        """Переклади назви DocType і полів українською наявні в hivefirm/crm/translations/uk.csv."""
        translations = self._load_uk_translations()

        # DocType translation
        self.assertIn(
            "Lead Stage",
            translations,
            "'Lead Stage' must be translated into Ukrainian in hivefirm/crm/translations/uk.csv",
        )
        self.assertTrue(
            bool(translations["Lead Stage"].strip()),
            "Translation for 'Lead Stage' must not be empty",
        )

        # Field labels translations
        field_translations_to_check = [
            ("Title", "title"),
            ("Stage Order", "stage_order"),
            ("Stage Type", "stage_type"),
            ("Color", "color"),
            ("Deletion Mark", "deletion_mark"),
        ]

        missing_fields = []
        for label, fieldname in field_translations_to_check:
            if label not in translations and fieldname not in translations:
                missing_fields.append(f"{label} ({fieldname})")

        self.assertEqual(
            missing_fields,
            [],
            f"Missing field translations in hivefirm/crm/translations/uk.csv: {missing_fields}",
        )

    # -------------------------------------------------------------------------
    # 7. test_lead_stage_validation (Вимоги 1-2, AC1)
    # -------------------------------------------------------------------------
    def test_lead_stage_validation(self):
        """Валідація обов'язкових полів (title, stage_order) у контролері LeadStage."""
        controller_cls = self._require_controller_class()

        # 1. Без title — має викликати помилку валідації
        doc_no_title = controller_cls(
            {
                "doctype": "Lead Stage",
                "stage_order": 1,
                "stage_type": "in_progress",
            }
        )
        with self.assertRaises(Exception, msg="LeadStage.validate() must reject document without title"):
            doc_no_title.validate()

        # 2. Без stage_order — має викликати помилку валідації
        doc_no_order = controller_cls(
            {
                "doctype": "Lead Stage",
                "title": "Qualification",
                "stage_type": "in_progress",
            }
        )
        with self.assertRaises(Exception, msg="LeadStage.validate() must reject document without stage_order"):
            doc_no_order.validate()

        # 3. Валідний документ — проходить валідацію
        doc_valid = controller_cls(
            {
                "doctype": "Lead Stage",
                "title": "Qualification",
                "stage_order": 1,
                "stage_type": "in_progress",
            }
        )
        try:
            doc_valid.validate()
        except Exception as e:
            self.fail(f"LeadStage.validate() raised unexpected exception on valid document: {e}")
