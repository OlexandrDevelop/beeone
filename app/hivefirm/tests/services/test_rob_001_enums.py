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
    from hivefirm.services import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "resource_type": "Тип ресурсу",
    "worked_time_kind": "Вид запису відпрацьованого часу",
    "piecework_state": "Стан відрядного наряду",
    "load_kind": "Вид завантаження ресурсу",
    "planning_periodicity": "Періодичність планування",
}

SERVICES_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Тип ресурсу (docs: employee, equipment, workplace, room; prompt: employee, team, equipment)
    "resource_type": [
        ("employee", "Співробітник"),
        ("equipment", "Обладнання"),
        ("workplace", "Робоче місце"),
        ("room", "Приміщення"),
    ],
    # 2. Вид запису відпрацьованого часу (docs: hourly, piecework)
    "worked_time_kind": [
        ("hourly", "Погодинний"),
        ("piecework", "Відрядний"),
    ],
    # 3. Стан відрядного наряду (docs: done, paid)
    "piecework_state": [
        ("done", "Виконано"),
        ("paid", "Оплачено"),
    ],
    # 4. Вид завантаження ресурсу (docs: work_order, unavailable)
    "load_kind": [
        ("work_order", "Замовлення-наряд"),
        ("unavailable", "Недоступність"),
    ],
    # 5. Періодичність планування / Режим планувальника (docs: day, week, month)
    "planning_periodicity": [
        ("day", "День"),
        ("week", "Тиждень"),
        ("month", "Місяць"),
    ],
}

EXPECTED_DEFAULTS = {
    "resource_type": "equipment",
    "worked_time_kind": "hourly",
    "piecework_state": "done",
    "load_kind": "work_order",
    "planning_periodicity": "week",
}

ENUM_ALIASES: dict[str, list[str]] = {
    "resource_type": [
        "resource_types",
        "resource_kind_type",
        "resource_kind_types",
        "resource_type",
    ],
    "worked_time_kind": [
        "worked_time_kinds",
        "work_time_kind",
        "work_time_kinds",
        "time_record_kind",
        "time_record_kinds",
        "worked_time_kind",
    ],
    "piecework_state": [
        "piecework_states",
        "piecework_order_state",
        "piecework_order_states",
        "work_order_state",
        "work_order_states",
        "job_order_state",
        "job_order_states",
        "order_state",
        "piecework_state",
    ],
    "load_kind": [
        "load_kinds",
        "resource_load_kind",
        "resource_load_kinds",
        "load_kind",
    ],
    "planning_periodicity": [
        "planning_periodicity",
        "planning_periodicities",
        "planner_periodicity",
        "planner_periodicities",
        "planner_view_mode",
        "view_mode",
        "view_modes",
        "periodicity",
        "periodicities",
    ],
}

ID_ALIASES: dict[str, str] = {
    "worker": "employee",
    "staff": "employee",
    "machinery": "equipment",
    "work_station": "workplace",
    "completed": "done",
    "settled": "paid",
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
}

SYNONYMS: dict[str, set[str]] = {
    # resource_type
    "employee": {"співробітник", "працівник", "робітник", "виконавець"},
    "equipment": {"обладнання", "устаткування", "техніка", "машина"},
    "workplace": {"робоче місце", "робоче місто", "пост", "бокс", "стаціонарний пост"},
    "room": {"приміщення", "кімната", "кабінет", "зал", "склад послуг"},
    "team": {"бригада", "команда", "група"},
    # worked_time_kind
    "hourly": {"погодинний", "погодинна", "погодинне", "погодинно", "по годинах"},
    "piecework": {"відрядний", "відрядна", "відрядне", "відрядно"},
    # piecework_state
    "done": {"виконано", "виконаний", "виконана", "проведено"},
    "paid": {"оплачено", "оплачений", "оплачена", "включено в нарахування"},
    # load_kind
    "work_order": {"замовлення-наряд", "замовлення наряд", "наряд", "плановий"},
    "unavailable": {"недоступність", "недоступний", "недоступно", "ручне блокування", "блокування"},
    # planning_periodicity / view_mode
    "day": {"день", "денний", "доба", "день/зміна"},
    "week": {"тиждень", "тижневий"},
    "month": {"місяць", "місячний"},
    "quarter": {"квартал", "квартальний"},
    "year": {"рік", "річний"},
}


