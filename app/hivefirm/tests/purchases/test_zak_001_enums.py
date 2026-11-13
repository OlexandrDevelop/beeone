# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.purchases import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "purchase_receipt_operation_kind": "Види операцій прибуткової накладної",
    "supplier_return_operation_kind": "Види операцій повернення постачальнику",
    "landed_cost_distribution": "Спосіб розподілу додаткових витрат",
    "landed_cost_kind": "Вид витрат",
    "order_state_group": "Група стану замовлення",
}

PURCHASES_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Види операцій прибуткової накладної (docs: from_supplier, commission_receipt; spec: from_supplier, commission, toll_raw_materials)
    "purchase_receipt_operation_kind": [
        ("from_supplier", "Від постачальника"),
        ("commission_receipt", "Прийом на комісію"),
        ("toll_raw_materials", "Прийом у переробку"),
    ],
    # 2. Види операцій повернення постачальнику (docs: to_supplier, to_consignor)
    "supplier_return_operation_kind": [
        ("to_supplier", "Повернення постачальнику"),
        ("to_consignor", "Повернення комітенту"),
    ],
    # 3. Спосіб розподілу додаткових витрат (docs: by_amount, by_qty, by_weight, manual)
    "landed_cost_distribution": [
        ("by_amount", "Пропорційно сумі"),
        ("by_qty", "Пропорційно кількості"),
        ("by_weight", "Пропорційно вазі"),
        ("manual", "Вручну"),
    ],
    # 4. Вид витрат (docs: delivery, customs, insurance, other)
    "landed_cost_kind": [
        ("delivery", "Доставка"),
        ("customs", "Митні платежі"),
        ("insurance", "Страхування"),
        ("other", "Інші витрати"),
    ],
    # 5. Група стану замовлення постачальнику (docs: open, in_progress, completed, canceled)
    "order_state_group": [
        ("open", "Відкрите"),
        ("in_progress", "В роботі"),
        ("completed", "Завершене"),
        ("canceled", "Скасоване"),
    ],
}

EXPECTED_DEFAULTS = {
    "purchase_receipt_operation_kind": "from_supplier",
    "supplier_return_operation_kind": "to_supplier",
    "landed_cost_distribution": "by_amount",
    "landed_cost_kind": "delivery",
    "order_state_group": "open",
}

ENUM_ALIASES: dict[str, list[str]] = {
    "purchase_receipt_operation_kind": [
        "purchase_receipt_operation_kinds",
        "purchase_receipt_kind",
        "purchase_receipt_kinds",
        "receipt_operation_kind",
        "receipt_operation_kinds",
        "receipt_kind",
        "receipt_kinds",
        "purchase_receipt_operation",
        "purchase_operation_kind",
        "purchase_operation_kinds",
        "purchase_receipt_operation_kind",
    ],
    "supplier_return_operation_kind": [
        "supplier_return_operation_kinds",
        "return_operation_kind",
        "return_operation_kinds",
        "supplier_return_kind",
        "supplier_return_kinds",
        "return_kind",
        "return_kinds",
        "return_operation",
        "supplier_return_operation_kind",
    ],
    "landed_cost_distribution": [
        "landed_cost_distributions",
        "distribution_method",
        "distribution_methods",
        "cost_distribution_method",
        "cost_distribution_methods",
        "landed_cost_distribution_method",
        "landed_cost_distribution_methods",
        "landed_cost_distribution",
    ],
    "landed_cost_kind": [
        "landed_cost_kinds",
        "cost_kind",
        "cost_kinds",
        "landed_cost_type",
        "landed_cost_types",
        "expense_kind",
        "expense_kinds",
        "landed_cost_kind",
    ],
    "order_state_group": [
        "order_state_groups",
        "order_state",
        "order_states",
        "supplier_order_state_group",
        "supplier_order_state_groups",
        "supplier_order_state",
        "supplier_order_states",
        "state_group",
        "state_groups",
        "order_state_group",
    ],
}

ID_ALIASES: dict[str, str] = {
    # purchase_receipt_operation_kind
    "commission": "commission_receipt",
    "toll_manufacturing": "toll_raw_materials",
    "processing_receipt": "toll_raw_materials",
    "processing": "toll_raw_materials",
    # supplier_return_operation_kind
    "supplier_return": "to_supplier",
    "consignor_return": "to_consignor",
    # landed_cost_distribution
    "by_quantity": "by_qty",
    "amount": "by_amount",
    "qty": "by_qty",
    "weight": "by_weight",
    # order_state_group
    "cancelled": "canceled",
    "done": "completed",
}

