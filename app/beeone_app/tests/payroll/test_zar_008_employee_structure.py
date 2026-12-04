# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Structural and contract tests for the Employee catalog (ZAR-008).

Source of truth: docs/зарплата/співробітники.md (sections: Структура, Поля,
Табличні частини, Форми, Права). Where the task text differs from the docs, the
docs win: the department link targets the DocType ``Business Unit`` (the docs
identifier of "Структурні одиниці"), not "Structural Unit".

Out of scope here (ZAR-009..ZAR-012): numbering sequence and uniqueness checks,
payout method / IBAN validation, current fields from personnel history, list
and choice forms, hire / transfer / dismiss actions.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import re
from contextlib import contextmanager
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Employee"

READONLY_CURRENT = ("department", "position", "hire_date", "dismissal_date", "state")


def _meta():
    return frappe.get_meta(DOCTYPE)


def _fields() -> dict:
    return {f.fieldname: f for f in _meta().fields}


def _options(fieldname: str) -> list[str]:
    return [o.strip() for o in (_fields()[fieldname].options or "").splitlines() if o.strip()]


def _unique_number() -> str:
    return "9" + "".join(str(ord(c) % 10) for c in make_tag(8))


def _new_employee_values(**values):
    """Plain values of a valid Employee in its own organization (no factory involved)."""
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.payroll import make_individual

    data = {
        "doctype": DOCTYPE,
        "employee_number": _unique_number(),
        "individual": make_individual().name,
        "organization": make_organization().name,
        "employment_type": "main",
        "payout_method": "cash",
    }
    data.update(values)
    return data


@contextmanager
def _session_user(roles, user_permissions=()):
    """Switch the session to a fresh user with the roles and User Permissions given."""
    from beeone_app.tests.factories.company import make_user

    user = make_user(roles=list(roles))
    for allow, value in user_permissions:
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": allow, "for_value": value}
        ).insert(ignore_permissions=True)
    previous = frappe.session.user
    frappe.set_user(user.name)
    try:
        yield user.name
    finally:
        frappe.set_user(previous)