class TestRob001Enums(HiveFirmTestCase):
    """Червоні тести для ROB-001: Перерахування підсистеми робіт і послуг — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.services.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.services.enums"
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
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.services.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "services"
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

    def test_services_enums_exist(self):
        """test_services_enums_exist — Перерахування підсистеми робіт визначені."""
        self._require_enums()

        for enum_name, expected_pairs in SERVICES_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(resolved_name)
            mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

            if enum_name == "resource_type":
                # Ресурс має містити як мінімум employee та equipment (а також workplace/room або team)
                self.assertIn(
                    "employee",
                    mapped_ids,
                    f"Expected 'employee' in resource_type enums, got {actual_ids}",
                )
                self.assertIn(
                    "equipment",
                    mapped_ids,
                    f"Expected 'equipment' in resource_type enums, got {actual_ids}",
                )
                has_secondary = any(
                    x in mapped_ids for x in ["workplace", "room", "team"]
                )
                self.assertTrue(
                    has_secondary,
                    f"Enum 'resource_type' must contain workplace, room, or team, got {actual_ids}",
                )
            elif enum_name == "planning_periodicity":
                # Перевіряємо наявність періодів планування (day, week, month)
                for exp_id in ["day", "week", "month"]:
                    self.assertIn(
                        exp_id,
                        mapped_ids,
                        f"Expected planning period '{exp_id}' not found in {actual_ids}",
                    )
            else:
                for exp_id in expected_ids:
                    self.assertIn(
                        exp_id,
                        mapped_ids,
                        f"Enum '{enum_name}' missing expected identifier '{exp_id}': got {actual_ids}",
                    )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви перерахувань присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file hivefirm/services/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in SERVICES_ENUMS.items():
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
                    if found_alias:
                        actual_ident = found_alias
                    else:
                        # Якщо необов'язкове додаткове поле не включено
                        if ident in {"workplace", "room", "team"}:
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
                    f"{actual_ident}:services",
                    f"{actual_ident}:{enum_name}",
                    f"{actual_ident}:services:{enum_name}",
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
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='services'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "services"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/services/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/services/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            context = row[2].strip()
            self.assertTrue(
                context == "services" or context.startswith("services:"),
                f"Context for row {row} must be or start with 'services', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name in SERVICES_ENUMS.keys():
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
            options_fn("unknown_services_enum")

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
                    or (enum_name == "resource_type" and actual_default in {"employee", "equipment"})
                    or (enum_name == "planning_periodicity" and actual_default in {"week", "day"})
                )
                self.assertTrue(
                    is_match,
                    f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
                )

        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_services_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        resolved_resource = self._resolve_enum_name("resource_type")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_resource, "employee"), "Співробітник", "employee"
            )
        )

        resolved_time = self._resolve_enum_name("worked_time_kind")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_time, "hourly"), "Погодинний", "hourly"
            )
        )

        resolved_state = self._resolve_enum_name("piecework_state")
        self.assertTrue(
            self._label_matches(
                label_fn(resolved_state, "done"), "Виконано", "done"
            )
        )

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn(resolved_resource, "nonexistent_value_xyz")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_services_enum", "employee")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in SERVICES_ENUMS.keys():
            resolved_name = self._resolve_enum_name(enum_name)
            ids = self._get_enum_ids(resolved_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{resolved_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування робіт і послуг
    # -------------------------------------------------------------------------

    def test_resource_type_enum(self):
        """test_resource_type_enum — типи ресурсів: employee, equipment (workplace, room / team)."""
        self._require_enums()
        resolved = self._resolve_enum_name("resource_type")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")

        self.assertIn("employee", actual_ids)
        self.assertIn("equipment", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "employee"), "Співробітник", "employee")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "equipment"), "Обладнання", "equipment")
        )

    def test_worked_time_kind_enum(self):
        """test_worked_time_kind_enum — види запису відпрацьованого часу: hourly, piecework."""
        self._require_enums()
        resolved = self._resolve_enum_name("worked_time_kind")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")

        self.assertIn("hourly", actual_ids)
        self.assertIn("piecework", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "hourly"), "Погодинний", "hourly")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "piecework"), "Відрядний", "piecework")
        )

    def test_piecework_state_enum(self):
        """test_piecework_state_enum — стани відрядного наряду: done, paid; default = done."""
        self._require_enums()
        resolved = self._resolve_enum_name("piecework_state")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("done", actual_ids)
        self.assertIn("paid", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "done"), "Виконано", "done")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "paid"), "Оплачено", "paid")
        )

        self.assertEqual(default_fn(resolved), "done")

    def test_load_kind_enum(self):
        """test_load_kind_enum — види завантаження ресурсу: work_order, unavailable; default = work_order."""
        self._require_enums()
        resolved = self._resolve_enum_name("load_kind")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")

        self.assertIn("work_order", actual_ids)
        self.assertIn("unavailable", actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "work_order"), "Замовлення-наряд", "work_order")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "unavailable"), "Недоступність", "unavailable")
        )

        self.assertEqual(default_fn(resolved), "work_order")

    def test_planning_periodicity_enum(self):
        """test_planning_periodicity_enum — періодичність планування: day, week, month."""
        self._require_enums()
        resolved = self._resolve_enum_name("planning_periodicity")
        actual_ids = self._get_enum_ids(resolved)
        label_fn = self._get_func("label")

        for period in ["day", "week", "month"]:
            self.assertIn(period, actual_ids)

        self.assertTrue(
            self._label_matches(label_fn(resolved, "day"), "День", "day")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "week"), "Тиждень", "week")
        )
        self.assertTrue(
            self._label_matches(label_fn(resolved, "month"), "Місяць", "month")
        )


if __name__ == "__main__":
    unittest.main()
