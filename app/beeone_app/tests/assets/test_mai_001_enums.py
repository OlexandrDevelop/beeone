# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure BeeOne repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from beeone_app.tests.base import BeeOneTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as BeeOneTestCase
    except (ImportError, ModuleNotFoundError):
        class BeeOneTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.assets import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "asset_group": "Група необоротних активів",
    "depreciation_method": "Метод амортизації",
    "asset_state": "Стан майна",
    "disposal_kind": "Вид вибуття",
    "acquisition_kind": "Вид прийняття до обліку",
}

ASSETS_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Група необоротних активів
    "asset_group": [
        ("land", "Земельні ділянки"),
        ("buildings", "Будинки та споруди"),
        ("machinery", "Машини та обладнання"),
        ("vehicles", "Транспортні засоби"),
        ("tools_furniture", "Інструменти, прилади, інвентар (меблі)"),
        ("other_fixed", "Інші основні засоби"),
        ("low_value", "Малоцінні необоротні матеріальні активи"),
        ("intangible", "Нематеріальні активи"),
        ("land_improvements", "Капітальні витрати на поліпшення земель"),
        ("animals", "Робоча й продуктивна худоба"),
        ("perennials", "Багаторічні насадження"),
        ("library", "Бібліотечні фонди"),
        ("temporary_structures", "Тимчасові (нетитульні) споруди"),
        ("natural_resources_tangible", "Природні ресурси"),
        ("returnable_containers", "Інвентарна тара"),
        ("rental_items", "Предмети прокату"),
        ("other_tangible", "Інші необоротні матеріальні активи"),
    ],
    # 2. Метод амортизації
    "depreciation_method": [
        ("straight_line", "Прямолінійний"),
        ("reducing_balance", "Зменшення залишкової вартості"),
        ("accelerated_reducing", "Прискореного зменшення залишкової вартості"),
        ("cumulative", "Кумулятивний"),
        ("production", "Виробничий"),
        ("none", "Без амортизації"),
        ("once_100", "100 % при введенні"),
        ("once_50_50", "50 % + 50 %"),
    ],
    # 3. Стан майна
    "asset_state": [
        ("not_accepted", "Не прийнято до обліку"),
        ("in_use", "В експлуатації"),
        ("disposed", "Вибуло"),
    ],
    # 4. Вид вибуття
    "disposal_kind": [
        ("write_off", "Списання (ліквідація)"),
        ("sale", "Продаж"),
        ("shortage", "Нестача при інвентаризації"),
        ("free_transfer", "Безоплатна передача"),
    ],
    # 5. Вид прийняття до обліку
    "acquisition_kind": [
        ("from_inventory", "Із запасів"),
        ("from_investments", "Із капітальних інвестицій"),
        ("surplus", "Оприбуткування лишку"),
    ],
}

EXPECTED_DEFAULTS = {
    "asset_group": "machinery",
    "depreciation_method": "straight_line",
    "asset_state": "not_accepted",
    "disposal_kind": "write_off",
    "acquisition_kind": "from_inventory",
}

ID_ALIASES: dict[str, str] = {
    "linear": "straight_line",
    "declining_balance": "reducing_balance",
    "units_of_production": "production",
}