class TestZar008EmployeeStructure(HiveFirmTestCase):
    """Contract tests for DocType Employee structure (ZAR-008)."""

    def _assert_exists(self):
        self.assertTrue(
            frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} must exist"
        )

    # ---- schema -------------------------------------------------------------

    def test_doctype_fields_and_types(self):
        """All fields exist with the types, lengths and link targets from the docs."""
        self._assert_exists()
        fields = _fields()
        expected = {
            "employee_number": ("Data", 9, None),
            "individual": ("Link", None, "Individual"),
            "organization": ("Link", None, "Organization"),
            "employment_type": ("Select", None, None),
            "department": ("Link", None, "Business Unit"),
            "position": ("Link", None, "Position"),
            "hire_date": ("Date", None, None),
            "dismissal_date": ("Date", None, None),
            "state": ("Select", None, None),
            "payout_method": ("Select", None, None),
            "iban": ("Data", 29, None),
            "user": ("Link", None, "User"),
            "comment": ("Text", None, None),
            "deletion_mark": ("Check", None, None),
            "title": ("Data", None, None),
        }
        for name, (ftype, length, target) in expected.items():
            self.assertIn(name, fields, f"Field '{name}' missing in {DOCTYPE}")
            self.assertEqual(fields[name].fieldtype, ftype, f"'{name}' type")
            if length is not None:
                self.assertEqual(int(fields[name].length), length, f"'{name}' length")
            if target is not None:
                self.assertEqual(fields[name].options, target, f"'{name}' link target")
        self.assertTrue(fields["title"].read_only, "title is computed, so read-only")

    def test_required_flags(self):
        """Only the five fields of the docs are mandatory; a record lacking one is rejected."""
        self._assert_exists()
        fields = _fields()
        required = ("employee_number", "individual", "organization", "employment_type", "payout_method")
        for name in required:
            self.assertTrue(fields[name].reqd, f"{name} must be required")
        for name in (
            "department", "position", "hire_date", "dismissal_date", "state",
            "iban", "user", "comment", "deletion_mark", "title",
        ):
            self.assertFalse(fields[name].reqd, f"{name} must not be required")

        # Positive control: the base values are valid, so the negatives below fail for the right reason.
        frappe.get_doc(_new_employee_values()).insert(ignore_permissions=True)
        for missing in ("individual", "organization", "employment_type", "payout_method"):
            with self.subTest(missing=missing):
                data = _new_employee_values()
                data[missing] = None
                with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
                    frappe.get_doc(data).insert(ignore_permissions=True)

    def test_readonly_current_fields(self):
        """Fields maintained from personnel data are read-only; state defaults to not_hired."""
        self._assert_exists()
        fields = _fields()
        for name in READONLY_CURRENT:
            self.assertTrue(fields[name].read_only, f"{name} must be read-only")
        self.assertEqual(fields["state"].default, "not_hired")
        self.assertEqual(frappe.new_doc(DOCTYPE).state, "not_hired")

        doc = frappe.get_doc(_new_employee_values())
        doc.insert(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "state"), "not_hired")

    def test_field_defaults_from_docs(self):
        """employment_type is filled with 'main', payout_method with 'cash' by default."""
        self._assert_exists()
        fields = _fields()
        self.assertEqual(fields["employment_type"].default, "main")
        self.assertEqual(fields["payout_method"].default, "cash")

    def test_select_options(self):
        """Select values follow the enumerations."""
        self._assert_exists()
        self.assertEqual(_options("employment_type"), ["main", "part_time", "civil_contract"])
        self.assertEqual(_options("payout_method"), ["cash", "card"])
        self.assertEqual(_options("state"), ["working", "dismissed", "not_hired"])

        # Negative: a value outside the list is rejected.
        data = _new_employee_values(employment_type="seasonal")
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(data).insert(ignore_permissions=True)

    def test_links(self):
        """Link fields point to the documented catalogs and validate their targets."""
        self._assert_exists()
        fields = _fields()
        self.assertEqual(fields["individual"].options, "Individual")
        self.assertEqual(fields["organization"].options, "Organization")
        self.assertEqual(fields["department"].options, "Business Unit")
        self.assertEqual(fields["position"].options, "Position")
        self.assertEqual(fields["user"].options, "User")

        # Positive: an existing user can be linked.
        from beeone_app.tests.factories.company import make_user

        user = make_user()
        doc = frappe.get_doc(_new_employee_values(user=user.name))
        doc.insert(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "user"), user.name)

        # Negative: links are validated, not bypassed.
        for field, bad in (
            ("individual", "NO-SUCH-INDIVIDUAL"),
            ("organization", "NO-SUCH-ORGANIZATION"),
            ("user", "no.such.user@example.test"),
        ):
            with self.subTest(field=field):
                data = _new_employee_values(**{field: bad})
                with self.assertRaises(frappe.LinkValidationError):
                    frappe.get_doc(data).insert(ignore_permissions=True)

    def test_catalog_properties(self):
        """HiveFirmCatalog, module Payroll, no hierarchy, the only table part «Спеціальний стаж», deletion_mark present."""
        self._assert_exists()
        meta = _meta()
        self.assertEqual(meta.module, "Payroll")
        self.assertFalse(meta.is_tree)
        self.assertFalse(meta.istable)
        self.assertFalse(meta.is_submittable)
        # ТЧ «Спеціальний стаж» — джерело Д6 (docs/звітність/звіт-пдфо-вз-есв.md, T-2585)
        self.assertEqual(
            [(f.fieldname, f.options) for f in meta.fields if f.fieldtype in ("Table", "Table MultiSelect")],
            [("special_service", "Employee Special Service")],
            "Employee has the only table part «Спеціальний стаж»",
        )
        self.assertIn("deletion_mark", _fields())
        module = importlib.import_module("beeone_app.payroll.doctype.employee.employee")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.Employee, HiveFirmCatalog))

    def test_form_tabs(self):
        """The form has the four tabs of the docs (labels translated to Ukrainian)."""
        self._assert_exists()
        tabs = [f for f in _meta().fields if f.fieldtype == "Tab Break"]
        translated = [frappe._(f.label, lang="uk") for f in tabs]
        for expected in ("Кадрові дані", "Планові нарахування", "Нарахування", "Контактна інформація"):
            self.assertIn(expected, translated, f"tab '{expected}' missing")

    def test_form_command_buttons(self):
        """Hire, transfer and dismiss are stub buttons on the form (actions: ZAR-020)."""
        self._assert_exists()
        js = Path(frappe.get_app_path("beeone_app", "payroll", "doctype", "employee", "employee.js"))
        self.assertTrue(js.exists(), "employee.js with the command buttons must exist")
        source = js.read_text(encoding="utf-8")
        labels = re.findall(r"""add_custom_button\(\s*__\(\s*["']([^"']+)["']""", source)
        # the HR commands go through a local helper `command(label, kind)` that calls add_custom_button(__(label))
        labels += re.findall(r"""\bcommand\(\s*["']([^"']+)["']\s*,""", source)
        translated = {frappe._(label, lang="uk") for label in labels}
        for expected in ("Прийняти на роботу", "Перевести", "Звільнити"):
            self.assertIn(expected, translated, f"button '{expected}' missing")

    # ---- title and search ---------------------------------------------------

    def test_title_format(self):
        """Title is 'Прізвище І. Б. (табельний)' built from the individual."""
        self._assert_exists()
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_individual

        meta = _meta()
        self.assertEqual(meta.title_field, "title")
        self.assertTrue(meta.show_title_field_in_link, "links must show the title")

        org = make_organization().name
        person = make_individual()  # Іваненко Петро Олексійович
        doc = frappe.get_doc(
            _new_employee_values(individual=person.name, organization=org, employee_number="000000001")
        )
        doc.insert(ignore_permissions=True)
        self.assertEqual(doc.title, "Іваненко П. О. (000000001)")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "title"), "Іваненко П. О. (000000001)")

        other = make_individual(last_name="Шевченко", first_name="Тарас", middle_name="Григорович")
        doc2 = frappe.get_doc(
            _new_employee_values(individual=other.name, organization=org, employee_number="000000002")
        )
        doc2.insert(ignore_permissions=True)
        self.assertEqual(doc2.title, "Шевченко Т. Г. (000000002)")

    def test_search_by_name_and_number(self):
        """Search fields include the employee number; link search finds by name and by number."""
        self._assert_exists()
        from beeone_app.tests.factories.payroll import make_individual
        from frappe.desk.search import search_link

        search = [s.strip() for s in (_meta().search_fields or "").split(",") if s.strip()]
        self.assertIn("employee_number", search)
        self.assertTrue({"title", "individual"} & set(search), "the name must be searchable")

        surname = "Пошуковий" + "".join("абвгдежзик"[ord(c) % 10] for c in make_tag(5))
        person = make_individual(last_name=surname)
        number = _unique_number()
        doc = frappe.get_doc(_new_employee_values(individual=person.name, employee_number=number))
        doc.insert(ignore_permissions=True)

        by_name = [r["value"] for r in search_link(DOCTYPE, surname, page_length=50)]
        self.assertIn(doc.name, by_name)
        by_number = [r["value"] for r in search_link(DOCTYPE, number, page_length=50)]
        self.assertIn(doc.name, by_number)

    def test_employee_number_autoassigned_and_not_copied(self):
        """An empty number gets a 9-digit value on first save; a copy does not keep it."""
        self._assert_exists()
        doc = frappe.get_doc(_new_employee_values(employee_number=None))
        doc.insert(ignore_permissions=True)
        self.assertEqual(len(doc.employee_number), 9)
        self.assertTrue(doc.employee_number.isdigit())

        copy = frappe.copy_doc(doc)
        self.assertFalse(copy.employee_number, "a copied record must not keep the number")
        copy.individual = _new_employee_values()["individual"]  # a different person
        copy.insert(ignore_permissions=True)
        self.assertEqual(len(copy.employee_number), 9)
        self.assertNotEqual(copy.employee_number, doc.employee_number)

    # ---- permissions --------------------------------------------------------

    def test_permissions_hr_creates(self):
        """HR creates and edits; accountant, manager and employee role only read; others nothing."""
        self._assert_exists()
        existing = frappe.get_doc(_new_employee_values())
        existing.insert(ignore_permissions=True)
        data = _new_employee_values()
        accountant_data = _new_employee_values()

        with _session_user(["Кадровик"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = frappe.get_doc(data)
            doc.insert()
            doc.comment = "змінено кадровиком"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено кадровиком")

        with _session_user(["Бухгалтер"]):
            frappe.get_doc(DOCTYPE, existing.name).check_permission("read")
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=existing))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(accountant_data).insert()
            loaded = frappe.get_doc(DOCTYPE, existing.name)
            loaded.comment = "змінено бухгалтером"
            with self.assertRaises(frappe.PermissionError):
                loaded.save()

        with _session_user(["Керівник"]):
            frappe.get_doc(DOCTYPE, existing.name).check_permission("read")
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=existing))

        with _session_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=existing))
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, existing.name).check_permission("read")

        self.assertFalse(frappe.has_permission(DOCTYPE, "read", user="Guest"))

    def test_employee_role_reads_only_own(self):
        """A user with the 'Співробітник' role sees only the card whose user is the session user."""
        self._assert_exists()
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.payroll import make_employee

        me = make_user(roles=["Співробітник"])
        own = make_employee(user=me.name)
        other = make_employee()
        other_with_user = make_employee(user=make_user().name)

        previous = frappe.session.user
        frappe.set_user(me.name)
        try:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(own.name, names)
            self.assertNotIn(other.name, names)
            self.assertNotIn(other_with_user.name, names)
            frappe.get_doc(DOCTYPE, own.name).check_permission("read")
            for foreign in (other, other_with_user):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            # The role reads only: no creation, no editing of the own card.
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=own))
        finally:
            frappe.set_user(previous)

        # A 'Співробітник' user with no linked card sees nothing.
        stranger = make_user(roles=["Співробітник"])
        frappe.set_user(stranger.name)
        try:
            self.assertEqual(frappe.get_list(DOCTYPE, pluck="name"), [])
        finally:
            frappe.set_user(previous)

    def test_rls_by_organization(self):
        """Row-level security by organization: a user limited to organization A does not see B."""
        self._assert_exists()
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_employee

        org_a, org_b = make_organization().name, make_organization().name
        emp_a = make_employee(organization=org_a)
        emp_b = make_employee(organization=org_b)

        with _session_user(["Кадровик"], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(emp_a.name, names)
            self.assertNotIn(emp_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=emp_b, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, emp_b.name).check_permission("read")

    def test_manager_sees_only_own_department(self):
        """A manager limited to a department sees employees of that department only."""
        self._assert_exists()
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.payroll import make_employee

        unit_a = make_business_unit(unit_type="department").name
        unit_b = make_business_unit(unit_type="department").name
        emp_a = make_employee()
        emp_b = make_employee()
        # department is read-only and comes from personnel data (ZAR-011): set it directly.
        frappe.db.set_value(DOCTYPE, emp_a.name, "department", unit_a, update_modified=False)
        frappe.db.set_value(DOCTYPE, emp_b.name, "department", unit_b, update_modified=False)

        with _session_user(["Керівник"], user_permissions=[("Business Unit", unit_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(emp_a.name, names)
            self.assertNotIn(emp_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=emp_b, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, emp_b.name).check_permission("read")

    def test_deletion_mark_right(self):
        """deletion_mark can be set only with the 'Позначення на видалення' role."""
        self._assert_exists()
        deletion_mark = _fields()["deletion_mark"]
        self.assertGreater(int(deletion_mark.permlevel or 0), 0, "deletion_mark must be gated by permlevel")
        level = int(deletion_mark.permlevel)
        roles = {p.role for p in _meta().permissions if int(p.permlevel or 0) == level and p.write}
        self.assertIn("Позначення на видалення", roles)
        self.assertNotIn("Кадровик", roles, "plain HR must not mark for deletion")

        doc = frappe.get_doc(_new_employee_values())
        doc.insert(ignore_permissions=True)

        # Frappe silently resets a permlevel field the user cannot write.
        with _session_user(["Кадровик"]):
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.deletion_mark = 1
            loaded.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark"), 0)

        with _session_user(["Кадровик", "Позначення на видалення"]):
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.deletion_mark = 1
            loaded.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark"), 1)

    # ---- factory, desk, translations ---------------------------------------

    def test_factory_make_employee(self):
        """Factory returns a saved employee: new person, an existing organization, state not_hired."""
        self._assert_exists()
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_employee, make_individual

        make_organization()
        emp = make_employee()
        self.assertEqual(emp.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, emp.name))
        self.assertEqual(emp.state, "not_hired")
        self.assertEqual(emp.employment_type, "main")
        self.assertEqual(emp.payout_method, "cash")
        self.assertTrue(frappe.db.exists("Individual", emp.individual))
        self.assertTrue(frappe.db.exists("Organization", emp.organization))
        self.assertTrue(emp.employee_number)
        self.assertTrue(emp.title)

        again = make_employee()
        self.assertNotEqual(again.individual, emp.individual, "every call creates a new individual")

        person = make_individual(last_name="Шевченко")
        org = make_organization().name
        custom = make_employee(individual=person.name, organization=org, employment_type="civil_contract")
        self.assertEqual(custom.individual, person.name)
        self.assertEqual(custom.organization, org)
        self.assertEqual(custom.employment_type, "civil_contract")
        self.assertEqual(custom.state, "not_hired")

    def test_in_desk_payroll(self):
        """Employee is in DESK['Payroll']; existing entries are kept."""
        from beeone_app.payroll.platform import DESK

        self.assertIn(DOCTYPE, desk_names(DESK["payroll"]))
        for existing in ("Position", "Work Schedule", "Earning Deduction Kind", "Individual"):
            self.assertIn(existing, desk_names(DESK["payroll"]), "existing DESK entries must be kept")

    def test_ukrainian_translations(self):
        """uk.csv translates the DocType, every field label and the buttons; existing rows stay."""
        self._assert_exists()
        csv_path = Path(__file__).resolve().parents[2] / "payroll" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8") as f:
            translations = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
        self.assertEqual(translations.get("Individual"), "Фізична особа", "existing rows must be preserved")
        self.assertIn("Position", translations, "existing rows must be preserved")
        keys = {DOCTYPE}
        for field in _fields().values():
            if field.label and field.fieldtype != "Column Break":
                keys.add(field.label)
        # Labels already translated by the core are not duplicated, others must be present.
        missing = [k for k in keys if k not in translations and frappe._(k, lang="uk") == k]
        self.assertEqual(missing, [], f"Missing uk translations: {missing}")
        self.assertEqual(frappe._(DOCTYPE, lang="uk"), "Співробітник")
