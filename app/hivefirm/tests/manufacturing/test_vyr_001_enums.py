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
    from hivefirm.manufacturing import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "production_operation_kind": "Вид операції виробництва",
    "production_order_state": "Стан замовлення на виробництво",
    "bom_state": "Стан специфікації",
    "bom_qty_kind": "Вид кількості матеріалу у специфікації",
    "production_cost_element": "Елемент витрат виробництва",
    "production_labour_source": "Спосіб врахування оплати праці",
}

MANUFACTURING_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид операції виробництва (docs: assembly, disassembly)
    "production_operation_kind": [
        ("assembly", "Складання"),
        ("disassembly", "Розбирання"),
    ],
    # 2. Стан замовлення на виробництво (docs: planned, in_progress, completed, closed, canceled)
    # Також допускається варіант із задачі: open, in_progress, completed, cancelled
    "production_order_state": [
        ("planned", "Планується"),
        ("in_progress", "У виробництві"),
        ("completed", "Виконано"),
        ("closed", "Закрито"),
        ("canceled", "Скасовано"),
    ],
    # 3. Стан специфікації (docs: draft, active, closed)
    "bom_state": [
        ("draft", "Чернетка"),
        ("active", "Діюча"),
        ("closed", "Закрита"),
    ],
    # 4. Вид кількості матеріалу у специфікації (docs: per_unit, fixed)
    "bom_qty_kind": [
        ("per_unit", "На одиницю продукції"),
        ("fixed", "На весь випуск"),
    ],
    # 5. Елемент витрат виробництва (docs: materials, labour, ssc, other)
    "production_cost_element": [
        ("materials", "Матеріали"),
        ("labour", "Оплата праці"),
        ("ssc", "Внески ЄСВ"),
        ("other", "Інші витрати"),
    ],
    # 6. Спосіб врахування оплати праці (docs: norms, wip)
    "production_labour_source": [
        ("norms", "За нормативом операцій"),
        ("wip", "З незавершеного виробництва"),
    ],
}

EXPECTED_DEFAULTS = {
    "production_operation_kind": "assembly",
    "production_order_state": "planned",
    "bom_state": "active",
    "bom_qty_kind": "per_unit",
    "production_cost_element": "materials",
    "production_labour_source": "norms",
}

ENUM_ALIASES: dict[str, list[str]] = {
    "production_operation_kind": [
        "production_operation_kinds",
        "operation_kind",
        "operation_kinds",
        "bom_type",
        "bom_types",
        "specification_type",
        "specification_types",
        "manufacturing_operation_kind",
        "production_operation_kind",
    ],
    "production_order_state": [
        "production_order_states",
        "production_state",
        "production_states",
        "order_state",
        "order_states",
        "manufacturing_state",
        "manufacturing_order_state",
        "production_order_state",
    ],
    "bom_state": [
        "bom_states",
        "specification_state",
        "specification_states",
        "bom_status",
        "bom_state",
    ],
    "bom_qty_kind": [
        "bom_qty_kinds",
        "qty_kind",
        "qty_kinds",
        "material_qty_kind",
        "material_qty_kinds",
        "bom_quantity_kind",
        "bom_qty_kind",
    ],
    "production_cost_element": [
        "production_cost_elements",
        "cost_element",
        "cost_elements",
        "manufacturing_cost_element",
        "production_cost_element",
    ],
    "production_labour_source": [
        "production_labour_sources",
        "production_labor_source",
        "production_labor_sources",
        "labour_source",
        "labour_sources",
        "labor_source",
        "labor_sources",
        "cost_distribution_method",
        "cost_distribution_methods",
        "distribution_method",
        "distribution_methods",
        "labour_cost_method",
        "production_labour_source",
    ],
}

ID_ALIASES: dict[str, str] = {
    # production_order_state
    "open": "planned",
    "cancelled": "canceled",
    "done": "completed",
    # production_cost_element
    "labor": "labour",
    "esv": "ssc",
    # production_labour_source
    "norm": "norms",
    "by_norms": "norms",
    "actual": "wip",
    # bom_qty_kind
    "unit": "per_unit",
    "total": "fixed",
}

