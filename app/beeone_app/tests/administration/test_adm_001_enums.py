# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import unittest

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.administration import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "access_kind": "Види доступу",
    "scope": "Обсяг перепроведення",
    "on_error": "Дія при помилці",
    "mode": "Режим видалення",
    "target": "Об'єкт завантаження",
    "import_mode": "Режим завантаження",
    "error_policy": "Політика помилок",
    "criteria": "Критерій пошуку дублів",
    "direction": "Напрям обміну",
    "schedule": "Розклад",
    "last_status": "Статус запуску",
    "transform": "Перетворення значення",
    "action": "Дія журналу змін",
    "log_level": "Рівні журналювання",
}

ADMIN_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Види доступу
    "access_kind": [
        ("organization", "Організації"),
        ("warehouse", "Склади"),
        ("counterparty_group", "Групи контрагентів"),
    ],
    # 2. Обсяг перепроведення
    "scope": [
        ("posted", "Проведені"),
        ("all", "Проведені і непроведені"),
    ],
    # 3. Дія при помилці
    "on_error": [
        ("stop", "Зупинитися"),
        ("continue", "Пропустити і продовжити"),
    ],
    # 4. Режим видалення
    "mode": [
        ("all", "Автоматично всі позначені"),
        ("selected", "Вибірково"),
    ],
    # 5. Об'єкт завантаження
    "target": [
        ("item", "Номенклатура"),
        ("counterparty", "Контрагенти"),
        ("item_price", "Ціни номенклатури"),
    ],
    # 6. Режим завантаження
    "import_mode": [
        ("insert", "Лише створити нові"),
        ("update", "Лише оновити наявні"),
        ("upsert", "Створити або оновити"),
    ],
    # 7. Політика помилок
    "error_policy": [
        ("skip", "Пропускати помилкові"),
        ("abort", "Все або нічого"),
    ],
    # 8. Критерій пошуку дублів
    "criteria": [
        ("edrpou", "За ЄДРПОУ/РНОКПП"),
        ("itn", "За ІПН"),
        ("name", "За найменуванням"),
        ("all", "За кодами і найменуванням"),
    ],
    # 9. Напрям обміну
    "direction": [
        ("Import", "Імпорт"),
        ("Export", "Експорт"),
    ],
    # 10. Розклад
    "schedule": [
        ("Manual", "Вручну"),
        ("Hourly", "Щогодини"),
        ("Daily", "Щодня"),
        ("Weekly", "Щотижня"),
    ],
    # 11. Статус запуску
    "last_status": [
        ("Success", "Успішно"),
        ("Partial", "Частково"),
        ("Failed", "Помилка"),
    ],
    # 12. Перетворення значення
    "transform": [
        ("Strip", "Обрізати пробіли"),
        ("Upper", "Верхній регістр"),
        ("Lower", "Нижній регістр"),
        ("Number", "Число"),
        ("Integer", "Ціле"),
        ("Date", "Дата"),
    ],
    # 13. Дія журналу змін
    "action": [
        ("Create", "Створення"),
        ("Update", "Зміна"),
        ("Submit", "Проведення"),
        ("Cancel", "Скасування проведення"),
        ("Delete", "Видалення"),
    ],
    # 14. Рівні журналювання
    "log_level": [
        ("info", "Інформація"),
        ("warning", "Попередження"),
        ("error", "Помилка"),
    ],
}

EXPECTED_DEFAULTS = {
    "scope": "posted",
    "on_error": "continue",
    "mode": "all",
    "target": "item",
    "import_mode": "upsert",
    "error_policy": "skip",
    "criteria": "edrpou",
    "schedule": "Manual",
}