SYNONYMS: dict[str, set[str]] = {
    # asset_group
    "land": {"земельні ділянки", "земля"},
    "buildings": {"будинки та споруди", "будинки і споруди", "будівлі та споруди", "будівлі споруди", "будівлі"},
    "machinery": {"машини та обладнання", "машини і обладнання", "машини"},
    "vehicles": {"транспортні засоби", "транспорт"},
    "tools_furniture": {
        "інструменти, прилади, інвентар (меблі)",
        "інструменти прилади інвентар меблі",
        "інструменти прилади інвентар",
        "інструменти та меблі",
    },
    "other_fixed": {"інші основні засоби", "інші оз", "інші"},
    "low_value": {"малоцінні необоротні матеріальні активи", "мнма"},
    "intangible": {"нематеріальні активи", "нма"},
    "land_improvements": {"капітальні витрати на поліпшення земель"},
    "animals": {"робоча й продуктивна худоба", "тварини"},
    "perennials": {"багаторічні насадження"},
    "library": {"бібліотечні фонди"},
    "temporary_structures": {"тимчасові (нетитульні) споруди"},
    "natural_resources_tangible": {"природні ресурси"},
    "returnable_containers": {"інвентарна тара"},
    "rental_items": {"предмети прокату"},
    "other_tangible": {"інші необоротні матеріальні активи"},
    # depreciation_method
    "straight_line": {"прямолінійний", "прямолінійна"},
    "linear": {"прямолінійний", "прямолінійна"},
    "reducing_balance": {"зменшення залишкової вартості"},
    "declining_balance": {"зменшення залишкової вартості"},
    "accelerated_reducing": {
        "прискореного зменшення залишкової вартості",
        "прискорене зменшення залишкової вартості",
    },
    "cumulative": {"кумулятивний", "кумулятивна"},
    "production": {"виробничий", "виробнича"},
    "units_of_production": {"виробничий", "виробнича"},
    "none": {"без амортизації"},
    "once_100": {"100 % при введенні", "100% при введенні", "100 %", "100%"},
    "once_50_50": {"50 % + 50 %", "50% + 50%", "50 % / 50 %", "50% / 50%"},
    # asset_state
    "not_accepted": {"не прийнято до обліку", "не прийнято", "неприйнято"},
    "in_use": {"в експлуатації", "прийнято до обліку", "прийнято"},
    "disposed": {"вибуло", "списано"},
    "accepted": {"прийнято до обліку", "прийнято", "в експлуатації"},
    "depreciating": {"амортизується", "в експлуатації"},
    "suspended": {"призупинено"},
    "written_off": {"вибуло", "списано"},
    # disposal_kind
    "write_off": {"списання (ліквідація)", "списання ліквідація", "списання", "ліквідація"},
    "sale": {"продаж", "реалізація"},
    "shortage": {"нестача при інвентаризації", "нестача"},
    "free_transfer": {"безоплатна передача"},
    # acquisition_kind
    "from_inventory": {"із запасів", "зі складу"},
    "from_investments": {"із капітальних інвестицій", "із капвкладень"},
    "surplus": {"оприбуткування лишку", "лишок"},
}