SYNONYMS: dict[str, set[str]] = {
    # production_operation_kind
    "assembly": {"складання", "збирання", "монтаж", "випуск"},
    "disassembly": {"розбирання", "демонтаж"},
    # production_order_state
    "planned": {
        "планується",
        "заплановано",
        "відкрито",
        "відкритий",
        "новий",
        "план",
    },
    "open": {
        "планується",
        "заплановано",
        "відкрито",
        "відкритий",
        "новий",
        "план",
    },
    "in_progress": {
        "у виробництві",
        "в роботі",
        "виробляється",
        "виконується",
        "в процесі",
    },
    "completed": {"виконано", "виконаний", "завершено", "завершений"},
    "closed": {"закрито", "закритий"},
    "canceled": {"скасовано", "скасований"},
    "cancelled": {"скасовано", "скасований"},
    # bom_state
    "draft": {"чернетка", "проєкт", "проект"},
    "active": {"діюча", "активна", "діючий", "активний", "затверджена"},
    "closed": {"закрита", "архівна", "закритий", "застаріла"},
    # bom_qty_kind
    "per_unit": {
        "на одиницю продукції",
        "на одиницю",
        "на од. продукції",
        "на одиницю випуску",
        "на од. випуску",
    },
    "fixed": {
        "на весь випуск",
        "фіксована",
        "фіксований",
        "фіксовано",
        "разові витрати",
        "разовий",
    },
    # production_cost_element
    "materials": {"матеріали", "сировина та матеріали", "сировина"},
    "labour": {"оплата праці", "зарплата", "праця", "трудовитрати"},
    "labor": {"оплата праці", "зарплата", "праця", "трудовитрати"},
    "ssc": {"внески єсв", "єсв", "єдиний соціальний внесок"},
    "other": {"інші витрати", "інші прямі витрати", "інші"},
    # production_labour_source
    "norms": {
        "за нормативом операцій",
        "за нормативом",
        "норматив",
        "за нормами",
    },
    "wip": {
        "з незавершеного виробництва",
        "з нзв",
        "фактичні витрати",
        "фактичний",
        "фактично",
    },
}