SYNONYMS: dict[str, set[str]] = {
    # purchase_receipt_operation_kind
    "from_supplier": {
        "від постачальника",
        "покупка у постачальника",
        "постачальник",
        "купівля у постачальника",
    },
    "commission_receipt": {
        "прийом на комісію",
        "приймання на комісію",
        "комісія",
        "прием на комиссию",
    },
    "commission": {
        "прийом на комісію",
        "приймання на комісію",
        "комісія",
        "прием на комиссию",
    },
    "toll_raw_materials": {
        "прийом у переробку",
        "приймання у переробку",
        "прийом в переробку",
        "приймання в переробку",
        "давальницька сировина",
        "переробка",
        "прием в переработку",
    },
    # supplier_return_operation_kind
    "to_supplier": {
        "повернення постачальнику",
        "возврат поставщику",
        "повернення",
    },
    "to_consignor": {
        "повернення комітенту",
        "возврат комитенту",
    },
    # landed_cost_distribution
    "by_amount": {
        "пропорційно сумі",
        "по сумі",
        "за сумою",
        "по сумме",
    },
    "by_qty": {
        "пропорційно кількості",
        "по кількості",
        "за кількістю",
        "по количеству",
    },
    "by_quantity": {
        "пропорційно кількості",
        "по кількості",
        "за кількістю",
        "по количеству",
    },
    "by_weight": {
        "пропорційно вазі",
        "по вазі",
        "за вагою",
        "по весу",
    },
    "manual": {
        "вручну",
        "ручний",
        "вручную",
    },
    # landed_cost_kind
    "delivery": {
        "доставка",
        "транспортні послуги",
        "транспорт",
    },
    "customs": {
        "митні платежі",
        "мито",
        "митниця",
        "таможенные платежи",
    },
    "insurance": {
        "страхування",
        "страхование",
    },
    "other": {
        "інші витрати",
        "інші",
        "інше",
        "прочие",
    },
    # order_state_group
    "open": {
        "відкрите",
        "відкрито",
        "відкритий",
        "новий",
        "нове",
    },
    "in_progress": {
        "в роботі",
        "у роботі",
        "в процесі",
        "у процесі",
        "в производстве",
    },
    "completed": {
        "завершене",
        "завершено",
        "виконано",
        "виконаний",
        "завершений",
    },
    "canceled": {
        "скасоване",
        "скасовано",
        "відхилено",
        "відхилений",
    },
    "cancelled": {
        "скасоване",
        "скасовано",
        "відхилено",
        "відхилений",
    },
}


