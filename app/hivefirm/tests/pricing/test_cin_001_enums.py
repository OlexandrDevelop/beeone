# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import unittest

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.pricing import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "rounding_method": "Спосіб округлення",
    "price_setting_kind": "Види операцій встановлення цін",
    "discount_nature": "Вид знижки / націнки",
    "discount_assignment": "Спосіб призначення знижки",
    "discount_apply_method": "Спосіб застосування знижок",
    "discount_scope_kind": "Область дії автоматичної знижки",
    "discount_condition_kind": "Вид умови автоматичної знижки",
    "comparison_kind": "Вид порівняння",
    "weekday": "День тижня",
    "discount_card_kind": "Вид дисконтної картки",
    "accumulation_period": "Період накопичення",
    "card_code_kind": "Вид коду картки",
    "price_change_method": "Метод зміни цін",
    "price_fill_mode": "Режим заповнення цін",
    "price_calculation_method": "Спосіб розрахунку ціни",
    "discount_card_status": "Статус дисконтної картки",
}

PRICING_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Спосіб округлення
    "rounding_method": [
        ("step_0_01", "До 0,01"),
        ("step_0_05", "До 0,05"),
        ("step_0_10", "До 0,10"),
        ("step_0_50", "До 0,50"),
        ("step_1", "До 1"),
        ("step_5", "До 5"),
        ("step_10", "До 10"),
        ("step_50", "До 50"),
        ("step_100", "До 100"),
    ],
    # 2. Види операцій встановлення цін
    "price_setting_kind": [
        ("own_prices", "Ціни номенклатури"),
        ("counterparty_prices", "Ціни контрагента"),
    ],
    # 3. Вид знижки / націнки
    "discount_nature": [
        ("discount", "Знижка"),
        ("markup", "Націнка"),
    ],
    # 4. Спосіб призначення знижки
    "discount_assignment": [
        ("percent", "Відсоток"),
        ("amount", "Сума"),
    ],
    # 5. Спосіб застосування знижок
    "discount_apply_method": [
        ("max", "Максимальна"),
        ("sum", "Сума"),
        ("sequential", "Послідовно"),
    ],
    # 6. Область дії автоматичної знижки
    "discount_scope_kind": [
        ("all_items", "Усі товари"),
        ("listed_items", "Перелічені товари"),
    ],
    # 7. Вид умови автоматичної знижки
    "discount_condition_kind": [
        ("document_amount", "Сума документа"),
        ("item_quantity", "Кількість товару"),
        ("counterparty_segment", "Сегмент контрагента"),
        ("card_type", "Вид дисконтної картки"),
    ],
    # 8. Вид порівняння
    "comparison_kind": [
        ("ge", "Не менше"),
        ("gt", "Більше"),
        ("eq", "Дорівнює"),
        ("le", "Не більше"),
        ("lt", "Менше"),
    ],
    # 9. День тижня
    "weekday": [
        ("mon", "Понеділок"),
        ("tue", "Вівторок"),
        ("wed", "Середа"),
        ("thu", "Четвер"),
        ("fri", "П'ятниця"),
        ("sat", "Субота"),
        ("sun", "Неділя"),
    ],
    # 10. Вид дисконтної картки
    "discount_card_kind": [
        ("fixed", "Фіксована"),
        ("accumulative", "Накопичувальна"),
    ],
    # 11. Період накопичення
    "accumulation_period": [
        ("all_time", "За весь час"),
        ("year", "За рік"),
        ("quarter", "За квартал"),
        ("month", "За місяць"),
    ],
    # 12. Вид коду картки
    "card_code_kind": [
        ("barcode", "Штрихкод"),
        ("magnetic", "Магнітний код"),
    ],
    # 13. Метод зміни цін
    "price_change_method": [
        ("from_price_type", "Від іншого виду цін"),
        ("by_percent", "Змінити на відсоток"),
        ("by_amount", "Змінити на суму"),
        ("from_counterparty_price", "Від ціни контрагента"),
    ],
    # 14. Режим заповнення цін
    "price_fill_mode": [
        ("only_missing", "Лише відсутні"),
        ("overwrite", "Перезаписати"),
    ],
    # 15. Види розрахунку цін
    "price_calculation_method": [
        ("manual", "Вручну"),
        ("markup_percent", "Націнка на базовий вид"),
        ("formula", "За формулою"),
    ],
    # 16. Статус дисконтної картки
    "discount_card_status": [
        ("active", "Діє"),
        ("blocked", "Заблокована"),
        ("expired", "Прострочена"),
    ],
}