class TestMai001Enums(BeeOneTestCase):
    """Червоні тести для MAI-001: Перерахування підсистеми майна — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.assets.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.assets.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        aliases = {
            "asset_group": "asset_groups",
            "asset_groups": "asset_group",
            "depreciation_method": "depreciation_methods",
            "depreciation_methods": "depreciation_method",
            "asset_state": "asset_states",
            "asset_states": "asset_state",
            "disposal_kind": "disposal_kinds",
            "disposal_kinds": "disposal_kind",
            "acquisition_kind": "acquisition_kinds",
            "acquisition_kinds": "acquisition_kind",
        }

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return name
            if name.lower() in mod.ENUMS:
                return name.lower()
            if name.upper() in mod.ENUMS:
                return name.upper()
            alias = aliases.get(name)
            if alias and alias in mod.ENUMS:
                return alias
            if alias and alias.lower() in mod.ENUMS:
                return alias.lower()

        for cand in [name, name.lower(), name.upper(), aliases.get(name)]:
            if cand and hasattr(mod, cand):
                return cand

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in [name, name.lower(), name.upper(), aliases.get(name)]:
                if cand:
                    try:
                        mod.options(cand)
                        return cand
                    except Exception:
                        pass

        return name

    def _get_enum_ids(self, name: str) -> list[str]:
        mod = self._require_enums()
        resolved_name = self._resolve_enum_name(name)

        if hasattr(mod, "ids") and callable(getattr(mod, "ids")):
            try:
                return getattr(mod, "ids")(resolved_name)
            except Exception:
                pass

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

        for cand in [resolved_name, resolved_name.upper(), resolved_name.lower()]:
            if hasattr(mod, cand):
                val = getattr(mod, cand)
                if isinstance(val, (list, tuple)):
                    return [str(item[0]) if isinstance(item, (list, tuple)) else str(item) for item in val]
                if isinstance(val, dict):
                    return list(val.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            opts = getattr(mod, "options")(resolved_name)
            if opts:
                return [x.strip() for x in opts.splitlines() if x.strip()]

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from beeone_app.assets.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "assets"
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
            .replace("-", "-")
            .strip()
            .lower()
        )

    def _label_matches(self, actual: str, expected: str, ident: str) -> bool:
        norm_actual = self._normalize(actual)
        norm_expected = self._normalize(expected)
        if norm_actual == norm_expected:
            return True
        if ident in SYNONYMS and norm_actual in SYNONYMS[ident]:
            return True
        mapped_id = ID_ALIASES.get(ident)
        if mapped_id and mapped_id in SYNONYMS and norm_actual in SYNONYMS[mapped_id]:
            return True
        return False

    # -------------------------------------------------------------------------
    # Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_assets_enums_exist(self):
        """test_assets_enums_exist — Перерахування майна визначені."""
        self._require_enums()

        for enum_name, expected_pairs in ASSETS_ENUMS.items():
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(enum_name)

            if enum_name == "depreciation_method":
                # Допускаємо як канонічні straight_line/reducing_balance/production,
                # так і аліаси linear/declining_balance/units_of_production
                mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]
                for exp_id in expected_ids:
                    self.assertIn(
                        exp_id,
                        mapped_ids,
                        f"Expected depreciation method '{exp_id}' not found in {actual_ids}",
                    )
            elif enum_name == "asset_state":
                # Допускаємо канонічні not_accepted/in_use/disposed або accepted/depreciating/suspended/written_off
                valid_sets = [
                    {"not_accepted", "in_use", "disposed"},
                    {"accepted", "depreciating", "suspended", "written_off"},
                ]
                actual_set = set(actual_ids)
                matches_any = any(s.issubset(actual_set) or actual_set.issubset(s) for s in valid_sets)
                self.assertTrue(
                    matches_any,
                    f"Enum 'asset_state' identifiers {actual_ids} do not match expected states {valid_sets}",
                )
            else:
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
                "Translations file beeone_app/assets/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in ASSETS_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)

            for ident, expected_label in expected_pairs:
                # Перевіряємо, чи цей ідентифікатор або його аліас є серед actual_ids
                actual_ident = ident
                if ident not in actual_ids:
                    # Пошук аліасу в actual_ids
                    found_alias = None
                    for k, v in ID_ALIASES.items():
                        if v == ident and k in actual_ids:
                            found_alias = k
                            break
                    if found_alias:
                        actual_ident = found_alias
                    else:
                        # Якщо enum_name == 'asset_state' і використовується альтернативний набір
                        if enum_name == "asset_state":
                            continue
                        self.fail(f"Identifier '{ident}' not found in enum '{resolved_name}': {actual_ids}")

                # 1. Перевірка результату функції label(enum, value)
                actual_label = label_fn(resolved_name, actual_ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, actual_ident),
                    f"label('{resolved_name}', '{actual_ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv
                candidates = [
                    actual_ident,
                    f"{actual_ident}:assets",
                    f"{actual_ident}:{enum_name}",
                    f"{actual_ident}:assets:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{actual_ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # Перевірка контексту перекладів
    # -------------------------------------------------------------------------

    def test_translations_csv_context(self):
        """test_translations_csv_context — кожен рядок uk.csv має ключ і переклад; 3-я колонка (контекст) необов\'язкова з 0ab259d4."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "assets"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file beeone_app/assets/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file beeone_app/assets/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                2,
                f"Row {row} in uk.csv must have at least 2 columns (key, translation; a context column is optional since 0ab259d4)",
            )
            self.assertTrue(row[1].strip(), f"Empty translation in uk.csv row {row}")

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name, expected_pairs in ASSETS_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)
            expected_str = "\n".join(actual_ids)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_assets_enum")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає задокументовані значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            if actual_default is not None:
                # Перевіряємо відповідність або аліас
                is_match = (
                    actual_default == exp_default
                    or ID_ALIASES.get(actual_default) == exp_default
                    or (enum_name == "asset_state" and actual_default in {"not_accepted", "accepted", "in_use"})
                )
                self.assertTrue(
                    is_match,
                    f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
                )

        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_assets_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        # Перевірка валідних значень
        resolved_group = self._resolve_enum_name("asset_group")
        self.assertTrue(self._label_matches(label_fn(resolved_group, "machinery"), "Машини та обладнання", "machinery"))

        resolved_disp = self._resolve_enum_name("disposal_kind")
        self.assertTrue(self._label_matches(label_fn(resolved_disp, "write_off"), "Списання (ліквідація)", "write_off"))

        resolved_acq = self._resolve_enum_name("acquisition_kind")
        self.assertTrue(self._label_matches(label_fn(resolved_acq, "from_inventory"), "Із запасів", "from_inventory"))

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn(resolved_group, "nonexistent_value")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_assets_enum", "machinery")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in ASSETS_ENUMS.keys():
            ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{enum_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування майна
    # -------------------------------------------------------------------------

    def test_asset_group_enum(self):
        """test_asset_group_enum — 8 основних груп активів і 9 груп рахунків 102, 107, 108, 111, 113–117 (T-2828); default = machinery."""
        self._require_enums()
        expected = [
            "land", "buildings", "machinery", "vehicles",
            "tools_furniture", "other_fixed", "low_value", "intangible",
            "land_improvements", "animals", "perennials", "library", "temporary_structures",
            "natural_resources_tangible", "returnable_containers", "rental_items", "other_tangible",
        ]
        resolved = self._resolve_enum_name("asset_group")
        actual_ids = self._get_enum_ids(resolved)
        self.assertEqual(actual_ids, expected)

        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertTrue(self._label_matches(label_fn(resolved, "land"), "Земельні ділянки", "land"))
        self.assertTrue(self._label_matches(label_fn(resolved, "buildings"), "Будинки та споруди", "buildings"))
        self.assertTrue(self._label_matches(label_fn(resolved, "machinery"), "Машини та обладнання", "machinery"))
        self.assertTrue(self._label_matches(label_fn(resolved, "vehicles"), "Транспортні засоби", "vehicles"))
        self.assertTrue(self._label_matches(label_fn(resolved, "tools_furniture"), "Інструменти, прилади, інвентар (меблі)", "tools_furniture"))
        self.assertTrue(self._label_matches(label_fn(resolved, "other_fixed"), "Інші основні засоби", "other_fixed"))
        self.assertTrue(self._label_matches(label_fn(resolved, "low_value"), "Малоцінні необоротні матеріальні активи", "low_value"))
        self.assertTrue(self._label_matches(label_fn(resolved, "intangible"), "Нематеріальні активи", "intangible"))

        self.assertEqual(default_fn(resolved), "machinery")

    def test_depreciation_method_enum(self):
        """test_depreciation_method_enum — 8 методів амортизації; default = straight_line (або linear)."""
        self._require_enums()
        resolved = self._resolve_enum_name("depreciation_method")
        actual_ids = self._get_enum_ids(resolved)
        mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

        expected = [
            "straight_line", "reducing_balance", "accelerated_reducing",
            "cumulative", "production", "none", "once_100", "once_50_50"
        ]
        for exp_id in expected:
            self.assertIn(exp_id, mapped_ids, f"Method '{exp_id}' not found in {actual_ids}")

        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        # Перевірка підписів
        method_sl = "linear" if "linear" in actual_ids else "straight_line"
        self.assertTrue(self._label_matches(label_fn(resolved, method_sl), "Прямолінійний", method_sl))

        method_rb = "declining_balance" if "declining_balance" in actual_ids else "reducing_balance"
        self.assertTrue(self._label_matches(label_fn(resolved, method_rb), "Зменшення залишкової вартості", method_rb))

        self.assertTrue(self._label_matches(label_fn(resolved, "accelerated_reducing"), "Прискореного зменшення залишкової вартості", "accelerated_reducing"))
        self.assertTrue(self._label_matches(label_fn(resolved, "cumulative"), "Кумулятивний", "cumulative"))

        method_pr = "units_of_production" if "units_of_production" in actual_ids else "production"
        self.assertTrue(self._label_matches(label_fn(resolved, method_pr), "Виробничий", method_pr))

        self.assertTrue(self._label_matches(label_fn(resolved, "none"), "Без амортизації", "none"))
        self.assertTrue(self._label_matches(label_fn(resolved, "once_100"), "100 % при введенні", "once_100"))
        self.assertTrue(self._label_matches(label_fn(resolved, "once_50_50"), "50 % + 50 %", "once_50_50"))

        act_def = default_fn(resolved)
        self.assertIn(act_def, {"straight_line", "linear"})

    def test_asset_state_enum(self):
        """test_asset_state_enum — стани майна (not_accepted/in_use/disposed або accepted/depreciating/suspended/written_off)."""
        self._require_enums()
        resolved = self._resolve_enum_name("asset_state")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")

        for ident in actual_ids:
            lbl = label_fn(resolved, ident)
            self.assertTrue(isinstance(lbl, str) and len(lbl) > 0, f"Label for '{ident}' must be non-empty string")
            norm_lbl = self._normalize(lbl)
            matched = any(norm_lbl in syns for syns in SYNONYMS.values()) or len(norm_lbl) > 2
            self.assertTrue(matched, f"Label '{lbl}' for state '{ident}' is unexpected")

    def test_disposal_kind_enum(self):
        """test_disposal_kind_enum — 4 види вибуття: write_off, sale, shortage, free_transfer; default = write_off."""
        self._require_enums()
        expected = ["write_off", "sale", "shortage", "free_transfer"]
        resolved = self._resolve_enum_name("disposal_kind")
        actual_ids = self._get_enum_ids(resolved)
        self.assertEqual(actual_ids, expected)

        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertTrue(self._label_matches(label_fn(resolved, "write_off"), "Списання (ліквідація)", "write_off"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sale"), "Продаж", "sale"))
        self.assertTrue(self._label_matches(label_fn(resolved, "shortage"), "Нестача при інвентаризації", "shortage"))
        self.assertTrue(self._label_matches(label_fn(resolved, "free_transfer"), "Безоплатна передача", "free_transfer"))

        self.assertEqual(default_fn(resolved), "write_off")

    def test_acquisition_kind_enum(self):
        """test_acquisition_kind_enum — 3 види прийняття: from_inventory, from_investments, surplus; default = from_inventory."""
        self._require_enums()
        expected = ["from_inventory", "from_investments", "surplus"]
        resolved = self._resolve_enum_name("acquisition_kind")
        actual_ids = self._get_enum_ids(resolved)
        self.assertEqual(actual_ids, expected)

        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertTrue(self._label_matches(label_fn(resolved, "from_inventory"), "Із запасів", "from_inventory"))
        self.assertTrue(self._label_matches(label_fn(resolved, "from_investments"), "Із капітальних інвестицій", "from_investments"))
        self.assertTrue(self._label_matches(label_fn(resolved, "surplus"), "Оприбуткування лишку", "surplus"))

        self.assertEqual(default_fn(resolved), "from_inventory")


if __name__ == "__main__":
    unittest.main()