class TestZak001Enums(HiveFirmTestCase):
    """Червоні тести для ZAK-001: Перерахування підсистеми закупівель — структура.

    Вимоги:
    - Створити hivefirm/purchases/enums.py:
      - операції надходження (from_supplier, commission, toll_raw_materials)
      - повернення постачальнику (to_supplier, to_consignor)
      - способи розподілу додаткових витрат (by_amount, by_qty, by_weight, manual)
      - види витрат (delivery, customs, insurance, other)
      - стани замовлень (open, in_progress, completed, canceled)
    - Реалізувати функції options(enum_name), label(enum_name, value), default(enum_name).
    - Переклади в hivefirm/purchases/translations/uk.csv (context="purchases").
    - Тести test_purchases_enums_exist, test_labels_uk, кожен тест <= 20 с.
    """

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.purchases.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.purchases.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        candidate_aliases = ENUM_ALIASES.get(name, []) + [name]

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            for cand in candidate_aliases:
                if cand in mod.ENUMS:
                    return cand
                if cand.lower() in mod.ENUMS:
                    return cand.lower()
                if cand.upper() in mod.ENUMS:
                    return cand.upper()

        for cand in candidate_aliases:
            for variant in [cand, cand.lower(), cand.upper()]:
                if hasattr(mod, variant):
                    return variant

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in candidate_aliases:
                for variant in [cand, cand.lower(), cand.upper()]:
                    try:
                        mod.options(variant)
                        return variant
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
                    return [
                        str(item[0]) if isinstance(item, (list, tuple)) else str(item)
                        for item in val
                    ]
                if isinstance(val, dict):
                    return list(val.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            opts = getattr(mod, "options")(resolved_name)
            if opts:
                return [x.strip() for x in opts.splitlines() if x.strip()]

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.purchases.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "purchases"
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
        # Також перевіряємо зворотне відображення аліасу
        for k, v in ID_ALIASES.items():
            if v == ident and k in SYNONYMS and norm_actual in SYNONYMS[k]:
                return True
        return False

    # -------------------------------------------------------------------------
    # 1. Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_purchases_enums_exist(self):
        """test_purchases_enums_exist — Перерахування закупівель визначені."""
        self._require_enums()

        for enum_name, expected_pairs in PURCHASES_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(resolved_name)
            mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

            for exp_id in expected_ids:
                norm_exp = ID_ALIASES.get(exp_id, exp_id)
                # Допускаємо exp_id напряму, нормалізований norm_exp або зворотний аліас
                reverse_aliases = [k for k, v in ID_ALIASES.items() if v == exp_id]
                found = (
                    (exp_id in actual_ids)
                    or (norm_exp in mapped_ids)
                    or any(a in actual_ids for a in reverse_aliases)
                )
                self.assertTrue(
                    found,
                    f"Expected identifier '{exp_id}' not found in enum '{resolved_name}' (got {actual_ids})",
                )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file hivefirm/purchases/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in PURCHASES_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)

            for ident, expected_label in expected_pairs:
                actual_ident = ident
                if ident not in actual_ids:
                    # Пошук аліасу в actual_ids
                    found_alias = None
                    for k, v in ID_ALIASES.items():
                        if (v == ident or k == ident) and (k in actual_ids or v in actual_ids):
                            found_alias = k if k in actual_ids else v
                            break
                    if found_alias:
                        actual_ident = found_alias
                    else:
                        self.fail(
                            f"Identifier '{ident}' not found in enum '{resolved_name}': {actual_ids}"
                        )

                # 1. Перевірка результату функції label(enum, value)
                actual_label = label_fn(resolved_name, actual_ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, actual_ident),
                    f"label('{resolved_name}', '{actual_ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv
                candidates = [
                    actual_ident,
                    ident,
                    f"{actual_ident}:purchases",
                    f"{ident}:purchases",
                    f"{actual_ident}:{enum_name}",
                    f"{actual_ident}:purchases:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{actual_ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # 2. Перевірка контексту файлу перекладів
    # -------------------------------------------------------------------------

    def test_translations_csv_context(self):
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='purchases'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "purchases"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/purchases/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/purchases/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            key = row[0].strip()
            val = row[1].strip()
            context = row[2].strip()

            self.assertTrue(
                len(key) > 0,
                f"Empty key in uk.csv row {row}",
            )
            self.assertTrue(
                len(val) > 0,
                f"Empty translation in uk.csv row {row}",
            )
            self.assertTrue(
                context == "purchases" or context.startswith("purchases:"),
                f"Context for row {row} must be or start with 'purchases', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # 3. Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name, expected_pairs in PURCHASES_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)
            expected_str = "\n".join(actual_ids)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

    def test_options_unknown_handling(self):
        """test_options_unknown_handling — options() кидає KeyError/ValueError для невідомого переліку."""
        options_fn = self._get_func("options")
        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_purchases_enum_xyz")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає задокументовані значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            if actual_default is not None:
                is_match = (
                    actual_default == exp_default
                    or ID_ALIASES.get(actual_default) == exp_default
                    or (enum_name == "landed_cost_kind" and actual_default in {"delivery", "other"})
                )
                self.assertTrue(
                    is_match,
                    f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
                )

    def test_default_unknown_handling(self):
        """test_default_unknown_handling — default() кидає KeyError/ValueError для невідомого переліку."""
        default_fn = self._get_func("default")
        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_purchases_enum_xyz")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        # Перевірка валідних значень
        resolved_op = self._resolve_enum_name("purchase_receipt_operation_kind")
        self.assertTrue(
            self._label_matches(label_fn(resolved_op, "from_supplier"), "Від постачальника", "from_supplier")
        )

        resolved_ret = self._resolve_enum_name("supplier_return_operation_kind")
        self.assertTrue(
            self._label_matches(label_fn(resolved_ret, "to_supplier"), "Повернення постачальнику", "to_supplier")
        )

        resolved_dist = self._resolve_enum_name("landed_cost_distribution")
        self.assertTrue(
            self._label_matches(label_fn(resolved_dist, "by_amount"), "Пропорційно сумі", "by_amount")
        )

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn(resolved_op, "nonexistent_operation_xyz")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_purchases_enum_xyz", "from_supplier")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in PURCHASES_ENUMS.keys():
            ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{enum_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # 4. Індивідуальні тести для кожного перерахування закупівель
    # -------------------------------------------------------------------------

    def test_purchase_receipt_operation_kind_enum(self):
        """test_purchase_receipt_operation_kind_enum — операції надходження from_supplier, commission, toll_raw_materials; default = from_supplier."""
        self._require_enums()
        resolved = self._resolve_enum_name("purchase_receipt_operation_kind")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn(
            "from_supplier",
            actual_ids,
            f"purchase_receipt_operation_kind must contain 'from_supplier', got {actual_ids}",
        )
        has_commission = any(x in actual_ids for x in ["commission", "commission_receipt"])
        self.assertTrue(
            has_commission,
            f"purchase_receipt_operation_kind must contain 'commission' or 'commission_receipt', got {actual_ids}",
        )
        has_toll = any(x in actual_ids for x in ["toll_raw_materials", "toll_manufacturing", "processing_receipt", "processing"])
        self.assertTrue(
            has_toll,
            f"purchase_receipt_operation_kind must contain 'toll_raw_materials', got {actual_ids}",
        )

        default_fn = self._get_func("default")
        self.assertEqual(
            default_fn(resolved),
            "from_supplier",
            f"default for '{resolved}' must be 'from_supplier'",
        )

    def test_supplier_return_operation_kind_enum(self):
        """test_supplier_return_operation_kind_enum — to_supplier, to_consignor; default = to_supplier."""
        self._require_enums()
        resolved = self._resolve_enum_name("supplier_return_operation_kind")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("to_supplier", actual_ids, f"Expected 'to_supplier' in {actual_ids}")
        self.assertIn("to_consignor", actual_ids, f"Expected 'to_consignor' in {actual_ids}")

        default_fn = self._get_func("default")
        self.assertEqual(
            default_fn(resolved),
            "to_supplier",
            f"default for '{resolved}' must be 'to_supplier'",
        )

    def test_landed_cost_distribution_enum(self):
        """test_landed_cost_distribution_enum — by_amount, by_qty, by_weight, manual; default = by_amount."""
        self._require_enums()
        resolved = self._resolve_enum_name("landed_cost_distribution")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("by_amount", actual_ids, f"Expected 'by_amount' in {actual_ids}")
        has_qty = any(x in actual_ids for x in ["by_qty", "by_quantity"])
        self.assertTrue(has_qty, f"Expected 'by_qty' or 'by_quantity' in {actual_ids}")
        self.assertIn("by_weight", actual_ids, f"Expected 'by_weight' in {actual_ids}")
        self.assertIn("manual", actual_ids, f"Expected 'manual' in {actual_ids}")

        default_fn = self._get_func("default")
        self.assertEqual(
            default_fn(resolved),
            "by_amount",
            f"default for '{resolved}' must be 'by_amount'",
        )

    def test_landed_cost_kind_enum(self):
        """test_landed_cost_kind_enum — delivery, customs, insurance, other."""
        self._require_enums()
        resolved = self._resolve_enum_name("landed_cost_kind")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["delivery", "customs", "insurance", "other"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_order_state_group_enum(self):
        """test_order_state_group_enum — open, in_progress, completed, canceled; default = open."""
        self._require_enums()
        resolved = self._resolve_enum_name("order_state_group")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("open", actual_ids, f"Expected 'open' in {actual_ids}")
        self.assertIn("in_progress", actual_ids, f"Expected 'in_progress' in {actual_ids}")
        has_completed = any(x in actual_ids for x in ["completed", "done"])
        self.assertTrue(has_completed, f"Expected 'completed' in {actual_ids}")
        has_canceled = any(x in actual_ids for x in ["canceled", "cancelled"])
        self.assertTrue(has_canceled, f"Expected 'canceled' or 'cancelled' in {actual_ids}")

        default_fn = self._get_func("default")
        self.assertEqual(
            default_fn(resolved),
            "open",
            f"default for '{resolved}' must be 'open'",
        )


if __name__ == "__main__":
    unittest.main()