class TestAdm001Enums(HiveFirmTestCase):
    """Червоні тести для ADM-001: Перерахування підсистеми адміністрування — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.administration.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.administration.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен, наприклад log_level / logging_level."""
        mod = self._require_enums()
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return name
            if name == "log_level" and "logging_level" in mod.ENUMS:
                return "logging_level"
            if name.lower() in mod.ENUMS:
                return name.lower()
            if name.upper() in mod.ENUMS:
                return name.upper()
        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            try:
                mod.options(name)
                return name
            except Exception:
                if name == "log_level":
                    try:
                        mod.options("logging_level")
                        return "logging_level"
                    except Exception:
                        pass
        return name

    def _get_enum_ids(self, name: str) -> list[str]:
        mod = self._require_enums()
        resolved_name = self._resolve_enum_name(name)

        if hasattr(mod, "ids") and callable(getattr(mod, "ids")):
            return getattr(mod, "ids")(resolved_name)

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            enum_obj = mod.ENUMS.get(resolved_name)
            if enum_obj is not None:
                if isinstance(enum_obj, (list, tuple)):
                    res = []
                    for item in enum_obj:
                        if isinstance(item, (tuple, list)):
                            res.append(str(item[0]))
                        else:
                            res.append(str(item))
                    return res
                if isinstance(enum_obj, dict):
                    return list(enum_obj.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            opts = getattr(mod, "options")(resolved_name)
            if opts:
                return [x.strip() for x in opts.splitlines() if x.strip()]

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from beeone_app.administration.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "administration"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    key = row[0].strip()
                    val = row[1].strip()
                    if key not in translations:
                        translations[key] = val
                    if len(row) >= 3 and row[2].strip():
                        ctx = row[2].strip()
                        translations[f"{key}:{ctx}"] = val
        return translations

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("\u00a0", " ")
            .strip()
        )

    # -------------------------------------------------------------------------
    # Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_admin_enums_exist(self):
        """test_admin_enums_exist — Перерахування адміністрування визначені."""
        self._require_enums()

        for enum_name, expected_pairs in ADMIN_ENUMS.items():
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                actual_ids,
                expected_ids,
                f"Enum '{enum_name}' identifiers mismatch. Expected {expected_ids}, got {actual_ids}",
            )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/administration/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in ADMIN_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            for ident, expected_label in expected_pairs:
                # 1. Перевірка результату виклику функції label(enum, value)
                actual_label = label_fn(resolved_name, ident)
                self.assertEqual(
                    self._normalize(actual_label),
                    self._normalize(expected_label),
                    f"label('{resolved_name}', '{ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv (з урахуванням можливого контексту)
                candidates = [
                    ident,
                    f"{ident}:administration",
                    f"{ident}:{enum_name}",
                    f"{ident}:administration:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name, expected_pairs in ADMIN_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_str = "\n".join(ident for ident, _ in expected_pairs)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_administration_enum")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає задокументовані значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            self.assertEqual(
                actual_default,
                exp_default,
                f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
            )

        # Перевірка на невідоме перерахування
        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_administration_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        # Перевірка правильних значень для кількох переліків
        self.assertEqual(self._normalize(label_fn("access_kind", "organization")), "Організації")
        self.assertEqual(self._normalize(label_fn("scope", "posted")), "Проведені")
        self.assertEqual(self._normalize(label_fn("on_error", "continue")), "Пропустити і продовжити")
        self.assertEqual(self._normalize(label_fn("mode", "all")), "Автоматично всі позначені")
        self.assertEqual(self._normalize(label_fn("target", "item")), "Номенклатура")
        self.assertEqual(self._normalize(label_fn("direction", "Import")), "Імпорт")
        self.assertEqual(self._normalize(label_fn("schedule", "Manual")), "Вручну")
        self.assertEqual(self._normalize(label_fn("last_status", "Success")), "Успішно")
        self.assertEqual(self._normalize(label_fn("transform", "Strip")), "Обрізати пробіли")
        self.assertEqual(self._normalize(label_fn("action", "Create")), "Створення")

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn("access_kind", "nonexistent_value")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_administration_enum", "organization")

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування підсистеми
    # -------------------------------------------------------------------------

    def test_access_kind_enum(self):
        """test_access_kind_enum — access_kind: organization, warehouse, counterparty_group."""
        self._require_enums()
        expected = ["organization", "warehouse", "counterparty_group"]
        self.assertEqual(self._get_enum_ids("access_kind"), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn("access_kind", "organization")), "Організації")
        self.assertEqual(self._normalize(label_fn("access_kind", "warehouse")), "Склади")
        self.assertEqual(self._normalize(label_fn("access_kind", "counterparty_group")), "Групи контрагентів")

    def test_scope_enum(self):
        """test_scope_enum — scope: posted, all; default = posted."""
        self._require_enums()
        expected = ["posted", "all"]
        self.assertEqual(self._get_enum_ids("scope"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("scope", "posted")), "Проведені")
        self.assertEqual(self._normalize(label_fn("scope", "all")), "Проведені і непроведені")
        self.assertEqual(default_fn("scope"), "posted")

    def test_on_error_enum(self):
        """test_on_error_enum — on_error: stop, continue; default = continue."""
        self._require_enums()
        expected = ["stop", "continue"]
        self.assertEqual(self._get_enum_ids("on_error"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("on_error", "stop")), "Зупинитися")
        self.assertEqual(self._normalize(label_fn("on_error", "continue")), "Пропустити і продовжити")
        self.assertEqual(default_fn("on_error"), "continue")

    def test_mode_enum(self):
        """test_mode_enum — mode: all, selected; default = all."""
        self._require_enums()
        expected = ["all", "selected"]
        self.assertEqual(self._get_enum_ids("mode"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("mode", "all")), "Автоматично всі позначені")
        self.assertEqual(self._normalize(label_fn("mode", "selected")), "Вибірково")
        self.assertEqual(default_fn("mode"), "all")

    def test_target_enum(self):
        """test_target_enum — target: item, counterparty, item_price; default = item."""
        self._require_enums()
        expected = ["item", "counterparty", "item_price"]
        self.assertEqual(self._get_enum_ids("target"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("target", "item")), "Номенклатура")
        self.assertEqual(self._normalize(label_fn("target", "counterparty")), "Контрагенти")
        self.assertEqual(self._normalize(label_fn("target", "item_price")), "Ціни номенклатури")
        self.assertEqual(default_fn("target"), "item")

    def test_import_mode_enum(self):
        """test_import_mode_enum — import_mode: insert, update, upsert; default = upsert."""
        self._require_enums()
        expected = ["insert", "update", "upsert"]
        self.assertEqual(self._get_enum_ids("import_mode"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("import_mode", "insert")), "Лише створити нові")
        self.assertEqual(self._normalize(label_fn("import_mode", "update")), "Лише оновити наявні")
        self.assertEqual(self._normalize(label_fn("import_mode", "upsert")), "Створити або оновити")
        self.assertEqual(default_fn("import_mode"), "upsert")

    def test_error_policy_enum(self):
        """test_error_policy_enum — error_policy: skip, abort; default = skip."""
        self._require_enums()
        expected = ["skip", "abort"]
        self.assertEqual(self._get_enum_ids("error_policy"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("error_policy", "skip")), "Пропускати помилкові")
        self.assertEqual(self._normalize(label_fn("error_policy", "abort")), "Все або нічого")
        self.assertEqual(default_fn("error_policy"), "skip")

    def test_criteria_enum(self):
        """test_criteria_enum — criteria: edrpou, itn, name, all; default = edrpou."""
        self._require_enums()
        expected = ["edrpou", "itn", "name", "all"]
        self.assertEqual(self._get_enum_ids("criteria"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("criteria", "edrpou")), "За ЄДРПОУ/РНОКПП")
        self.assertEqual(self._normalize(label_fn("criteria", "itn")), "За ІПН")
        self.assertEqual(self._normalize(label_fn("criteria", "name")), "За найменуванням")
        self.assertEqual(self._normalize(label_fn("criteria", "all")), "За кодами і найменуванням")
        self.assertEqual(default_fn("criteria"), "edrpou")

    def test_direction_enum(self):
        """test_direction_enum — direction: Import, Export."""
        self._require_enums()
        expected = ["Import", "Export"]
        self.assertEqual(self._get_enum_ids("direction"), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn("direction", "Import")), "Імпорт")
        self.assertEqual(self._normalize(label_fn("direction", "Export")), "Експорт")

    def test_schedule_enum(self):
        """test_schedule_enum — schedule: Manual, Hourly, Daily, Weekly; default = Manual."""
        self._require_enums()
        expected = ["Manual", "Hourly", "Daily", "Weekly"]
        self.assertEqual(self._get_enum_ids("schedule"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertEqual(self._normalize(label_fn("schedule", "Manual")), "Вручну")
        self.assertEqual(self._normalize(label_fn("schedule", "Hourly")), "Щогодини")
        self.assertEqual(self._normalize(label_fn("schedule", "Daily")), "Щодня")
        self.assertEqual(self._normalize(label_fn("schedule", "Weekly")), "Щотижня")
        self.assertEqual(default_fn("schedule"), "Manual")

    def test_last_status_enum(self):
        """test_last_status_enum — last_status: Success, Partial, Failed."""
        self._require_enums()
        expected = ["Success", "Partial", "Failed"]
        self.assertEqual(self._get_enum_ids("last_status"), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn("last_status", "Success")), "Успішно")
        self.assertEqual(self._normalize(label_fn("last_status", "Partial")), "Частково")
        self.assertEqual(self._normalize(label_fn("last_status", "Failed")), "Помилка")

    def test_transform_enum(self):
        """test_transform_enum — transform: Strip, Upper, Lower, Number, Integer, Date."""
        self._require_enums()
        expected = ["Strip", "Upper", "Lower", "Number", "Integer", "Date"]
        self.assertEqual(self._get_enum_ids("transform"), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn("transform", "Strip")), "Обрізати пробіли")
        self.assertEqual(self._normalize(label_fn("transform", "Upper")), "Верхній регістр")
        self.assertEqual(self._normalize(label_fn("transform", "Lower")), "Нижній регістр")
        self.assertEqual(self._normalize(label_fn("transform", "Number")), "Число")
        self.assertEqual(self._normalize(label_fn("transform", "Integer")), "Ціле")
        self.assertEqual(self._normalize(label_fn("transform", "Date")), "Дата")

    def test_action_enum(self):
        """test_action_enum — action: Create, Update, Submit, Cancel, Delete."""
        self._require_enums()
        expected = ["Create", "Update", "Submit", "Cancel", "Delete"]
        self.assertEqual(self._get_enum_ids("action"), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn("action", "Create")), "Створення")
        self.assertEqual(self._normalize(label_fn("action", "Update")), "Зміна")
        self.assertEqual(self._normalize(label_fn("action", "Submit")), "Проведення")
        self.assertEqual(self._normalize(label_fn("action", "Cancel")), "Скасування проведення")
        self.assertEqual(self._normalize(label_fn("action", "Delete")), "Видалення")

    def test_log_level_enum(self):
        """test_log_level_enum — log_level: info, warning, error."""
        self._require_enums()
        resolved_name = self._resolve_enum_name("log_level")
        expected = ["info", "warning", "error"]
        self.assertEqual(self._get_enum_ids(resolved_name), expected)
        label_fn = self._get_func("label")
        self.assertEqual(self._normalize(label_fn(resolved_name, "info")), "Інформація")
        self.assertEqual(self._normalize(label_fn(resolved_name, "warning")), "Попередження")
        self.assertEqual(self._normalize(label_fn(resolved_name, "error")), "Помилка")


if __name__ == "__main__":
    unittest.main()