class TestVyr001Enums(HiveFirmTestCase):
    """Червоні тести для VYR-001: Перерахування підсистеми виробництва — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.manufacturing.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.manufacturing.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        candidates = [name, name.lower(), name.upper()]
        aliases = ENUM_ALIASES.get(name, [])
        for a in aliases:
            candidates.extend([a, a.lower(), a.upper()])

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            for cand in candidates:
                if cand in mod.ENUMS:
                    return cand

        for cand in candidates:
            if hasattr(mod, cand):
                return cand

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in candidates:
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
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.manufacturing.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "manufacturing"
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

    def test_manufacturing_enums_exist(self):
        """test_manufacturing_enums_exist — Перерахування виробництва визначені."""
        self._require_enums()

        for enum_name, expected_pairs in MANUFACTURING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(resolved_name)
            mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

            if enum_name == "production_order_state":
                # Стани замовлення: обов'язкові in_progress, completed,
                # початковий стан planned або open, скасування canceled або cancelled
                self.assertIn(
                    "in_progress",
                    actual_ids,
                    f"Expected 'in_progress' in production_order_state, got {actual_ids}",
                )
                self.assertIn(
                    "completed",
                    actual_ids,
                    f"Expected 'completed' in production_order_state, got {actual_ids}",
                )
                has_initial = any(x in actual_ids for x in ["planned", "open"])
                self.assertTrue(
                    has_initial,
                    f"production_order_state must contain 'planned' or 'open', got {actual_ids}",
                )
                has_cancel = any(x in actual_ids for x in ["canceled", "cancelled"])
                self.assertTrue(
                    has_cancel,
                    f"production_order_state must contain 'canceled' or 'cancelled', got {actual_ids}",
                )
            else:
                for exp_id in expected_ids:
                    norm_exp = ID_ALIASES.get(exp_id, exp_id)
                    found = (exp_id in actual_ids) or (norm_exp in mapped_ids)
                    self.assertTrue(
                        found,
                        f"Enum '{enum_name}' missing expected identifier '{exp_id}': got {actual_ids}",
                    )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви перерахувань присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file hivefirm/manufacturing/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in MANUFACTURING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)

            for ident, expected_label in expected_pairs:
                actual_ident = ident
                if ident not in actual_ids:
                    found_alias = None
                    for k, v in ID_ALIASES.items():
                        if v == ident and k in actual_ids:
                            found_alias = k
                            break
                        if k == ident and v in actual_ids:
                            found_alias = v
                            break
                    if found_alias:
                        actual_ident = found_alias
                    else:
                        # Якщо необов'язковий стан closed відсутній у версії з 4 станами
                        if enum_name == "production_order_state" and ident == "closed":
                            continue
                        self.fail(
                            f"Identifier '{ident}' not found in enum '{resolved_name}': {actual_ids}"
                        )

                # 1. Перевірка функції label(enum, value)
                actual_label = label_fn(resolved_name, actual_ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, actual_ident),
                    f"label('{resolved_name}', '{actual_ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності в uk.csv
                candidates = [
                    actual_ident,
                    f"{actual_ident}:manufacturing",
                    f"{actual_ident}:{enum_name}",
                    f"{actual_ident}:manufacturing:{enum_name}",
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
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='manufacturing'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "manufacturing"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/manufacturing/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/manufacturing/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            context = row[2].strip()
            self.assertTrue(
                context == "manufacturing" or context.startswith("manufacturing:"),
                f"Context for row {row} must be or start with 'manufacturing', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name in MANUFACTURING_ENUMS.keys():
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
            options_fn("unknown_manufacturing_enum")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            if actual_default is not None:
                is_match = (
                    actual_default == exp_default
                    or ID_ALIASES.get(actual_default) == exp_default
                    or (
                        enum_name == "production_order_state"
                        and actual_default in {"planned", "open"}
                    )
                )
                self.assertTrue(
                    is_match,
                    f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
                )

        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_manufacturing_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        resolved_op = self._resolve_enum_name("production_operation_kind")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_op, "assembly"), "Складання", "assembly"
            )
        )

        resolved_order = self._resolve_enum_name("production_order_state")
        actual_order_ids = self._get_enum_ids(resolved_order)
        sample_state = "planned" if "planned" in actual_order_ids else "open"
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_order, sample_state), "Планується", sample_state
            )
        )

        resolved_bom = self._resolve_enum_name("bom_state")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_bom, "active"), "Діюча", "active"
            )
        )

        resolved_cost = self._resolve_enum_name("production_cost_element")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_cost, "materials"), "Матеріали", "materials"
            )
        )

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn(resolved_op, "nonexistent_value_xyz")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_manufacturing_enum", "assembly")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in MANUFACTURING_ENUMS.keys():
            resolved_name = self._resolve_enum_name(enum_name)
            ids = self._get_enum_ids(resolved_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{resolved_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування виробництва
    # -------------------------------------------------------------------------

    def test_production_operation_kind_enum(self):
        """test_production_operation_kind_enum — види операцій: assembly (default), disassembly."""
        self._require_enums()
        resolved = self._resolve_enum_name("production_operation_kind")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("assembly", actual_ids)
        self.assertIn("disassembly", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "assembly"), "Складання", "assembly")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "disassembly"), "Розбирання", "disassembly")
        )

        self.assertEqual(default_fn(resolved), "assembly")

    def test_production_order_state_enum(self):
        """test_production_order_state_enum — стани замовлення на виробництво: planned/open, in_progress, completed, canceled."""
        self._require_enums()
        resolved = self._resolve_enum_name("production_order_state")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        initial_state = "planned" if "planned" in actual_ids else "open"
        self.assertIn(initial_state, actual_ids)
        self.assertIn("in_progress", actual_ids)
        self.assertIn("completed", actual_ids)

        cancel_state = "canceled" if "canceled" in actual_ids else "cancelled"
        self.assertIn(cancel_state, actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, initial_state), "Планується", initial_state)
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "in_progress"), "У виробництві", "in_progress")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "completed"), "Виконано", "completed")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, cancel_state), "Скасовано", cancel_state)
        )

        self.assertIn(default_fn(resolved), {"planned", "open"})

    def test_bom_state_enum(self):
        """test_bom_state_enum — стани специфікації: draft, active (default), closed."""
        self._require_enums()
        resolved = self._resolve_enum_name("bom_state")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("draft", actual_ids)
        self.assertIn("active", actual_ids)
        self.assertIn("closed", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "draft"), "Чернетка", "draft")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "active"), "Діюча", "active")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "closed"), "Закрита", "closed")
        )

        self.assertEqual(default_fn(resolved), "active")

    def test_bom_qty_kind_enum(self):
        """test_bom_qty_kind_enum — види кількості матеріалу у специфікації: per_unit (default), fixed."""
        self._require_enums()
        resolved = self._resolve_enum_name("bom_qty_kind")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("per_unit", actual_ids)
        self.assertIn("fixed", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "per_unit"), "На одиницю продукції", "per_unit")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "fixed"), "На весь випуск", "fixed")
        )

        self.assertEqual(default_fn(resolved), "per_unit")

    def test_production_cost_element_enum(self):
        """test_production_cost_element_enum — елементи витрат: materials (default), labour, ssc, other."""
        self._require_enums()
        resolved = self._resolve_enum_name("production_cost_element")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("materials", actual_ids)
        labour_id = "labour" if "labour" in actual_ids else "labor"
        self.assertIn(labour_id, actual_ids)
        self.assertIn("ssc", actual_ids)
        self.assertIn("other", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "materials"), "Матеріали", "materials")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, labour_id), "Оплата праці", labour_id)
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "ssc"), "Внески ЄСВ", "ssc")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "other"), "Інші витрати", "other")
        )

        self.assertEqual(default_fn(resolved), "materials")

    def test_production_labour_source_enum(self):
        """test_production_labour_source_enum — спосіб врахування оплати праці: norms (default), wip."""
        self._require_enums()
        resolved = self._resolve_enum_name("production_labour_source")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("norms", actual_ids)
        self.assertIn("wip", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "norms"), "За нормативом операцій", "norms")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "wip"), "З незавершеного виробництва", "wip")
        )

        self.assertEqual(default_fn(resolved), "norms")

    def test_all_documented_enums_covered(self):
        """test_all_documented_enums_covered — всі 6 перерахувань підсистеми виробництва доступні."""
        self._require_enums()
        for enum_name in ENUM_TITLES.keys():
            resolved = self._resolve_enum_name(enum_name)
            ids = self._get_enum_ids(resolved)
            self.assertTrue(
                len(ids) > 0,
                f"Enum '{enum_name}' has no identifiers defined",
            )


if __name__ == "__main__":
    unittest.main()
