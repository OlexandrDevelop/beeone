"""Individual catalog: РНОКПП, refusal, ПСП, counterparty, deletion mark, code (ZAR-004).

Source of truth: docs/зарплата/фізичні-особи.md, sections «Поведінка полів › Шапка»
(Код; РНОКПП; Відмова від РНОКПП; Податкова соціальна пільга; Пенсіонер / особа з
інвалідністю; Контрагент; Коментар, Позначка на видалення) and «Перевірки при записі».
"""

import random

import frappe

from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.payroll import make_employee, make_tax_id

CYRILLIC = "абвгдежзклмнопрстуфхцчшщ"

NOT_10_DIGITS = "РНОКПП має містити 10 цифр"
BAD_CHECKSUM = "Невірна контрольна цифра РНОКПП"
NEED_PASSPORT = "Для відмови від РНОКПП вкажіть паспорт"
HAS_EMPLOYEES = "Фізична особа має діючих співробітників"


def _surname():
    return "Т" + "".join(random.choice(CYRILLIC) for _ in range(8))


def _bad_checksum(code):
    return code[:9] + str((int(code[9]) + 1) % 10)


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


def _passport(**values):
    row = {"kind": "passport_book", "series": "КА", "number": str(random.randint(100000, 999999))}
    row.update(values)
    return row