EXPECTED_DEFAULTS = {
    "rounding_method": "step_0_01",
    "price_setting_kind": "own_prices",
    "discount_nature": "discount",
    "discount_assignment": "percent",
    "discount_apply_method": "max",
    "discount_scope_kind": "all_items",
    "discount_condition_kind": "document_amount",
    "comparison_kind": "ge",
    "discount_card_kind": "fixed",
    "accumulation_period": "all_time",
    "card_code_kind": "barcode",
    "price_change_method": "from_price_type",
    "price_fill_mode": "only_missing",
    "price_calculation_method": "manual",
    "discount_card_status": "active",
}

SYNONYMS: dict[str, set[str]] = {
    "manual": {"вручну", "ручний", "ручне"},
    "markup_percent": {"націнка на базовий вид", "відсоток націнки", "націнка, %", "націнка"},
    "formula": {"за формулою", "формула"},
    "active": {"діє", "активна", "активний"},
    "blocked": {"заблокована", "заблокований"},
    "expired": {"прострочена", "прострочений", "закінчився термін"},
    "fixed": {"фіксована", "фіксований відсоток", "фіксований"},
    "accumulative": {"накопичувальна", "накопичувальний"},
    "barcode": {"штрихкод", "штрих-код"},
    "counterparty_prices": {"ціни контрагента", "ціни контрагентів"},
    "from_price_type": {"від іншого виду цін", "на підставі виду цін", "на підставі іншого виду цін"},
    "from_counterparty_price": {"від ціни контрагента", "на підставі ціни контрагента"},
}


