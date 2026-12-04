"""Behavior of the Individual catalog: ПІБ, birth date, gender (ZAR-003).

Source of truth: docs/зарплата/фізичні-особи.md, section «Поведінка полів › Шапка»
(Прізвище, Ім'я, По батькові; ПІБ; Дата народження; Стать).
"""

import random

import frappe

from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.payroll import make_tax_id

CYRILLIC = "абвгдежзклмнопрстуфхцчшщ"
TODAY = "2026-03-15"

INVALID_SYMBOLS = "ПІБ містить недопустимі символи"
NO_LAST_NAME = "Не заповнено прізвище"
NO_FIRST_NAME = "Не заповнено ім'я"
NO_GENDER = "Не заповнено стать"
FUTURE_BIRTH = "Дата народження пізніше за поточну"
UNDER_14 = "Вік особи менший за 14 років"
UNDER_16 = "Особі менше 16 років"


def _letters(n=6):
    return "".join(random.choice(CYRILLIC) for _ in range(n))


def _surname():
    """A unique surname made only of letters (the ПІБ check forbids digits)."""
    return "Т" + _letters(8)


def _values(**values):
    data = {
        "doctype": "Individual",
        "last_name": _surname(),
        "first_name": "Петро",
        "middle_name": "Олексійович",
        "birth_date": "1990-05-15",
        "gender": "male",
        "tax_id": make_tax_id("1990-05-15", "male"),
    }
    data.update(values)
    return data


def _insert(**values):
    return frappe.get_doc(_values(**values)).insert(ignore_permissions=True)


def _insert_logged(**values):
    """Insert and return (doc, messages shown to the user by this save)."""
    frappe.local.message_log = []
    doc = _insert(**values)
    return doc, " | ".join(str(m) for m in frappe.local.message_log)


class TestIndividualNameAge(HiveFirmTestCase):
    # --- ПІБ ---

    def test_full_name_composed(self):
        last = _surname()
        doc = _insert(last_name=last)
        self.assertEqual(doc.full_name, f"{last} Петро Олексійович")

    def test_full_name_without_middle_name(self):
        last = _surname()
        doc = _insert(last_name=last, middle_name="", gender="male")
        self.assertEqual(doc.full_name, f"{last} Петро")

    def test_full_name_recomposed_on_change(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Петро",
                               middle_name="Олексійович")
        form_helpers.change(doc, "last_name", "Петренко")
        self.assertEqual(doc.full_name, "Петренко Петро Олексійович")
        form_helpers.change(doc, "first_name", "Іван")
        self.assertEqual(doc.full_name, "Петренко Іван Олексійович")
        form_helpers.change(doc, "middle_name", "")
        self.assertEqual(doc.full_name, "Петренко Іван")

    def test_full_name_recomposed_on_server_insert(self):
        last = _surname()
        doc = _insert(last_name=last, full_name="Неправильне Ім'я")
        self.assertEqual(doc.full_name, f"{last} Петро Олексійович")
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "full_name"), doc.full_name)

    def test_invalid_symbols_rejected(self):
        for bad in (_surname() + "1", "Пе#тренко" + _letters(3)):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(last_name=bad)
            self.assertIn(INVALID_SYMBOLS, str(ctx.exception))

    def test_invalid_symbols_in_first_and_middle_name(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(first_name="Пет4ро")
        self.assertIn(INVALID_SYMBOLS, str(ctx.exception))
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(middle_name="Олексійович_")
        self.assertIn(INVALID_SYMBOLS, str(ctx.exception))

    def test_apostrophe_hyphen_allowed(self):
        last = "Мар'яненко-Ковальчук" + _letters(4)
        doc = _insert(last_name=last, first_name="Анна-Марія")
        self.assertTrue(frappe.db.exists("Individual", doc.name))
        self.assertEqual(doc.full_name, f"{last} Анна-Марія Олексійович")

    def test_last_name_required(self):
        for empty in ("", None, "   "):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(last_name=empty)
            self.assertIn(NO_LAST_NAME, str(ctx.exception))

    def test_first_name_required(self):
        for empty in ("", None):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(first_name=empty)
            self.assertIn(NO_FIRST_NAME, str(ctx.exception))

    def test_duplicate_warning(self):
        last = _surname()
        first = _insert(last_name=last, birth_date="1990-05-15")
        second, shown = _insert_logged(last_name=last, birth_date="1990-05-15")
        self.assertTrue(frappe.db.exists("Individual", second.name))
        self.assertNotEqual(first.name, second.name)
        self.assertIn(f"Фізична особа „{last} Петро Олексійович“ з такою датою народження вже існує", shown)

    def test_no_duplicate_warning_for_other_birth_date(self):
        last = _surname()
        _insert(last_name=last, birth_date="1990-05-15")
        _, shown = _insert_logged(last_name=last, birth_date="1991-05-15")
        self.assertNotIn("з такою датою народження вже існує", shown)

    # --- Дата народження ---

    def test_birth_date_future_rejected(self):
        with self.on_date(TODAY):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(birth_date="2026-03-16")
        self.assertIn(FUTURE_BIRTH, str(ctx.exception))

    def test_birth_date_today_not_future(self):
        with self.on_date(TODAY):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(birth_date=TODAY)
        self.assertNotIn(FUTURE_BIRTH, str(ctx.exception))
        self.assertIn(UNDER_14, str(ctx.exception))

    def test_age_under_14_rejected(self):
        with self.on_date(TODAY):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(birth_date="2012-03-16")
        self.assertIn(UNDER_14, str(ctx.exception))

    def test_age_14_exactly_ok(self):
        with self.on_date(TODAY):
            doc, shown = _insert_logged(birth_date="2012-03-15")
        self.assertTrue(frappe.db.exists("Individual", doc.name))
        self.assertIn(UNDER_16, shown)

    def test_age_15_warning_only(self):
        with self.on_date(TODAY):
            doc, shown = _insert_logged(birth_date="2010-03-16")
        self.assertTrue(frappe.db.exists("Individual", doc.name))
        self.assertIn(UNDER_16, shown)

    def test_age_16_no_warning(self):
        with self.on_date(TODAY):
            doc, shown = _insert_logged(birth_date="2010-03-15")
        self.assertTrue(frappe.db.exists("Individual", doc.name))
        self.assertNotIn(UNDER_16, shown)

    # --- Стать ---

    def _suggested(self, middle_name, **values):
        doc = form_helpers.new("Individual", **values)
        form_helpers.change(doc, "middle_name", middle_name)
        return doc.gender

    def test_gender_suggested_male(self):
        for middle in ("Олексійович", "Сергійович", "Ігорьович", "Андрійович", "Корнелевич"):
            self.assertEqual(self._suggested(middle), "male", middle)

    def test_gender_suggested_female(self):
        for middle in ("Олександрівна", "Іллівна", "Юріївна"):
            self.assertEqual(self._suggested(middle), "female", middle)

    def test_gender_not_suggested_for_other_endings(self):
        self.assertFalse(self._suggested("Огли"))

    def test_gender_not_overwritten(self):
        self.assertEqual(self._suggested("Олексійович", gender="female"), "female")

    def test_gender_required(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(gender="")
        self.assertIn(NO_GENDER, str(ctx.exception))

    # --- Копіювання ---

    def test_copy_clears_name_and_birth(self):
        original = _insert()
        duplicate = form_helpers.copy(original)
        for field in ("last_name", "first_name", "middle_name", "full_name", "birth_date"):
            self.assertFalse(duplicate.get(field), field)
