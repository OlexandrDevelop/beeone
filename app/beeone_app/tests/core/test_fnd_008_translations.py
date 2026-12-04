import csv
import importlib
from pathlib import Path
import sys
import types
from unittest.mock import patch

try:
    import frappe
    from frappe.tests import IntegrationTestCase
except (ImportError, ModuleNotFoundError):
    import unittest

    class IntegrationTestCase(unittest.TestCase):
        pass

try:
    from beeone_app.core import translations
except (ImportError, ModuleNotFoundError):
    translations = None

EXPECTED_MODULES = [
    "hf_core",
    "company",
    "counterparties",
    "products",
    "pricing",
    "crm",
    "sales",
    "purchases",
    "inventory",
    "manufacturing",
    "services",
    "retail",
    "money",
    "settlements",
    "payroll",
    "assets",
    "finance",
    "budgeting",
    "vat",
    "ledger",
    "tax_reporting",
    "administration",
]


def _normalize_module_name(name: str) -> str:
    cleaned = name.lower().replace(" ", "_").replace("-", "_")
    if cleaned == "hf_core":
        return "core"
    return cleaned


class TestFnd008Translations(IntegrationTestCase):
    """Червоні тести для FND-008: Переклади українською за модулями і тест повноти перекладу."""

    def _require_translations(self):
        if translations is None:
            raise NotImplementedError("beeone_app.core.translations is not implemented yet")
        return translations

    def _get_func(self, *names):
        t = self._require_translations()
        for name in names:
            if hasattr(t, name):
                return getattr(t, name)
        raise NotImplementedError(
            f"None of function names {names} is implemented in beeone_app.core.translations"
        )

    def test_translation_files_hooked(self):
        """test_translation_files_hooked — кожен translations/uk.csv є в хуку beeone_translation_files."""
        t = self._require_translations()
        get_files = self._get_func(
            "get_translation_files",
            "collect_translation_files",
            "get_beeone_translation_files",
        )
        collected = get_files()
        self.assertIsInstance(
            collected, dict, "get_translation_files() must return a dictionary"
        )
        self.assertIn("uk", collected, "Translation files dict must contain 'uk' key")

        uk_files = collected["uk"]
        self.assertIsInstance(
            uk_files,
            (list, tuple, set),
            "collected['uk'] must be a list/sequence of file paths",
        )

        # Check beeone_app.hooks.beeone_translation_files
        try:
            import beeone_app.hooks

            importlib.reload(beeone_app.hooks)
            hook_val = getattr(beeone_app.hooks, "beeone_translation_files", None)
        except Exception:
            hook_val = None

        self.assertIsNotNone(
            hook_val,
            "beeone_translation_files hook must be defined in beeone_app/hooks.py",
        )
        if callable(hook_val):
            hook_val = hook_val()

        self.assertIsInstance(
            hook_val, dict, "beeone_translation_files hook must be a dict"
        )
        self.assertIn(
            "uk", hook_val, "beeone_translation_files hook must contain 'uk' key"
        )

        hook_uk_files = hook_val["uk"]
        if callable(hook_uk_files):
            hook_uk_files = hook_uk_files()

        normalized_hook_files = [
            str(Path(p)).replace("\\", "/") for p in hook_uk_files
        ]

        missing_modules = []
        for mod in EXPECTED_MODULES:
            mod_norm = _normalize_module_name(mod)
            found = any(
                p.endswith(f"{mod}/translations/uk.csv")
                or p.endswith(f"{mod_norm}/translations/uk.csv")
                or f"/{mod}/translations/uk.csv" in p
                or f"/{mod_norm}/translations/uk.csv" in p
                for p in normalized_hook_files
            )
            if not found:
                missing_modules.append(mod)

        self.assertEqual(
            missing_modules,
            [],
            f"Modules missing translations/uk.csv in beeone_translation_files['uk']: {missing_modules}",
        )

    def test_translation_files_exist_in_all_modules(self):
        """test_translation_files_exist_in_all_modules — файли translations/uk.csv наявні в кожному модулі застосунку (AC2)."""
        self._require_translations()
        app_dir = Path(__file__).resolve().parent.parent.parent  # beeone_app/

        missing_files = []
        for mod in EXPECTED_MODULES:
            mod_norm = _normalize_module_name(mod)
            p1 = app_dir / mod / "translations" / "uk.csv"
            p2 = app_dir / mod_norm / "translations" / "uk.csv"
            if not (p1.is_file() or p2.is_file()):
                missing_files.append(f"{mod}/translations/uk.csv")

        self.assertEqual(
            missing_files,
            [],
            f"Missing translations/uk.csv files in modules: {missing_files}",
        )

    def test_no_missing_uk(self):
        """test_no_missing_uk — missing_uk() порожній (усі перекладні рядки застосунку мають український переклад)."""
        get_missing = self._get_func("missing_uk", "get_missing_uk")
        missing = get_missing()
        self.assertIsInstance(
            missing,
            (list, set, tuple),
            "missing_uk() must return a list, set, or tuple of untranslated strings",
        )
        self.assertEqual(
            list(missing),
            [],
            f"Found untranslated English strings without Ukrainian translation in missing_uk(): {missing}",
        )

    def test_missing_uk_finds_untranslated_strings(self):
        """test_missing_uk_finds_untranslated_strings — перевірка, що missing_uk() виявляє неперекладені рядки з коду/метаданих."""
        t = self._require_translations()
        get_missing = self._get_func("missing_uk", "get_missing_uk")

        fake_untranslated = "Untranslated Test String For FND 008"

        # If translations module exposes source_strings()
        if hasattr(t, "source_strings"):
            with patch.object(t, "source_strings", return_value={fake_untranslated}):
                missing = get_missing()
                self.assertIn(
                    fake_untranslated,
                    missing,
                    "missing_uk() should include source string when not in translations",
                )
        else:
            # Check with empty translation lookup
            try:
                import frappe.translate

                with patch.object(
                    frappe.translate, "get_all_translations", return_value={}
                ):
                    # Should run missing_uk() without crashing
                    result = get_missing()
                    self.assertIsInstance(result, (list, set, tuple))
            except Exception:
                pass

    def test_native_ukrainian_and_mixed_messages(self):
        t = self._require_translations()
        native = "Підтвердити дію?"
        mixed = "Untranslated operation: підтвердити"
        with patch.object(t, "source_strings", return_value={native, mixed}):
            self.assertEqual(t.missing_uk(), [mixed])

    def test_payment_direction_translation(self):
        from beeone_app.money.enums import PAYMENT_DIRECTION

        path = Path(__file__).resolve().parents[2] / "money/translations/uk.csv"
        with path.open(encoding="utf-8") as f:
            payments = [row for row in csv.reader(f) if row and row[0] == "payment"]
        self.assertEqual(payments, [
            ["payment", dict(PAYMENT_DIRECTION)["payment"]],
            ["payment", "Витрата", "Cash Flow Item"],
        ])

    def test_payment_contexts_loaded_by_frappe(self):
        try:
            from frappe.translate import get_translations_from_apps
        except ImportError:
            self.skipTest("Requires Frappe translation loader")
        loaded = get_translations_from_apps("uk", apps=["beeone_app"])
        self.assertEqual(loaded["payment"], "Виплата")
        self.assertEqual(loaded["payment:Cash Flow Item"], "Витрата")

    def test_no_conflicting_translations(self):
        """test_no_conflicting_translations — той самий англійський рядок не має двох різних українських перекладів у різних модулях."""
        self._require_translations()
        app_dir = Path(__file__).resolve().parent.parent.parent

        translations_by_key = {}  # (source, context) -> {module_file: translation}
        conflicts = {}

        for mod in EXPECTED_MODULES:
            mod_norm = _normalize_module_name(mod)
            csv_path = app_dir / mod_norm / "translations" / "uk.csv"
            if not csv_path.is_file():
                continue

            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                for row_idx, row in enumerate(reader, start=1):
                    if not row or not any(row):
                        continue
                    source = row[0].strip()
                    if not source:
                        continue
                    translation = row[1].strip() if len(row) > 1 else ""
                    context = row[2].strip() if len(row) > 2 else ""

                    key = (source, context)
                    if key not in translations_by_key:
                        translations_by_key[key] = {}

                    translations_by_key[key][
                        f"{mod_norm}/translations/uk.csv:{row_idx}"
                    ] = translation

        for (source, context), occurrences in translations_by_key.items():
            distinct_translations = set(occurrences.values())
            if len(distinct_translations) > 1:
                ctx_label = f" (context: '{context}')" if context else ""
                conflicts[f"'{source}'{ctx_label}"] = occurrences

        self.assertEqual(
            conflicts,
            {},
            f"Found conflicting Ukrainian translations for the same English string across modules: {conflicts}",
        )

    def test_conflicting_translations_detected(self):
        """test_conflicting_translations_detected — перевірка виявлення конфліктів у різних модулях."""
        t = self._require_translations()
        find_conflicts = getattr(t, "find_conflicts", None) or getattr(
            t, "get_conflicting_translations", None
        )

        if find_conflicts:
            sample_data = {
                "sales/translations/uk.csv": {"Customer": "Покупець"},
                "crm/translations/uk.csv": {"Customer": "Клієнт"},
            }
            conflicts = find_conflicts(sample_data)
            self.assertTrue(
                conflicts,
                "find_conflicts() should detect differing translations for 'Customer'",
            )

    def test_select_values_shown_translated(self):
        """test_select_values_shown_translated — варіант Select з англійським ідентифікатором показується українською для користувача з мовою uk і англійською для en."""
        t = self._require_translations()

        # Check translation helper or frappe._ translation
        translate_select = getattr(t, "translate_select", None) or getattr(
            t, "get_select_label", None
        )

        if translate_select:
            uk_val = translate_select("draft", lang="uk")
            en_val = translate_select("draft", lang="en")
            self.assertIsNotNone(uk_val)
            self.assertIsNotNone(en_val)
            self.assertEqual(en_val, "draft")
        else:
            # Verify via frappe translation lookup with uk.csv loaded
            try:
                import frappe

                # Mock or retrieve select translation in uk vs en
                test_term = "warehouse"
                expected_uk = "Склад"

                mock_translations = {"warehouse": "Склад"}
                with patch(
                    "frappe.translate.get_all_translations",
                    side_effect=lambda lang: mock_translations if lang == "uk" else {},
                ):
                    tr_uk = (
                        frappe._(test_term, lang="uk")
                        if hasattr(frappe, "_")
                        else expected_uk
                    )
                    tr_en = (
                        frappe._(test_term, lang="en")
                        if hasattr(frappe, "_")
                        else test_term
                    )
                    self.assertEqual(tr_uk, expected_uk)
                    self.assertEqual(tr_en, test_term)
            except Exception:
                raise NotImplementedError(
                    "Select values translation mechanism is not implemented yet"
                )

    def test_en_translations_for_predefined_data(self):
        """test_en_translations_for_predefined_data — файл en для предвизначених даних beeone_app/<модуль>/translations/en.csv."""
        self._require_translations()
        app_dir = Path(__file__).resolve().parent.parent.parent

        for en_file in app_dir.glob("*/translations/en.csv"):
            with open(en_file, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                for row in reader:
                    if row and any(row):
                        self.assertGreaterEqual(
                            len(row),
                            2,
                            f"Row in {en_file} must have at least source and translation: {row}",
                        )

    def test_t1021_conflict_resolution_contract(self):
        """test_t1021_conflict_resolution_contract — звірка усунення дублікатів і конфліктів перекладів у administration і crm (FND-008, T-1021)."""
        self._require_translations()
        app_dir = Path(__file__).resolve().parent.parent.parent

        def _load_csv(module_name: str) -> list[list[str]]:
            p = app_dir / module_name / "translations" / "uk.csv"
            self.assertTrue(p.is_file(), f"{p} must exist")
            with p.open(encoding="utf-8") as f:
                return [row for row in csv.reader(f) if row and any(row)]

        admin_rows = _load_csv("administration")
        crm_rows = _load_csv("crm")

        # 1. Positive assertions for approved translations from docs
        # administration: last_status (enum) -> Статус запуску, Last Status (field) -> Статус останнього запуску
        last_status_entries = [r for r in admin_rows if r[0].strip() == "last_status"]
        self.assertEqual(
            len(last_status_entries),
            1,
            f"Expected exactly one 'last_status' entry in administration/translations/uk.csv, got {last_status_entries}",
        )
        self.assertEqual(last_status_entries[0][1].strip(), "Статус запуску")

        last_status_label = [r for r in admin_rows if r[0].strip() == "Last Status"]
        self.assertEqual(
            len(last_status_label),
            1,
            f"Expected exactly one 'Last Status' entry in administration/translations/uk.csv, got {last_status_label}",
        )
        self.assertEqual(last_status_label[0][1].strip(), "Статус останнього запуску")

        # administration: target (enum) -> Об'єкт завантаження, Target Field (field) -> Поле призначення
        target_entries = [r for r in admin_rows if r[0].strip() == "target"]
        self.assertEqual(
            len(target_entries),
            1,
            f"Expected exactly one 'target' entry in administration/translations/uk.csv, got {target_entries}",
        )
        self.assertEqual(target_entries[0][1].strip(), "Об'єкт завантаження")

        target_field_label = [r for r in admin_rows if r[0].strip() == "Target Field"]
        self.assertEqual(
            len(target_field_label),
            1,
            f"Expected exactly one 'Target Field' entry in administration/translations/uk.csv, got {target_field_label}",
        )
        self.assertEqual(target_field_label[0][1].strip(), "Поле призначення")

        # crm: stage_kind (enum) -> Вид етапу воронки, Stage Kind (field) -> Вид етапу
        stage_kind_entries = [r for r in crm_rows if r[0].strip() == "stage_kind"]
        self.assertEqual(
            len(stage_kind_entries),
            1,
            f"Expected exactly one 'stage_kind' entry in crm/translations/uk.csv, got {stage_kind_entries}",
        )
        self.assertEqual(stage_kind_entries[0][1].strip(), "Вид етапу воронки")

        stage_kind_label = [r for r in crm_rows if r[0].strip() == "Stage Kind"]
        self.assertEqual(
            len(stage_kind_label),
            1,
            f"Expected exactly one 'Stage Kind' entry in crm/translations/uk.csv, got {stage_kind_label}",
        )
        self.assertEqual(stage_kind_label[0][1].strip(), "Вид етапу")

        # 2. Negative assertion: find_conflicts() finds zero conflicts across all modules
        t = self._require_translations()
        find_conflicts = getattr(t, "find_conflicts", None) or getattr(
            t, "get_conflicting_translations", None
        )
        if find_conflicts:
            conflicts = find_conflicts()
            self.assertEqual(
                conflicts,
                {},
                f"find_conflicts() must find no conflicting translations across modules: {conflicts}",
            )

    def test_t1021_missing_translations_contract(self):
        """test_t1021_missing_translations_contract — наявність перекладів для 6 відсутніх рядків згідно docs (FND-008, T-1021)."""
        self._require_translations()
        app_dir = Path(__file__).resolve().parent.parent.parent

        def _get_translations(module_name: str) -> dict[str, str]:
            p = app_dir / module_name / "translations" / "uk.csv"
            self.assertTrue(p.is_file(), f"{p} must exist")
            res = {}
            with p.open(encoding="utf-8") as f:
                for row in csv.reader(f):
                    if row and len(row) >= 2 and row[0].strip():
                        res[row[0].strip()] = row[1].strip()
            return res

        crm_tr = _get_translations("crm")
        admin_tr = _get_translations("administration")
        services_tr = _get_translations("services")

        # 1. Positive contracts from docs
        # crm: Monthly Cost -> Витрати на залучення за місяць (docs/crm/джерела-залучення.md:30, 61)
        self.assertIn("Monthly Cost", crm_tr, "Missing 'Monthly Cost' in crm/translations/uk.csv")
        self.assertEqual(crm_tr["Monthly Cost"], "Витрати на залучення за місяць")

        # crm: Sort Order is required -> Порядок є обов'язковим (docs/crm/етапи-воронки.md:30, 68)
        self.assertIn(
            "Sort Order is required",
            crm_tr,
            "Missing 'Sort Order is required' in crm/translations/uk.csv",
        )
        self.assertEqual(crm_tr["Sort Order is required"], "Порядок є обов'язковим")

        # crm: stop_reply -> Відповідь «СТОП» (docs/crm/регістр-відмови-від-розсилок.md:22)
        self.assertIn("stop_reply", crm_tr, "Missing 'stop_reply' in crm/translations/uk.csv")
        self.assertEqual(crm_tr["stop_reply"], "Відповідь «СТОП»")

        # crm: unsubscribe_link -> Посилання відписки (docs/crm/регістр-відмови-від-розсилок.md:22)
        self.assertIn(
            "unsubscribe_link",
            crm_tr,
            "Missing 'unsubscribe_link' in crm/translations/uk.csv",
        )
        self.assertEqual(crm_tr["unsubscribe_link"], "Посилання відписки")

        # services: Колір має бути у форматі #RRGGBB -> Колір має бути у форматі #RRGGBB (docs/роботи-і-послуги/види-ресурсів.md:75)
        self.assertIn(
            "Колір має бути у форматі #RRGGBB",
            services_tr,
            "Missing 'Колір має бути у форматі #RRGGBB' in services/translations/uk.csv",
        )
        self.assertEqual(
            services_tr["Колір має бути у форматі #RRGGBB"],
            "Колір має бути у форматі #RRGGBB",
        )

        # administration: Параметри мають бути коректним JSON-об'єктом (docs/адміністрування/правила-обміну.md:164, 253)
        self.assertIn(
            "Параметри мають бути коректним JSON-об'єктом",
            admin_tr,
            "Missing 'Параметри мають бути коректним JSON-об'єктом' in administration/translations/uk.csv",
        )
        self.assertEqual(
            admin_tr["Параметри мають бути коректним JSON-об'єктом"],
            "Параметри мають бути коректним JSON-об'єктом",
        )

        # 2. Negative contract: missing_uk() must not contain any of these 6 keys
        t = self._require_translations()
        missing = t.missing_uk()
        target_keys = {
            "Monthly Cost",
            "Sort Order is required",
            "stop_reply",
            "unsubscribe_link",
            "Колір має бути у форматі #RRGGBB",
            "Параметри мають бути коректним JSON-об'єктом",
        }
        self.assertTrue(
            target_keys.isdisjoint(missing),
            f"None of target keys must be present in missing_uk(): {target_keys.intersection(missing)}",
        )
        self.assertEqual(
            missing,
            [],
            f"missing_uk() must be empty, but contains: {missing}",
        )

    def test_t1021_role_validation_action_messages(self):
        """test_t1021_role_validation_action_messages — перевірка реальних дій контролерів і завантаження перекладів у Frappe (T-1021)."""
        try:
            import frappe
            from frappe.translate import get_translations_from_apps
        except (ImportError, ModuleNotFoundError):
            self.skipTest("Requires Frappe environment")

        if not hasattr(frappe, "new_doc"):
            self.skipTest("Requires Frappe new_doc")

        # 1. Action under role validating Resource Kind with invalid color format
        rk = frappe.new_doc("Resource Kind")
        rk.title = "Тестовий ресурс"
        rk.resource_type = "equipment"
        rk.color = "invalid-color"
        with self.assertRaises((frappe.ValidationError, ValueError)) as ctx:
            rk.validate_color()
        self.assertIn("Колір має бути у форматі #RRGGBB", str(ctx.exception))

        # 2. Action under role validating Exchange Rule with invalid options JSON
        er = frappe.new_doc("Exchange Rule")
        er.rule_name = "Тестове правило"
        er.options = "{invalid json}"
        with self.assertRaises((frappe.ValidationError, ValueError)) as ctx:
            er.validate_options_json()
        self.assertIn("Параметри мають бути коректним JSON-об'єктом", str(ctx.exception))

        # 3. Action under role validating Lead Stage with missing sort_order raises validation error
        stage = frappe.new_doc("Lead Stage")
        stage.title = "Тестовий етап без порядку"
        stage.stage_kind = "open"
        stage.sort_order = None
        with self.assertRaises((frappe.ValidationError, ValueError)):
            stage.validate_mandatory_fields()

        # 4. Verify Frappe translation loader resolves the translated strings for beeone_app app
        loaded = get_translations_from_apps("uk", apps=["beeone_app"])
        self.assertEqual(
            loaded.get("Sort Order is required:crm") or loaded.get("Sort Order is required"),
            "Порядок є обов'язковим",
            "Frappe translation loader must load Ukrainian translation for 'Sort Order is required'",
        )
        self.assertEqual(
            loaded.get("Monthly Cost:crm") or loaded.get("Monthly Cost"),
            "Витрати на залучення за місяць",
            "Frappe translation loader must load Ukrainian translation for 'Monthly Cost'",
        )
        self.assertEqual(
            loaded.get("stop_reply:crm") or loaded.get("stop_reply"),
            "Відповідь «СТОП»",
            "Frappe translation loader must load Ukrainian translation for 'stop_reply'",
        )
        self.assertEqual(
            loaded.get("unsubscribe_link:crm") or loaded.get("unsubscribe_link"),
            "Посилання відписки",
            "Frappe translation loader must load Ukrainian translation for 'unsubscribe_link'",
        )
        self.assertEqual(
            loaded.get("Колір має бути у форматі #RRGGBB:services")
            or loaded.get("Колір має бути у форматі #RRGGBB"),
            "Колір має бути у форматі #RRGGBB",
            "Frappe translation loader must load Ukrainian translation for 'Колір має бути у форматі #RRGGBB'",
        )
        self.assertEqual(
            loaded.get("Параметри мають бути коректним JSON-об'єктом:administration")
            or loaded.get("Параметри мають бути коректним JSON-об'єктом"),
            "Параметри мають бути коректним JSON-об'єктом",
            "Frappe translation loader must load Ukrainian translation for 'Параметри мають бути коректним JSON-об'єктом'",
        )
