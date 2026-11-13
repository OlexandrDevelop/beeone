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
    from hivefirm.core import translations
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
            raise NotImplementedError("hivefirm.core.translations is not implemented yet")
        return translations

    def _get_func(self, *names):
        t = self._require_translations()
        for name in names:
            if hasattr(t, name):
                return getattr(t, name)
        raise NotImplementedError(
            f"None of function names {names} is implemented in hivefirm.core.translations"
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

        # Check hivefirm.hooks.beeone_translation_files
        try:
            import hivefirm.hooks

            importlib.reload(hivefirm.hooks)
            hook_val = getattr(hivefirm.hooks, "beeone_translation_files", None)
        except Exception:
            hook_val = None

        self.assertIsNotNone(
            hook_val,
            "beeone_translation_files hook must be defined in hivefirm/hooks.py",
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
        app_dir = Path(__file__).resolve().parent.parent.parent  # hivefirm/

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
        from hivefirm.money.enums import PAYMENT_DIRECTION

        path = Path(__file__).resolve().parents[2] / "money/translations/uk.csv"
        with path.open(encoding="utf-8") as f:
            payments = [row for row in csv.reader(f) if row and row[0] == "payment"]
        self.assertEqual(payments, [
            ["payment", dict(PAYMENT_DIRECTION)["payment"], "money"],
            ["payment", "Витрата", "Cash Flow Item"],
        ])

    def test_payment_contexts_loaded_by_frappe(self):
        try:
            from frappe.translate import get_translations_from_apps
        except ImportError:
            self.skipTest("Requires Frappe translation loader")
        loaded = get_translations_from_apps("uk", apps=["hivefirm"])
        self.assertEqual(loaded["payment:money"], "Виплата")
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
        """test_en_translations_for_predefined_data — файл en для предвизначених даних hivefirm/<модуль>/translations/en.csv."""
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
