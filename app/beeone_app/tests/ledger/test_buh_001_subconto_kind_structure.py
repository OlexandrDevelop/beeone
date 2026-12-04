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


class TestBuh001SubcontoKindStructure(HiveFirmTestCase):
    """Червоні тести для BUH-001: Види субконто — створення DocType «Subconto Kind»."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "ledger"
            / "doctype"
            / "subconto_kind"
            / "subconto_kind.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Subconto Kind' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.ledger.doctype.subconto_kind.subconto_kind"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "SubcontoKind controller is not implemented yet in beeone_app.ledger.doctype.subconto_kind.subconto_kind"
            ) from e

        cls = getattr(mod, "SubcontoKind", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'SubcontoKind' not found in beeone_app.ledger.doctype.subconto_kind.subconto_kind"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("beeone_app.tests.factories.ledger")
        except (ImportError, ModuleNotFoundError) as e:
            # Fallback to general factories package if registered there
            try:
                from beeone_app.tests.factories import make_subconto_kind
                return make_subconto_kind
            except (ImportError, ModuleNotFoundError, AttributeError):
                raise NotImplementedError(
                    "Factory 'make_subconto_kind' is not implemented yet in beeone_app.tests.factories.ledger"
                ) from e

        fn = getattr(mod, "make_subconto_kind", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_subconto_kind' not found in beeone_app.tests.factories.ledger"
            )
        return fn

    def _require_platform_desk(self) -> dict:
        try:
            mod = importlib.import_module("beeone_app.ledger.platform")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError("beeone_app.ledger.platform is not implemented yet") from e

        if not hasattr(mod, "DESK") or not getattr(mod, "DESK"):
            raise NotImplementedError("DESK is not defined or is empty in beeone_app.ledger.platform")
        return getattr(mod, "DESK")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "ledger" / "translations" / "uk.csv"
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
    # 1. test_doctype_fields
    # -------------------------------------------------------------------------
    def test_doctype_fields(self):
        """DocType має поля kind_name, reference_doctype, is_dynamic, allowed_doctypes, is_predefined, deletion_mark з типами з опису."""
        data = self._require_doctype_json()

        # Загальні параметри DocType
        self.assertEqual(data.get("name"), "Subconto Kind", "DocType name must be 'Subconto Kind'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "ledger",
            "DocType module must be 'ledger' (or 'Ledger')",
        )
        self.assertEqual(
            data.get("autoname"),
            "prompt",
            "autoname must be 'prompt' (користувач вводить код вручну)",
        )
        self.assertFalse(
            bool(data.get("is_submittable")),
            "DocType 'Subconto Kind' must not be submittable",
        )

        # Перевірка базового класу контролера SubcontoKind(HiveFirmCatalog)
        controller_cls = self._require_controller_class()
        from beeone_app.core.catalog import HiveFirmCatalog
        self.assertTrue(
            issubclass(controller_cls, HiveFirmCatalog),
            "SubcontoKind must inherit from HiveFirmCatalog",
        )

        # Перевірка наявності полів та їх типів
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_fields = [
            "kind_name",
            "reference_doctype",
            "is_dynamic",
            "allowed_doctypes",
            "is_predefined",
            "deletion_mark",
        ]
        for fieldname in expected_fields:
            self.assertIn(
                fieldname,
                fields,
                f"Field '{fieldname}' must be defined in Subconto Kind fields",
            )

        # kind_name: Data 100, reqd, unique, in_list_view
        f_kind = fields["kind_name"]
        self.assertEqual(f_kind.get("fieldtype"), "Data", "kind_name must be of type Data")
        self.assertEqual(int(f_kind.get("length") or 100), 100, "kind_name length must be 100")
        self.assertTrue(bool(f_kind.get("reqd")), "kind_name must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_kind.get("unique")), "kind_name must be unique (unique = 1)")
        self.assertTrue(bool(f_kind.get("in_list_view")), "kind_name must be visible in list view")

        # reference_doctype: Link to DocType, in_list_view
        f_ref = fields["reference_doctype"]
        self.assertEqual(f_ref.get("fieldtype"), "Link", "reference_doctype must be of type Link")
        self.assertEqual(
            f_ref.get("options"), "DocType", "reference_doctype options must link to 'DocType'"
        )
        self.assertTrue(
            bool(f_ref.get("in_list_view")), "reference_doctype must be visible in list view"
        )

        # is_dynamic: Check, default 0, in_list_view
        f_dyn = fields["is_dynamic"]
        self.assertEqual(f_dyn.get("fieldtype"), "Check", "is_dynamic must be of type Check")
        self.assertEqual(
            str(f_dyn.get("default", "0")).strip(), "0", "is_dynamic default must be 0"
        )
        self.assertTrue(bool(f_dyn.get("in_list_view")), "is_dynamic must be visible in list view")

        # allowed_doctypes: Small Text or Text
        f_allowed = fields["allowed_doctypes"]
        self.assertIn(
            f_allowed.get("fieldtype"),
            ("Small Text", "Text"),
            "allowed_doctypes must be of type Small Text or Text",
        )

        # is_predefined: Check, hidden
        f_pred = fields["is_predefined"]
        self.assertEqual(f_pred.get("fieldtype"), "Check", "is_predefined must be of type Check")
        self.assertTrue(bool(f_pred.get("hidden")), "is_predefined must be hidden")

        # deletion_mark: Check, hidden
        f_del = fields["deletion_mark"]
        self.assertEqual(f_del.get("fieldtype"), "Check", "deletion_mark must be of type Check")
        self.assertTrue(bool(f_del.get("hidden")), "deletion_mark must be hidden")

        # Сортування списку за kind_name
        self.assertEqual(
            data.get("sort_field"),
            "kind_name",
            "List sorting must be by 'kind_name' (sort_field = 'kind_name')",
        )

    # -------------------------------------------------------------------------
    # 2. test_reference_doctype_mandatory_when_not_dynamic
    # -------------------------------------------------------------------------
    def test_reference_doctype_mandatory_when_not_dynamic(self):
        """is_dynamic = 0 — reference_doctype обов'язкове; is_dynamic = 1 — обов'язкове allowed_doctypes."""
        data = self._require_doctype_json()
        controller_cls = self._require_controller_class()

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        f_ref = fields.get("reference_doctype", {})
        f_allowed = fields.get("allowed_doctypes", {})

        # Перевірка declarative mandatory_depends_on в JSON, якщо налаштовано через схему
        ref_mandatory_cond = f_ref.get("mandatory_depends_on", "")
        allowed_mandatory_cond = f_allowed.get("mandatory_depends_on", "")

        has_declarative_rules = bool(
            ("is_dynamic" in ref_mandatory_cond) and ("is_dynamic" in allowed_mandatory_cond)
        )

        # Перевірка програмної валідації в контролері SubcontoKind
        # Створюємо екземпляр документа і викликаємо validate()
        doc_non_dyn_empty = controller_cls(
            {
                "doctype": "Subconto Kind",
                "name": "test_non_dyn",
                "kind_name": "Test Non Dyn",
                "is_dynamic": 0,
                "reference_doctype": None,
                "allowed_doctypes": None,
            }
        )

        # Перевірка 1: is_dynamic = 0 без reference_doctype має бути невалідним
        non_dyn_failed = False
        try:
            doc_non_dyn_empty.validate()
        except Exception:
            non_dyn_failed = True

        doc_dyn_empty = controller_cls(
            {
                "doctype": "Subconto Kind",
                "name": "test_dyn",
                "kind_name": "Test Dyn",
                "is_dynamic": 1,
                "reference_doctype": None,
                "allowed_doctypes": None,
            }
        )

        # Перевірка 2: is_dynamic = 1 без allowed_doctypes має бути невалідним
        dyn_failed = False
        try:
            doc_dyn_empty.validate()
        except Exception:
            dyn_failed = True

        # Валідні варіанти:
        # a) is_dynamic = 0 з reference_doctype
        doc_non_dyn_valid = controller_cls(
            {
                "doctype": "Subconto Kind",
                "name": "test_valid_1",
                "kind_name": "Test Valid 1",
                "is_dynamic": 0,
                "reference_doctype": "DocType",
            }
        )
        try:
            doc_non_dyn_valid.validate()
        except Exception as e:
            self.fail(f"Validation failed for valid non-dynamic Subconto Kind: {e}")

        # b) is_dynamic = 1 з allowed_doctypes
        doc_dyn_valid = controller_cls(
            {
                "doctype": "Subconto Kind",
                "name": "test_valid_2",
                "kind_name": "Test Valid 2",
                "is_dynamic": 1,
                "allowed_doctypes": "DocType, User",
            }
        )
        try:
            doc_dyn_valid.validate()
        except Exception as e:
            self.fail(f"Validation failed for valid dynamic Subconto Kind: {e}")

        # Обов'язковість повинна забезпечуватися або через validate(), або через mandatory_depends_on
        self.assertTrue(
            has_declarative_rules or (non_dyn_failed and dyn_failed),
            "reference_doctype must be mandatory when is_dynamic=0, "
            "and allowed_doctypes must be mandatory when is_dynamic=1 "
            "(enforced via controller validate() or mandatory_depends_on in schema)",
        )

    # -------------------------------------------------------------------------
    # 3. test_title_and_search_fields
    # -------------------------------------------------------------------------
    def test_title_and_search_fields(self):
        """title_field = kind_name; search_fields містить name і kind_name."""
        data = self._require_doctype_json()

        self.assertEqual(
            data.get("title_field"),
            "kind_name",
            "title_field must be 'kind_name'",
        )

        search_fields_raw = data.get("search_fields", "")
        search_fields = [s.strip() for s in search_fields_raw.split(",") if s.strip()]
        self.assertIn(
            "name",
            search_fields,
            f"search_fields must include 'name', got: '{search_fields_raw}'",
        )
        self.assertIn(
            "kind_name",
            search_fields,
            f"search_fields must include 'kind_name', got: '{search_fields_raw}'",
        )

    # -------------------------------------------------------------------------
    # 4. test_roles_permissions
    # -------------------------------------------------------------------------
    def test_roles_permissions(self):
        """Бухгалтер створює і змінює, користувач без ролі бухобліку не читає; видалення тільки Адміністратор."""
        data = self._require_doctype_json()

        permissions = data.get("permissions", [])
        self.assertTrue(
            bool(permissions),
            "permissions array must be defined in Subconto Kind doctype JSON",
        )

        perms_by_role: dict[str, dict] = {}
        for p in permissions:
            role = p.get("role")
            if role:
                perms_by_role[role] = p

        # Ролі бухобліку згідно специфікації:
        # Accounts User, Бухгалтер, Адміністратор (або System Manager / Administrator)
        admin_roles = {"Адміністратор", "Administrator", "System Manager"}
        admin_role_found = None
        for ar in admin_roles:
            if ar in perms_by_role:
                admin_role_found = ar
                break

        self.assertIsNotNone(
            admin_role_found,
            f"Admin role not found in permissions (checked {admin_roles}). Found roles: {list(perms_by_role.keys())}",
        )

        # Перевірка Адміністратор: читання, створення, зміна, видалення
        admin_perm = perms_by_role[admin_role_found]
        self.assertTrue(bool(admin_perm.get("read")), "Admin role must have read permission")
        self.assertTrue(bool(admin_perm.get("write")), "Admin role must have write permission")
        self.assertTrue(bool(admin_perm.get("create")), "Admin role must have create permission")
        self.assertTrue(bool(admin_perm.get("delete")), "Admin role must have delete permission")

        # Перевірка Бухгалтер: читання, створення, зміна; видалення заборонено
        accountant_role = "Бухгалтер"
        self.assertIn(
            accountant_role,
            perms_by_role,
            f"Role '{accountant_role}' must be defined in permissions",
        )
        acc_perm = perms_by_role[accountant_role]
        self.assertTrue(bool(acc_perm.get("read")), "Бухгалтер must have read permission")
        self.assertTrue(bool(acc_perm.get("write")), "Бухгалтер must have write permission")
        self.assertTrue(bool(acc_perm.get("create")), "Бухгалтер must have create permission")
        self.assertFalse(
            bool(acc_perm.get("delete")),
            "Бухгалтер must NOT have delete permission (delete only for Admin)",
        )

        # Перевірка Accounts User: лише читання
        accounts_user_role = "Accounts User"
        self.assertIn(
            accounts_user_role,
            perms_by_role,
            f"Role '{accounts_user_role}' must be defined in permissions",
        )
        user_perm = perms_by_role[accounts_user_role]
        self.assertTrue(bool(user_perm.get("read")), "Accounts User must have read permission")
        self.assertFalse(
            bool(user_perm.get("write")), "Accounts User must NOT have write permission"
        )
        self.assertFalse(
            bool(user_perm.get("create")), "Accounts User must NOT have create permission"
        )
        self.assertFalse(
            bool(user_perm.get("delete")), "Accounts User must NOT have delete permission"
        )

        # Перевірка, що інші ролі (наприклад, Комірник, Менеджер з продажу) не мають прав читання
        forbidden_roles = ["Комірник", "Менеджер з продажу", "Закупівельник"]
        for forbidden in forbidden_roles:
            if forbidden in perms_by_role:
                self.assertFalse(
                    bool(perms_by_role[forbidden].get("read")),
                    f"Role '{forbidden}' must NOT have read permission on Subconto Kind",
                )

    # -------------------------------------------------------------------------
    # 5. test_desk_entry
    # -------------------------------------------------------------------------
    def test_desk_entry(self):
        """Subconto Kind є в DESK модуля ledger."""
        desk = self._require_platform_desk()

        self.assertIn(
            "ledger",
            desk,
            f"'ledger' section must be defined in DESK in beeone_app/ledger/platform.py. Found keys: {list(desk.keys())}",
        )

        ledger_desk = desk["ledger"]
        if isinstance(ledger_desk, dict):
            items = ledger_desk.get("commands", ledger_desk.get("items", []))
        elif isinstance(ledger_desk, (list, tuple)):
            items = ledger_desk
        else:
            self.fail(f"Unexpected DESK['ledger'] structure type: {type(ledger_desk)}")

        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in items
        ]
        self.assertIn(
            "Subconto Kind",
            str_items,
            f"'Subconto Kind' not found in DESK['ledger']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 6. test_factory_creates_unique
    # -------------------------------------------------------------------------
    def test_factory_creates_unique(self):
        """make_subconto_kind() двічі підряд створює два записи з різними кодами."""
        make_subconto_kind = self._require_factory()

        doc1 = make_subconto_kind()
        self.assertIsNotNone(doc1, "make_subconto_kind() returned None")
        doc1_name = getattr(doc1, "name", None) or (doc1.get("name") if isinstance(doc1, dict) else None)
        doc1_kind = getattr(doc1, "kind_name", None) or (doc1.get("kind_name") if isinstance(doc1, dict) else None)

        doc2 = make_subconto_kind()
        self.assertIsNotNone(doc2, "second make_subconto_kind() returned None")
        doc2_name = getattr(doc2, "name", None) or (doc2.get("name") if isinstance(doc2, dict) else None)
        doc2_kind = getattr(doc2, "kind_name", None) or (doc2.get("kind_name") if isinstance(doc2, dict) else None)

        self.assertTrue(bool(doc1_name), "doc1 must have a non-empty 'name' (code)")
        self.assertTrue(bool(doc2_name), "doc2 must have a non-empty 'name' (code)")

        self.assertNotEqual(
            doc1_name,
            doc2_name,
            f"make_subconto_kind() must generate unique codes (name): got '{doc1_name}' for both",
        )
        self.assertNotEqual(
            doc1_kind,
            doc2_kind,
            f"make_subconto_kind() must generate unique kind_name: got '{doc1_kind}' for both",
        )

        # Перевірка можливості передачі власних параметрів у фабрику
        custom_kind = f"Custom Subconto {doc1_name}"
        doc3 = make_subconto_kind(
            kind_name=custom_kind,
            is_dynamic=1,
            allowed_doctypes="DocType",
        )
        doc3_kind = getattr(doc3, "kind_name", None) or (doc3.get("kind_name") if isinstance(doc3, dict) else None)
        doc3_dyn = getattr(doc3, "is_dynamic", None) or (doc3.get("is_dynamic") if isinstance(doc3, dict) else None)
        self.assertEqual(doc3_kind, custom_kind)
        self.assertEqual(int(doc3_dyn), 1)

    # -------------------------------------------------------------------------
    # 7. test_translations (AC2)
    # -------------------------------------------------------------------------
    def test_translations(self):
        """Переклади назви DocType і полів українською наявні в beeone_app/ledger/translations/uk.csv."""
        translations = self._load_uk_translations()

        # DocType translation
        self.assertIn(
            "Subconto Kind",
            translations,
            "'Subconto Kind' must be translated into Ukrainian in beeone_app/ledger/translations/uk.csv",
        )
        self.assertTrue(
            bool(translations["Subconto Kind"].strip()),
            "Translation for 'Subconto Kind' must not be empty",
        )

        # Field labels translations
        field_translations_to_check = [
            ("Kind Name", "kind_name"),
            ("Reference DocType", "reference_doctype"),
            ("Is Dynamic", "is_dynamic"),
            ("Allowed DocTypes", "allowed_doctypes"),
        ]

        missing_fields = []
        for label, fieldname in field_translations_to_check:
            if label not in translations and fieldname not in translations:
                missing_fields.append(f"{label} ({fieldname})")

        self.assertEqual(
            missing_fields,
            [],
            f"Missing field translations in beeone_app/ledger/translations/uk.csv: {missing_fields}",
        )