class TestIndividualTaxId(HiveFirmTestCase):
    # --- РНОКПП: format, checksum, uniqueness ---

    def test_tax_id_valid_saved(self):
        code = make_tax_id()
        doc = _insert(tax_id=code)
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "tax_id"), code)

    def test_tax_id_not_10_digits(self):
        code = make_tax_id()
        for bad in (code[:8], code[:8].replace(code[0], "A", 1) + "B", code[:8] + "AB", code + "1"):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(tax_id=bad)
            self.assertIn(NOT_10_DIGITS, str(ctx.exception), bad)

    def test_tax_id_bad_checksum(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(tax_id=_bad_checksum(make_tax_id()))
        self.assertIn(BAD_CHECKSUM, str(ctx.exception))

    def test_tax_id_unique(self):
        code = make_tax_id()
        first = _insert(tax_id=code)
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(tax_id=code)
        self.assertIn(f"РНОКПП {code} належить фізичній особі „{first.full_name}“", str(ctx.exception))

    def test_tax_id_unique_on_update(self):
        code = make_tax_id()
        first = _insert(tax_id=code)
        other = _insert()
        other.tax_id = code
        with self.assertRaises(frappe.ValidationError) as ctx:
            other.save(ignore_permissions=True)
        self.assertIn(f"РНОКПП {code} належить фізичній особі „{first.full_name}“", str(ctx.exception))
        first.comment = "resave keeps own code"
        first.save(ignore_permissions=True)

    def test_tax_id_unique_ignores_marked(self):
        code = make_tax_id()
        first = _insert(tax_id=code)
        frappe.db.set_value("Individual", first.name, "deletion_mark", 1)
        second = _insert(tax_id=code)
        self.assertEqual(frappe.db.get_value("Individual", second.name, "tax_id"), code)

    # --- РНОКПП: birth date and gender from the code ---

    def test_tax_id_fills_birth_date_and_gender(self):
        # 31125 days after 1899-12-31 is 1985-03-20; 9th digit even — female
        code = make_tax_id("1985-03-20", "female")
        self.assertTrue(code.startswith("31125"))
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Ірина")
        form_helpers.change(doc, "tax_id", code)
        self.assertEqual(str(doc.birth_date), "1985-03-20")
        self.assertEqual(doc.gender, "female")

    def test_tax_id_fills_male_for_odd_digit(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Петро")
        form_helpers.change(doc, "tax_id", make_tax_id("1975-11-02", "male"))
        self.assertEqual(str(doc.birth_date), "1975-11-02")
        self.assertEqual(doc.gender, "male")

    def test_tax_id_does_not_overwrite(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Ірина",
                               birth_date="1991-01-01", gender="male")
        form_helpers.change(doc, "tax_id", make_tax_id("1985-03-20", "female"))
        self.assertEqual(str(doc.birth_date), "1991-01-01")
        self.assertEqual(doc.gender, "male")

    def test_tax_id_fills_only_empty_field(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Ірина",
                               birth_date="1991-01-01")
        form_helpers.change(doc, "tax_id", make_tax_id("1985-03-20", "female"))
        self.assertEqual(str(doc.birth_date), "1991-01-01")
        self.assertEqual(doc.gender, "female")

    def test_invalid_tax_id_fills_nothing(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Ірина")
        form_helpers.change(doc, "tax_id", _bad_checksum(make_tax_id("1985-03-20", "female")))
        self.assertFalse(doc.birth_date)
        self.assertFalse(doc.gender)

    # --- РНОКПП and refusal ---

    def test_tax_id_required_without_refusal(self):
        for empty in ("", None):
            with self.assertRaises(frappe.ValidationError):
                _insert(tax_id=empty)

    def test_refusal_clears_tax_id(self):
        doc = form_helpers.new("Individual", last_name=_surname(), first_name="Петро",
                               tax_id=make_tax_id())
        form_helpers.change(doc, "tax_id_refusal", 1)
        self.assertFalse(doc.tax_id)

    def test_refusal_clears_tax_id_on_save(self):
        doc = _insert(tax_id=make_tax_id(), tax_id_refusal=1, documents=[_passport()])
        self.assertFalse(frappe.db.get_value("Individual", doc.name, "tax_id"))

    def test_refusal_requires_passport(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(tax_id=None, tax_id_refusal=1)
        self.assertIn(NEED_PASSPORT, str(ctx.exception))
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(tax_id=None, tax_id_refusal=1,
                    documents=[_passport(series="")])
        self.assertIn(NEED_PASSPORT, str(ctx.exception))
        doc = _insert(tax_id=None, tax_id_refusal=1, documents=[_passport()])
        self.assertTrue(frappe.db.exists("Individual", doc.name))
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "tax_id_refusal"), 1)

    # --- ПСП and benefit category ---

    def test_social_benefit_saved_without_checks(self):
        doc = _insert(social_benefit=1)
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "social_benefit"), 1)

    def test_social_benefit_requires_right(self):
        doc = _insert()
        with self.as_user(["Кадровик"]):
            person = frappe.get_doc("Individual", doc.name)
            person.social_benefit = 1
            try:
                person.save()
            except frappe.PermissionError:
                pass
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "social_benefit"), 0)
        with self.as_user(["Кадровик", "Керування кадровими даними"]):
            person = frappe.get_doc("Individual", doc.name)
            person.social_benefit = 1
            person.save()
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "social_benefit"), 1)

    def test_benefit_category_free_text(self):
        doc = _insert()
        before = frappe.db.get_value("Individual", doc.name, ["tax_id", "social_benefit", "gender"], as_dict=True)
        doc.benefit_category = "Пенсіонер за віком, інвалід III групи; 100% — довільний текст"
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual(doc.benefit_category, "Пенсіонер за віком, інвалід III групи; 100% — довільний текст")
        after = frappe.db.get_value("Individual", doc.name, ["tax_id", "social_benefit", "gender"], as_dict=True)
        self.assertEqual(before, after)

    # --- Counterparty ---

    def test_counterparty_must_be_individual(self):
        legal = make_counterparty(counterparty_kind="legal_entity")
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(counterparty=legal.name)
        self.assertIn(f"Контрагент „{legal.name}“ не є фізичною особою", str(ctx.exception))

    def test_counterparty_individual_accepted(self):
        cp = make_counterparty(counterparty_kind="individual")
        doc = _insert(counterparty=cp.name)
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "counterparty"), cp.name)

    def test_counterparty_linked_to_other_person_rejected(self):
        cp = make_counterparty(counterparty_kind="individual")
        _insert(counterparty=cp.name)
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert(counterparty=cp.name)
        self.assertIn(f"Контрагент „{cp.name}“ не є фізичною особою", str(ctx.exception))

    def test_counterparty_choice_filter(self):
        from beeone_app.core.choice import choice_filters

        free = make_counterparty(counterparty_kind="individual")
        legal = make_counterparty(counterparty_kind="legal_entity")
        sole = make_counterparty(counterparty_kind="sole_proprietor")
        marked = make_counterparty(counterparty_kind="individual")
        frappe.db.set_value("Counterparty", marked.name, "deletion_mark", 1)
        taken = make_counterparty(counterparty_kind="individual")
        _insert(counterparty=taken.name)
        own = make_counterparty(counterparty_kind="individual")
        person = _insert(counterparty=own.name)

        def offered(doc):
            return set(frappe.get_all("Counterparty", filters=choice_filters(doc, "counterparty"), pluck="name"))

        for doc in (frappe.new_doc("Individual"), person):
            names = offered(doc)
            self.assertIn(free.name, names)
            for excluded in (legal, sole, marked, taken):
                self.assertNotIn(excluded.name, names)
        self.assertIn(own.name, offered(person), "the person's own counterparty stays selectable")
        self.assertNotIn(own.name, offered(frappe.new_doc("Individual")))

    def test_create_counterparty(self):
        code = make_tax_id()
        person = _insert(tax_id=code)
        person.create_counterparty()
        self.assertTrue(person.counterparty)
        cp = frappe.get_doc("Counterparty", person.counterparty)
        self.assertEqual(cp.counterparty_kind, "individual")
        self.assertEqual((cp.is_customer, cp.is_supplier, cp.is_other_party), (1, 0, 0))
        self.assertEqual(cp.edrpou, code)
        self.assertIn(person.full_name, (cp.counterparty_name, cp.full_name))
        self.assertEqual(frappe.db.get_value("Individual", person.name, "counterparty"), cp.name)

    # --- Deletion mark ---

    def test_deletion_mark_blocked_with_working_employee(self):
        person = _insert()
        make_employee(individual=person.name)
        frappe.db.set_value("Employee", {"individual": person.name}, "state", "working")
        person.reload()
        person.deletion_mark = 1
        with self.assertRaises(frappe.ValidationError) as ctx:
            person.save(ignore_permissions=True)
        self.assertIn(HAS_EMPLOYEES, str(ctx.exception))
        self.assertEqual(frappe.db.get_value("Individual", person.name, "deletion_mark"), 0)

    def test_deletion_mark_allowed_without_working_employee(self):
        free = _insert()
        free.deletion_mark = 1
        free.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Individual", free.name, "deletion_mark"), 1)
        dismissed = _insert()
        make_employee(individual=dismissed.name)
        frappe.db.set_value("Employee", {"individual": dismissed.name}, "state", "dismissed")
        dismissed.reload()
        dismissed.deletion_mark = 1
        dismissed.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Individual", dismissed.name, "deletion_mark"), 1)

    def test_deletion_mark_requires_right(self):
        doc = _insert()
        with self.as_user(["Кадровик"]):
            person = frappe.get_doc("Individual", doc.name)
            person.deletion_mark = 1
            try:
                person.save()
            except frappe.PermissionError:
                pass
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "deletion_mark"), 0)
        with self.as_user(["Кадровик", "Позначення на видалення"]):
            person = frappe.get_doc("Individual", doc.name)
            person.deletion_mark = 1
            person.save()
        self.assertEqual(frappe.db.get_value("Individual", doc.name, "deletion_mark"), 1)

    # --- Code ---

    def test_code_unique_readonly(self):
        self.assertEqual(frappe.get_meta("Individual").get_field("code").read_only, 1)
        draft = form_helpers.new("Individual", last_name=_surname(), first_name="Петро")
        self.assertFalse(draft.get("code"))
        first = _insert()
        self.assertEqual(len(first.code), 9)
        code = first.code
        first.comment = "again"
        first.save(ignore_permissions=True)
        self.assertEqual(first.code, code)
        self.assertEqual(frappe.db.get_value("Individual", first.name, "code"), code)
        copied = form_helpers.copy(first)
        self.assertFalse(copied.get("code"))
        copied.update({"last_name": _surname(), "first_name": "Іван", "birth_date": "1990-05-15",
                      "gender": "male", "tax_id": make_tax_id()})
        copied.insert(ignore_permissions=True)
        self.assertEqual(len(copied.code), 9)
        self.assertNotEqual(copied.code, code)