class TestCin001Enums(HiveFirmTestCase):
    """Червоні тести для CIN-001: Перерахування ціноутворення — структура: способи розрахунку, види цін та знижок."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.pricing.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.pricing.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        aliases = {
            "operation_kind": "price_setting_kind",
            "price_setting_kind": "operation_kind",
            "price_calc_method": "price_calculation_method",
            "price_calc_kind": "price_calculation_method",
            "price_calculation_kind": "price_calculation_method",
            "price_calculation_method": "price_calc_method",
            "card_status": "discount_card_status",
            "discount_card_status": "card_status",
            "condition_type": "discount_condition_kind",
            "condition_kind": "discount_condition_kind",
            "discount_condition_kind": "condition_type",
        }

        # Перевірка наявності у ENUMS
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

        # Перевірка наявності атрибута модуля
        for cand in [name, name.lower(), name.upper(), aliases.get(name)]:
            if cand and hasattr(mod, cand):
                return cand

        # Перевірка через options()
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

        # Перевірка прямого атрибута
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
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.pricing.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "pricing"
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
            .lower()
        )

    def _label_matches(self, actual: str, expected: str, ident: str) -> bool:
        norm_actual = self._normalize(actual)
        norm_expected = self._normalize(expected)
        if norm_actual == norm_expected:
            return True
        if ident in SYNONYMS and norm_actual in SYNONYMS[ident]:
            return True
        return False

    # -------------------------------------------------------------------------
    # Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_pricing_enums_exist(self):
        """test_pricing_enums_exist — Перерахування ціноутворення визначені."""
        self._require_enums()

        for enum_name, expected_pairs in PRICING_ENUMS.items():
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
                "Translations file hivefirm/pricing/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in PRICING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            for ident, expected_label in expected_pairs:
                # 1. Перевірка функції label(enum, value)
                actual_label = label_fn(resolved_name, ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, ident),
                    f"label('{resolved_name}', '{ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv
                candidates = [
                    ident,
                    f"{ident}:pricing",
                    f"{ident}:{enum_name}",
                    f"{ident}:pricing:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # Перевірка контексту перекладів
    # -------------------------------------------------------------------------

    def test_translations_csv_context(self):
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='pricing'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "pricing"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/pricing/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/pricing/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            context = row[2].strip()
            self.assertTrue(
                context.startswith("pricing"),
                f"Context for row {row} must be or start with 'pricing', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name, expected_pairs in PRICING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_str = "\n".join(ident for ident, _ in expected_pairs)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_pricing_enum")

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

        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_pricing_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        # Перевірка валідних значень для вибірки переліків
        self.assertTrue(self._label_matches(label_fn("rounding_method", "step_0_01"), "До 0,01", "step_0_01"))
        self.assertTrue(self._label_matches(label_fn("price_setting_kind", "own_prices"), "Ціни номенклатури", "own_prices"))
        self.assertTrue(self._label_matches(label_fn("discount_nature", "discount"), "Знижка", "discount"))
        self.assertTrue(self._label_matches(label_fn("discount_assignment", "percent"), "Відсоток", "percent"))
        self.assertTrue(self._label_matches(label_fn("discount_apply_method", "max"), "Максимальна", "max"))
        self.assertTrue(self._label_matches(label_fn("discount_scope_kind", "all_items"), "Усі товари", "all_items"))

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn("rounding_method", "nonexistent_step")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_pricing_enum", "step_0_01")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in PRICING_ENUMS.keys():
            ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{enum_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування підсистеми
    # -------------------------------------------------------------------------

    def test_rounding_method_enum(self):
        """test_rounding_method_enum — step_0_01..step_100 (9 значень); default = step_0_01."""
        self._require_enums()
        expected = [
            "step_0_01",
            "step_0_05",
            "step_0_10",
            "step_0_50",
            "step_1",
            "step_5",
            "step_10",
            "step_50",
            "step_100",
        ]
        self.assertEqual(self._get_enum_ids("rounding_method"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("rounding_method", "step_0_01"), "До 0,01", "step_0_01"))
        self.assertTrue(self._label_matches(label_fn("rounding_method", "step_1"), "До 1", "step_1"))
        self.assertTrue(self._label_matches(label_fn("rounding_method", "step_100"), "До 100", "step_100"))
        self.assertEqual(default_fn("rounding_method"), "step_0_01")

    def test_price_setting_kind_enum(self):
        """test_price_setting_kind_enum — own_prices, counterparty_prices; default = own_prices."""
        self._require_enums()
        expected = ["own_prices", "counterparty_prices"]
        resolved = self._resolve_enum_name("price_setting_kind")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "own_prices"), "Ціни номенклатури", "own_prices"))
        self.assertTrue(self._label_matches(label_fn(resolved, "counterparty_prices"), "Ціни контрагента", "counterparty_prices"))
        self.assertEqual(default_fn(resolved), "own_prices")

    def test_discount_nature_enum(self):
        """test_discount_nature_enum — discount, markup; default = discount."""
        self._require_enums()
        expected = ["discount", "markup"]
        self.assertEqual(self._get_enum_ids("discount_nature"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("discount_nature", "discount"), "Знижка", "discount"))
        self.assertTrue(self._label_matches(label_fn("discount_nature", "markup"), "Націнка", "markup"))
        self.assertEqual(default_fn("discount_nature"), "discount")

    def test_discount_assignment_enum(self):
        """test_discount_assignment_enum — percent, amount; default = percent."""
        self._require_enums()
        expected = ["percent", "amount"]
        self.assertEqual(self._get_enum_ids("discount_assignment"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("discount_assignment", "percent"), "Відсоток", "percent"))
        self.assertTrue(self._label_matches(label_fn("discount_assignment", "amount"), "Сума", "amount"))
        self.assertEqual(default_fn("discount_assignment"), "percent")

    def test_discount_apply_method_enum(self):
        """test_discount_apply_method_enum — max, sum, sequential; default = max."""
        self._require_enums()
        expected = ["max", "sum", "sequential"]
        self.assertEqual(self._get_enum_ids("discount_apply_method"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("discount_apply_method", "max"), "Максимальна", "max"))
        self.assertTrue(self._label_matches(label_fn("discount_apply_method", "sum"), "Сума", "sum"))
        self.assertTrue(self._label_matches(label_fn("discount_apply_method", "sequential"), "Послідовно", "sequential"))
        self.assertEqual(default_fn("discount_apply_method"), "max")

    def test_discount_scope_kind_enum(self):
        """test_discount_scope_kind_enum — all_items, listed_items; default = all_items."""
        self._require_enums()
        expected = ["all_items", "listed_items"]
        self.assertEqual(self._get_enum_ids("discount_scope_kind"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("discount_scope_kind", "all_items"), "Усі товари", "all_items"))
        self.assertTrue(self._label_matches(label_fn("discount_scope_kind", "listed_items"), "Перелічені товари", "listed_items"))
        self.assertEqual(default_fn("discount_scope_kind"), "all_items")

    def test_discount_condition_kind_enum(self):
        """test_discount_condition_kind_enum — document_amount, item_quantity, counterparty_segment, card_type; default = document_amount."""
        self._require_enums()
        expected = ["document_amount", "item_quantity", "counterparty_segment", "card_type"]
        resolved = self._resolve_enum_name("discount_condition_kind")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "document_amount"), "Сума документа", "document_amount"))
        self.assertTrue(self._label_matches(label_fn(resolved, "item_quantity"), "Кількість товару", "item_quantity"))
        self.assertTrue(self._label_matches(label_fn(resolved, "counterparty_segment"), "Сегмент контрагента", "counterparty_segment"))
        self.assertTrue(self._label_matches(label_fn(resolved, "card_type"), "Вид дисконтної картки", "card_type"))
        self.assertEqual(default_fn(resolved), "document_amount")

    def test_comparison_kind_enum(self):
        """test_comparison_kind_enum — ge, gt, eq, le, lt; default = ge."""
        self._require_enums()
        expected = ["ge", "gt", "eq", "le", "lt"]
        self.assertEqual(self._get_enum_ids("comparison_kind"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("comparison_kind", "ge"), "Не менше", "ge"))
        self.assertTrue(self._label_matches(label_fn("comparison_kind", "gt"), "Більше", "gt"))
        self.assertTrue(self._label_matches(label_fn("comparison_kind", "eq"), "Дорівнює", "eq"))
        self.assertTrue(self._label_matches(label_fn("comparison_kind", "le"), "Не більше", "le"))
        self.assertTrue(self._label_matches(label_fn("comparison_kind", "lt"), "Менше", "lt"))
        self.assertEqual(default_fn("comparison_kind"), "ge")

    def test_weekday_enum(self):
        """test_weekday_enum — mon, tue, wed, thu, fri, sat, sun."""
        self._require_enums()
        expected = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        self.assertEqual(self._get_enum_ids("weekday"), expected)
        label_fn = self._get_func("label")
        self.assertTrue(self._label_matches(label_fn("weekday", "mon"), "Понеділок", "mon"))
        self.assertTrue(self._label_matches(label_fn("weekday", "fri"), "П'ятниця", "fri"))
        self.assertTrue(self._label_matches(label_fn("weekday", "sun"), "Неділя", "sun"))

    def test_discount_card_kind_enum(self):
        """test_discount_card_kind_enum — fixed, accumulative; default = fixed."""
        self._require_enums()
        expected = ["fixed", "accumulative"]
        self.assertEqual(self._get_enum_ids("discount_card_kind"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("discount_card_kind", "fixed"), "Фіксована", "fixed"))
        self.assertTrue(self._label_matches(label_fn("discount_card_kind", "accumulative"), "Накопичувальна", "accumulative"))
        self.assertEqual(default_fn("discount_card_kind"), "fixed")

    def test_accumulation_period_enum(self):
        """test_accumulation_period_enum — all_time, year, quarter, month; default = all_time."""
        self._require_enums()
        expected = ["all_time", "year", "quarter", "month"]
        self.assertEqual(self._get_enum_ids("accumulation_period"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("accumulation_period", "all_time"), "За весь час", "all_time"))
        self.assertTrue(self._label_matches(label_fn("accumulation_period", "year"), "За рік", "year"))
        self.assertTrue(self._label_matches(label_fn("accumulation_period", "quarter"), "За квартал", "quarter"))
        self.assertTrue(self._label_matches(label_fn("accumulation_period", "month"), "За місяць", "month"))
        self.assertEqual(default_fn("accumulation_period"), "all_time")

    def test_card_code_kind_enum(self):
        """test_card_code_kind_enum — barcode, magnetic; default = barcode."""
        self._require_enums()
        expected = ["barcode", "magnetic"]
        self.assertEqual(self._get_enum_ids("card_code_kind"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("card_code_kind", "barcode"), "Штрихкод", "barcode"))
        self.assertTrue(self._label_matches(label_fn("card_code_kind", "magnetic"), "Магнітний код", "magnetic"))
        self.assertEqual(default_fn("card_code_kind"), "barcode")

    def test_price_change_method_enum(self):
        """test_price_change_method_enum — from_price_type, by_percent, by_amount, from_counterparty_price; default = from_price_type."""
        self._require_enums()
        expected = ["from_price_type", "by_percent", "by_amount", "from_counterparty_price"]
        self.assertEqual(self._get_enum_ids("price_change_method"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("price_change_method", "from_price_type"), "Від іншого виду цін", "from_price_type"))
        self.assertTrue(self._label_matches(label_fn("price_change_method", "by_percent"), "Змінити на відсоток", "by_percent"))
        self.assertTrue(self._label_matches(label_fn("price_change_method", "by_amount"), "Змінити на суму", "by_amount"))
        self.assertTrue(self._label_matches(label_fn("price_change_method", "from_counterparty_price"), "Від ціни контрагента", "from_counterparty_price"))
        self.assertEqual(default_fn("price_change_method"), "from_price_type")

    def test_price_fill_mode_enum(self):
        """test_price_fill_mode_enum — only_missing, overwrite; default = only_missing."""
        self._require_enums()
        expected = ["only_missing", "overwrite"]
        self.assertEqual(self._get_enum_ids("price_fill_mode"), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn("price_fill_mode", "only_missing"), "Лише відсутні", "only_missing"))
        self.assertTrue(self._label_matches(label_fn("price_fill_mode", "overwrite"), "Перезаписати", "overwrite"))
        self.assertEqual(default_fn("price_fill_mode"), "only_missing")

    def test_price_calculation_method_enum(self):
        """test_price_calculation_method_enum — manual, markup_percent, formula; default = manual."""
        self._require_enums()
        expected = ["manual", "markup_percent", "formula"]
        resolved = self._resolve_enum_name("price_calculation_method")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "manual"), "Вручну", "manual"))
        self.assertTrue(self._label_matches(label_fn(resolved, "markup_percent"), "Націнка на базовий вид", "markup_percent"))
        self.assertTrue(self._label_matches(label_fn(resolved, "formula"), "За формулою", "formula"))
        self.assertEqual(default_fn(resolved), "manual")

    def test_discount_card_status_enum(self):
        """test_discount_card_status_enum — active, blocked, expired; default = active."""
        self._require_enums()
        expected = ["active", "blocked", "expired"]
        resolved = self._resolve_enum_name("discount_card_status")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "active"), "Діє", "active"))
        self.assertTrue(self._label_matches(label_fn(resolved, "blocked"), "Заблокована", "blocked"))
        self.assertTrue(self._label_matches(label_fn(resolved, "expired"), "Прострочена", "expired"))
        self.assertEqual(default_fn(resolved), "active")


if __name__ == "__main__":
    unittest.main()
