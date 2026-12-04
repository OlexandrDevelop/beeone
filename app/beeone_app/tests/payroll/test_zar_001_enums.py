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
    from beeone_app.payroll import enums
except (ImportError, ModuleNotFoundError):
    enums = None


EXPECTED_ENUM_COUNTS = {
    "hr_operation_kind": 3,
    "employment_type": 3,
    "employee_state": 3,
    "schedule_type": 4,
    "timesheet_mark": 7,
    "earning_class": 3,
    "calc_method": 11,  # + indexation (docs/зарплата/індексація.md)
    "payroll_record_kind": 3,
    "payout_method": 2,
    "payroll_statement_state": 4,
    "gender": 2,
    "id_document_kind": 4,
}


class TestZar001Enums(HiveFirmTestCase):
    """Червоні тести для ZAR-001: Перерахування зарплати — 11 переліків Select з перекладом."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.payroll.enums is not implemented yet")
        return enums

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("\u00a0", " ")
            .strip()
        )

    def _normalize_pairs(self, val) -> list[tuple[str, str]]:
        if isinstance(val, (list, tuple)):
            pairs = []
            for item in val:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                elif isinstance(item, str):
                    pairs.append((item, item))
                else:
                    raise TypeError(f"Unexpected enum item: {item!r}")
            return pairs
        if isinstance(val, dict):
            return [(str(k), str(v)) for k, v in val.items()]
        raise TypeError(f"Unsupported enum structure type: {type(val)}")

    def _get_enum_pairs(self, name: str) -> list[tuple[str, str]]:
        mod = self._require_enums()

        # 1. Look in ENUMS dictionary
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return self._normalize_pairs(mod.ENUMS[name])
            if name.lower() in mod.ENUMS:
                return self._normalize_pairs(mod.ENUMS[name.lower()])
            if name.upper() in mod.ENUMS:
                return self._normalize_pairs(mod.ENUMS[name.upper()])

        # 2. Look in module attributes
        for attr in [name, name.upper(), name.lower()]:
            if hasattr(mod, attr):
                val = getattr(mod, attr)
                if isinstance(val, (list, tuple, dict)):
                    return self._normalize_pairs(val)

        # 3. Look in accessor functions
        for fn_name in ["get_enum", "get_enum_pairs", "get_options_pairs"]:
            if hasattr(mod, fn_name) and callable(getattr(mod, fn_name)):
                try:
                    val = getattr(mod, fn_name)(name)
                    if val:
                        return self._normalize_pairs(val)
                except Exception:
                    pass

        raise NotImplementedError(
            f"Enum '{name}' is not defined in beeone_app.payroll.enums"
        )

    def _get_options_func(self):
        mod = self._require_enums()
        if not hasattr(mod, "options") or not callable(getattr(mod, "options")):
            raise NotImplementedError(
                "Function 'options' is not defined in beeone_app.payroll.enums"
            )
        return getattr(mod, "options")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "payroll"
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
                    # the translation is the 2nd column; a 3rd one is a DocType context (0ab259d4): the first row of
                    # a source wins (the plain row or the context of the enum's own DocType comes first)
                    translations.setdefault(row[0].strip(), row[1].strip())
        return translations

    def _check_translation(
        self, english_label: str, expected_uk: str, ident: str | None = None
    ):
        self._require_enums()
        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/payroll/translations/uk.csv is empty or missing"
            )

        # Check via frappe._ if available
        try:
            import frappe

            if hasattr(frappe, "_") and callable(frappe._):
                frappe_trans = frappe._(english_label, lang="uk")
                if frappe_trans and frappe_trans != english_label:
                    self.assertEqual(
                        self._normalize(frappe_trans),
                        self._normalize(expected_uk),
                        f"frappe._('{english_label}', lang='uk') returned '{frappe_trans}', expected '{expected_uk}'",
                    )
        except Exception:
            pass

        # Check via uk.csv lookup
        found_val = None
        for candidate in [english_label, ident]:
            if candidate and candidate in translations:
                found_val = translations[candidate]
                break

        if found_val is None:
            # Case-insensitive or stripped search
            for k, v in translations.items():
                if k.strip().lower() in [
                    c.strip().lower() for c in [english_label, ident] if c
                ]:
                    found_val = v
                    break

        self.assertIsNotNone(
            found_val,
            f"Translation for '{english_label}' (or ident '{ident}') not found in uk.csv",
        )
        self.assertEqual(
            self._normalize(found_val),
            self._normalize(expected_uk),
            f"Translation for '{english_label}' in uk.csv is '{found_val}', expected '{expected_uk}'",
        )

    def test_all_enums_present(self):
        """test_all_enums_present — рівно 12 переліків з переліку вище; кількість значень: 3, 3, 3, 4, 7, 3, 11, 3, 2, 4, 2, 4."""
        mod = self._require_enums()
        expected_enums = [
            ("hr_operation_kind", 3),
            ("employment_type", 3),
            ("employee_state", 3),
            ("schedule_type", 4),
            ("timesheet_mark", 7),
            ("earning_class", 3),
            ("calc_method", 11),
            ("payroll_record_kind", 3),
            ("payout_method", 2),
            ("payroll_statement_state", 4),
            ("gender", 2),
            ("id_document_kind", 4),
        ]
        self.assertEqual(len(expected_enums), 12)

        # Check total count of enums if ENUMS dict is provided
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            self.assertEqual(
                len(mod.ENUMS),
                12,
                f"ENUMS dictionary must contain exactly 12 enums, got {len(mod.ENUMS)}",
            )

        for name, count in expected_enums:
            pairs = self._get_enum_pairs(name)
            self.assertEqual(
                len(pairs),
                count,
                f"Enum '{name}' must have {count} items, got {len(pairs)}: {pairs}",
            )
            for item in pairs:
                self.assertIsInstance(
                    item,
                    (tuple, list),
                    f"Enum item in '{name}' must be a pair (id, label), got {item!r}",
                )
                self.assertEqual(
                    len(item),
                    2,
                    f"Enum item in '{name}' must have 2 elements (id, label), got {item!r}",
                )
                self.assertTrue(
                    item[0],
                    f"Identifier in enum '{name}' cannot be empty: {item!r}",
                )
                self.assertTrue(
                    item[1],
                    f"Label in enum '{name}' cannot be empty: {item!r}",
                )

    def test_values_identifiers_exact(self):
        """test_values_identifiers_exact — ідентифікатори calc_method дорівнюють fixed, salary, hourly, piecework, sales_percent, percent_of_base, manual, indexation, pit, military_levy, ssc у цьому порядку."""
        pairs = self._get_enum_pairs("calc_method")
        actual_ids = [p[0] for p in pairs]
        expected_ids = [
            "fixed",
            "salary",
            "hourly",
            "piecework",
            "sales_percent",
            "percent_of_base",
            "manual",
            "indexation",  # docs/зарплата/індексація.md
            "pit",
            "military_levy",
            "ssc",
        ]
        self.assertEqual(
            actual_ids,
            expected_ids,
            f"calc_method identifiers must exactly match {expected_ids}, got {actual_ids}",
        )

        actual_labels = [p[1] for p in pairs]
        expected_labels = [
            "Fixed amount",
            "Salary by worked time",
            "Hourly",
            "Piecework",
            "Sales percent",
            "Percent of base",
            "Manual",
            "Indexation",
            "Personal income tax",
            "Military levy",
            "Unified social contribution",
        ]
        self.assertEqual(
            actual_labels,
            expected_labels,
            f"calc_method labels must match {expected_labels}, got {actual_labels}",
        )

    def test_options_string(self):
        """test_options_string — options("payout_method") == "cash\\ncard"."""
        options_fn = self._get_options_func()
        self.assertEqual(
            options_fn("payout_method"),
            "cash\ncard",
            "options('payout_method') must return 'cash\\ncard'",
        )
        self.assertEqual(
            options_fn("gender"),
            "male\nfemale",
            "options('gender') must return 'male\\nfemale'",
        )
        self.assertEqual(
            options_fn("payroll_statement_state"),
            "draft\napproved\npartially_paid\npaid",
            "options('payroll_statement_state') must return 'draft\\napproved\\npartially_paid\\npaid'",
        )

        with self.assertRaises((KeyError, ValueError)):
            options_fn("non_existent_enum")

    def test_timesheet_marks(self):
        """test_timesheet_marks — timesheet_mark містить worked, day_off, vacation, sick, business_trip, absent, idle."""
        pairs = self._get_enum_pairs("timesheet_mark")
        actual_ids = [p[0] for p in pairs]
        expected_ids = [
            "worked",
            "day_off",
            "vacation",
            "sick",
            "business_trip",
            "absent",
            "idle",
        ]
        self.assertEqual(
            actual_ids,
            expected_ids,
            f"timesheet_mark identifiers must exactly match {expected_ids}, got {actual_ids}",
        )

        actual_labels = [p[1] for p in pairs]
        expected_labels = [
            "Worked",
            "Day off",
            "Vacation",
            "Sick leave",
            "Business trip",
            "Absent",
            "Idle",
        ]
        self.assertEqual(
            actual_labels,
            expected_labels,
            f"timesheet_mark labels must match {expected_labels}, got {actual_labels}",
        )

    def test_uk_translation_main_place(self):
        """test_uk_translation_main_place — frappe._("Main place of work") для мови uk = «Основне місце роботи»."""
        self._require_enums()
        self._check_translation("Main place of work", "Основне місце роботи", "main")

    def test_uk_translation_tax_labels(self):
        """test_uk_translation_tax_labels — «Personal income tax» → «ПДФО», «Military levy» → «Військовий збір», «Unified social contribution» → «ЄСВ»."""
        self._require_enums()
        expected = [
            ("Personal income tax", "ПДФО", "pit"),
            ("Military levy", "Військовий збір", "military_levy"),
            ("Unified social contribution", "ЄСВ", "ssc"),
        ]
        for en, uk, ident in expected:
            self._check_translation(en, uk, ident)

    def test_uk_translation_statement_states(self):
        """test_uk_translation_statement_states — «Draft» «Approved» «Partially paid» «Paid» → «Чернетка», «Затверджена», «Виплачена частково», «Виплачена»."""
        self._require_enums()
        expected = [
            ("Draft", "Чернетка", "draft"),
            ("Approved", "Затверджена", "approved"),
            ("Partially paid", "Виплачена частково", "partially_paid"),
            ("Paid", "Виплачена", "paid"),
        ]
        for en, uk, ident in expected:
            self._check_translation(en, uk, ident)

    def test_uk_translation_id_documents(self):
        """test_uk_translation_id_documents — «ID card» → «ID-картка», «Foreign passport» → «Закордонний паспорт»."""
        self._require_enums()
        expected = [
            ("Passport (book)", "Паспорт (книжка)", "passport_book"),
            ("ID card", "ID-картка", "id_card"),
            ("Foreign passport", "Закордонний паспорт", "foreign_passport"),
            ("Other", "Інший", "other"),
        ]
        for en, uk, ident in expected:
            self._check_translation(en, uk, ident)

    def test_no_duplicate_identifiers_within_enum(self):
        """test_no_duplicate_identifiers_within_enum — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        enum_names = [
            "hr_operation_kind",
            "employment_type",
            "employee_state",
            "schedule_type",
            "timesheet_mark",
            "earning_class",
            "calc_method",
            "payroll_record_kind",
            "payout_method",
            "payroll_statement_state",
            "gender",
            "id_document_kind",
        ]
        for name in enum_names:
            pairs = self._get_enum_pairs(name)
            ids = [p[0] for p in pairs]
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{name}' contains duplicate identifiers: {ids}",
            )

    def test_employer_contribution_in_two_enums(self):
        """test_employer_contribution_in_two_enums — ідентифікатор employer_contribution є і в earning_class, і в payroll_record_kind."""
        earning_class_pairs = self._get_enum_pairs("earning_class")
        earning_ids = [p[0] for p in earning_class_pairs]
        self.assertIn(
            "employer_contribution",
            earning_ids,
            "employer_contribution must be present in earning_class",
        )

        payroll_record_pairs = self._get_enum_pairs("payroll_record_kind")
        record_ids = [p[0] for p in payroll_record_pairs]
        self.assertIn(
            "employer_contribution",
            record_ids,
            "employer_contribution must be present in payroll_record_kind",
        )

        ec_map = dict(earning_class_pairs)
        pr_map = dict(payroll_record_pairs)
        self.assertEqual(ec_map["employer_contribution"], "Employer contribution")
        self.assertEqual(pr_map["employer_contribution"], "Employer contribution")

        self._check_translation(
            "Employer contribution", "Внесок роботодавця", "employer_contribution"
        )


if __name__ == "__main__":
    unittest.main()
