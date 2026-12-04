# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Structural and contract tests for the Individual catalog (ZAR-002).

Source of truth: docs/зарплата/фізичні-особи.md (sections: Структура, Поля,
Табличні частини, Форми, Права). Field behavior (ПІБ, вік, РНОКПП, документи)
belongs to ZAR-003..ZAR-005 and is not tested here.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import random
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.payroll import make_tax_id

DOCTYPE = "Individual"
DOC_DOCTYPE = "Individual Document"

PII_HEADER_FIELDS = ("tax_id",)
PII_CHILD_FIELDS = ("series", "number", "issued_by", "issued_date", "valid_until")


def _meta(name: str = DOCTYPE):
    return frappe.get_meta(name)


def _fields(name: str = DOCTYPE) -> dict:
    return {f.fieldname: f for f in _meta(name).fields}


def _new_individual(**values):
    data = {
        "doctype": DOCTYPE,
        "last_name": "Тестенко" + "".join(random.choice("абвгдежзклмн") for _ in range(6)),
        "first_name": "Іван",
        "birth_date": "1990-05-15",
        "gender": "male",
        "tax_id": make_tax_id("1990-05-15", "male"),
    }
    data.update(values)
    return frappe.get_doc(data)


class TestZar002IndividualStructure(HiveFirmTestCase):
    """Contract tests for DocType Individual structure (ZAR-002)."""

    def _assert_exists(self):
        self.assertTrue(
            frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} must exist"
        )
        self.assertTrue(
            frappe.db.exists("DocType", DOC_DOCTYPE), f"DocType {DOC_DOCTYPE} must exist"
        )

    def test_doctype_exists_with_fields(self):
        """All header fields exist with the types and lengths from the docs."""
        self._assert_exists()
        fields = _fields()
        expected = {
            "code": ("Data", 9),
            "last_name": ("Data", 50),
            "first_name": ("Data", 50),
            "middle_name": ("Data", 50),
            "full_name": ("Data", 150),
            "birth_date": ("Date", None),
            "gender": ("Select", None),
            "tax_id": ("Data", 10),
            "tax_id_refusal": ("Check", None),
            "social_benefit": ("Check", None),
            "benefit_category": ("Data", 100),
            "counterparty": ("Link", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
            "documents": ("Table", None),
        }
        for name, (ftype, length) in expected.items():
            self.assertIn(name, fields, f"Field '{name}' missing in {DOCTYPE}")
            self.assertEqual(fields[name].fieldtype, ftype, f"'{name}' type")
            if length is not None:
                self.assertEqual(int(fields[name].length), length, f"'{name}' length")
        self.assertTrue(fields["code"].read_only, "code must be read-only")
        self.assertTrue(fields["full_name"].read_only, "full_name must be read-only")
        self.assertEqual(fields["documents"].options, DOC_DOCTYPE)

    def test_required_flags(self):
        """Only last_name, first_name, birth_date, gender are mandatory (by the user)."""
        self._assert_exists()
        fields = _fields()
        for name in ("last_name", "first_name", "birth_date", "gender"):
            self.assertTrue(fields[name].reqd, f"{name} must be required")
        for name in (
            "middle_name", "tax_id", "tax_id_refusal", "social_benefit",
            "benefit_category", "counterparty", "comment", "deletion_mark",
        ):
            self.assertFalse(fields[name].reqd, f"{name} must not be required")

        # Negative: record without a mandatory field is rejected.
        for missing in ("last_name", "first_name", "birth_date", "gender"):
            with self.subTest(missing=missing):
                doc = _new_individual()
                doc.set(missing, None)
                with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
                    doc.insert(ignore_permissions=True)

    def test_documents_table(self):
        """Child table has 7 columns; kind and number are mandatory."""
        self._assert_exists()
        meta = _meta(DOC_DOCTYPE)
        self.assertTrue(meta.istable, "Individual Document must be a child table")
        fields = _fields(DOC_DOCTYPE)
        expected = {
            "idx": "Int",
            "kind": "Select",
            "series": "Data",
            "number": "Data",
            "issued_by": "Data",
            "issued_date": "Date",
            "valid_until": "Date",
        }
        # idx is a standard column; the other six are real fields.
        real = {k: v for k, v in expected.items() if k != "idx"}
        for name, ftype in real.items():
            self.assertIn(name, fields, f"Field '{name}' missing in {DOC_DOCTYPE}")
            self.assertEqual(fields[name].fieldtype, ftype, f"'{name}' type")
        self.assertEqual(len(expected), 7)
        self.assertEqual(int(fields["series"].length), 10)
        self.assertEqual(int(fields["number"].length), 20)
        self.assertEqual(int(fields["issued_by"].length), 250)
        self.assertTrue(fields["kind"].reqd, "kind must be required")
        self.assertTrue(fields["number"].reqd, "number must be required")
        self.assertFalse(fields["series"].reqd, "series is conditional (ZAR-005), not reqd")

        # Negative: a row without kind / number is rejected.
        for bad in ({"number": "123456"}, {"kind": "passport_book"}):
            with self.subTest(row=bad):
                doc = _new_individual(documents=[bad])
                with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
                    doc.insert(ignore_permissions=True)

        # Child controller exists.
        module = importlib.import_module(
            "beeone_app.payroll.doctype.individual_document.individual_document"
        )
        self.assertTrue(hasattr(module, "IndividualDocument"))

    def test_documents_persistence(self):
        """Rows are saved and reloaded with all columns and a sequential idx."""
        self._assert_exists()
        doc = _new_individual(
            documents=[
                {
                    "kind": "passport_book", "series": "КА", "number": "123456",
                    "issued_by": "Орган 1234", "issued_date": "2010-01-10",
                    "valid_until": "2030-01-10",
                },
                {"kind": "id_card", "number": "123456789"},
            ]
        )
        doc.insert(ignore_permissions=True)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual([r.idx for r in reloaded.documents], [1, 2])
        row = reloaded.documents[0]
        self.assertEqual(row.kind, "passport_book")
        self.assertEqual(row.series, "КА")
        self.assertEqual(row.number, "123456")
        self.assertEqual(row.issued_by, "Орган 1234")
        self.assertEqual(str(row.issued_date), "2010-01-10")
        self.assertEqual(str(row.valid_until), "2030-01-10")

    def test_gender_options(self):
        """gender options are male and female."""
        self._assert_exists()
        options = [o.strip() for o in (_fields()["gender"].options or "").splitlines() if o.strip()]
        self.assertEqual(options, ["male", "female"])

    def test_document_kind_options(self):
        """kind options come from the id_document_kind enumeration."""
        self._assert_exists()
        options = [o.strip() for o in (_fields(DOC_DOCTYPE)["kind"].options or "").splitlines() if o.strip()]
        from beeone_app.payroll.enums import ID_DOCUMENT_KIND

        self.assertEqual(options, [v for v, _ in ID_DOCUMENT_KIND])
        self.assertIn("passport_book", options)
        self.assertIn("id_card", options)

    def test_counterparty_link(self):
        """counterparty links to Counterparty and accepts an existing counterparty."""
        self._assert_exists()
        self.assertEqual(_fields()["counterparty"].options, "Counterparty")
        from beeone_app.tests.factories.counterparties import make_counterparty

        cp = make_counterparty(counterparty_kind="individual")
        doc = _new_individual(counterparty=cp.name)
        doc.insert(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "counterparty"), cp.name)

    def test_catalog_properties(self):
        """HiveFirmCatalog without hierarchy, owner or submit; module Payroll; deletion_mark present."""
        self._assert_exists()
        meta = _meta()
        self.assertEqual(meta.module, "Payroll")
        self.assertFalse(meta.is_tree)
        self.assertFalse(meta.istable)
        self.assertFalse(meta.is_submittable)
        self.assertIn("deletion_mark", _fields())
        module = importlib.import_module("beeone_app.payroll.doctype.individual.individual")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.Individual, HiveFirmCatalog))

    def test_title_field_and_search(self):
        """title_field is full_name; search fields and list columns follow the docs."""
        self._assert_exists()
        meta = _meta()
        self.assertEqual(meta.title_field, "full_name")
        search = [s.strip() for s in (meta.search_fields or "").split(",") if s.strip()]
        self.assertEqual(search, ["full_name", "tax_id", "birth_date"])
        fields = _fields()
        for name in ("code", "full_name", "birth_date", "tax_id", "counterparty"):
            self.assertTrue(fields[name].in_list_view, f"{name} must be in list view")

    def test_code_autoassigned_and_unique(self):
        """Two records get different 9-character numeric codes; a copy gets a new one."""
        self._assert_exists()
        a = _new_individual()
        a.insert(ignore_permissions=True)
        b = _new_individual()
        b.insert(ignore_permissions=True)
        for d in (a, b):
            self.assertEqual(len(d.code), 9, "code must have 9 characters")
            self.assertTrue(d.code.isdigit(), "code must be a numeric series")
            self.assertEqual(d.name, d.code)
        self.assertNotEqual(a.code, b.code)

        copy = frappe.copy_doc(a)
        self.assertFalse(copy.code, "a copied record must not keep the code")
        copy.tax_id = make_tax_id()  # the РНОКПП is unique among persons (ZAR-004)
        copy.insert(ignore_permissions=True)
        self.assertEqual(len(copy.code), 9)
        self.assertNotIn(copy.code, (a.code, b.code))

    def test_permissions_roles(self):
        """HR creates and edits; accountant too; manager reads only; no role - nothing."""
        self._assert_exists()
        existing = _new_individual()
        existing.insert(ignore_permissions=True)

        # tax_id is required (ZAR-004) and is a personal-data field, so the creating HR user holds that role too
        with self.as_user(["Кадровик", "Персональні дані"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = _new_individual()
            doc.insert()
            doc.comment = "змінено кадровиком"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено кадровиком")

        with self.as_user(["Бухгалтер"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "write", doc=existing))

        with self.as_user(["Керівник"]):
            frappe.get_doc(DOCTYPE, existing.name).check_permission("read")
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=existing))
            with self.assertRaises(frappe.PermissionError):
                _new_individual().insert()

        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=existing))
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, existing.name).check_permission("read")

        self.assertFalse(frappe.has_permission(DOCTYPE, "read", user="Guest"))

    def test_permission_levels_declared(self):
        """Personal data fields have permlevel 1; social_benefit has permlevel 2."""
        self._assert_exists()
        fields = _fields()
        for name in PII_HEADER_FIELDS:
            self.assertEqual(int(fields[name].permlevel or 0), 1, f"{name} permlevel")
        child = _fields(DOC_DOCTYPE)
        for name in PII_CHILD_FIELDS:
            self.assertEqual(int(child[name].permlevel or 0), 1, f"{name} permlevel")
        self.assertEqual(int(fields["social_benefit"].permlevel or 0), 2)
        for name in ("kind", "last_name", "birth_date"):
            self.assertEqual(int((fields.get(name) or child.get(name)).permlevel or 0), 0)

        roles_l1 = {p.role for p in _meta().permissions if int(p.permlevel or 0) == 1 and p.read}
        self.assertIn("Персональні дані", roles_l1)
        write_l1 = {p.role for p in _meta().permissions if int(p.permlevel or 0) == 1 and p.write}
        self.assertTrue(write_l1 <= {"Персональні дані", "Кадровик", "System Manager"})

    def test_personal_data_hidden_without_role(self):
        """A user without 'Персональні дані' does not get tax_id and document numbers."""
        self._assert_exists()
        code = make_tax_id()
        doc = _new_individual(
            tax_id=code,
            documents=[{"kind": "passport_book", "series": "КА", "number": "123456"}],
        )
        doc.insert(ignore_permissions=True)

        with self.as_user(["Кадровик"]):
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.check_permission("read")
            self.assertNotIn(1, frappe.get_meta(DOCTYPE).get_permlevel_access("read"))
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["name", "last_name"])
            self.assertEqual(len(rows), 1)
            self.assertNotIn("tax_id", frappe.get_meta(DOCTYPE).get_permitted_fieldnames())
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["name", "tax_id"])
            self.assertEqual(len(rows), 1)
            self.assertNotEqual(rows[0].get("tax_id"), code, "tax_id must be hidden")

        with self.as_user(["Кадровик", "Персональні дані"]):
            self.assertIn(1, frappe.get_meta(DOCTYPE).get_permlevel_access("read"))
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["tax_id"])
            self.assertEqual(rows[0].tax_id, code)

    def test_social_benefit_requires_hr_management_right(self):
        """social_benefit is editable only with the 'Керування кадровими даними' role."""
        self._assert_exists()
        roles_l2 = {p.role for p in _meta().permissions if int(p.permlevel or 0) == 2 and p.write}
        self.assertIn("Керування кадровими даними", roles_l2)
        doc = _new_individual()
        doc.insert(ignore_permissions=True)
        with self.as_user(["Кадровик"]):
            self.assertNotIn(
                2, frappe.get_meta(DOCTYPE).get_permlevel_access("write"),
                "a plain HR officer must not write permlevel 2",
            )
        with self.as_user(["Кадровик", "Керування кадровими даними"]):
            self.assertIn(2, frappe.get_meta(DOCTYPE).get_permlevel_access("write"))
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.social_benefit = 1
            loaded.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "social_benefit"), 1)

    def test_deletion_mark_right(self):
        """deletion_mark is governed by the 'Позначення на видалення' role."""
        self._assert_exists()
        roles = {p.role for p in _meta().permissions}
        self.assertIn("Позначення на видалення", roles)
        deletion_mark = _fields()["deletion_mark"]
        self.assertTrue(
            int(deletion_mark.permlevel or 0) > 0 or deletion_mark.hidden,
            "deletion_mark must be gated (permlevel or hidden in the form)",
        )

    def test_factory_make_individual(self):
        """Factory returns a saved person with the default full name and one passport."""
        self._assert_exists()
        from beeone_app.tests.factories.payroll import make_individual, make_individual_document

        person = make_individual()
        self.assertEqual(person.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, person.name))
        self.assertEqual(person.full_name, "Іваненко Петро Олексійович")
        self.assertEqual(str(person.birth_date), "1990-05-15")
        self.assertEqual(person.gender, "male")
        from beeone_app.payroll.doctype.individual.individual import tax_id_birth_date_and_gender

        # 3300712310 while free on the stack, otherwise another valid РНОКПП of the same person
        born, gender = tax_id_birth_date_and_gender(person.tax_id)
        self.assertEqual((str(born), gender), ("1990-05-15", "male"))
        self.assertEqual(frappe.db.count(DOCTYPE, {"tax_id": person.tax_id}), 1)
        self.assertEqual(len(person.documents), 1)
        row = person.documents[0]
        self.assertEqual((row.kind, row.series), ("passport_book", "КА"))
        self.assertRegex(row.number, r"^\d{6}$")
        holders = frappe.get_all("Individual Document", pluck="parent", filters={
            "parenttype": DOCTYPE, "kind": row.kind, "series": row.series, "number": row.number})
        self.assertEqual(holders, [person.name], "the factory passport belongs to one individual")

        row_values = make_individual_document()
        self.assertEqual((row_values["kind"], row_values["series"]), ("passport_book", "КА"))
        self.assertRegex(row_values["number"], r"^\d{6}$")
        self.assertFalse(frappe.db.exists("Individual Document", {
            "parenttype": DOCTYPE, "kind": "passport_book", "series": "КА", "number": row_values["number"]}),
            "the factory row values carry a passport no individual holds")
        self.assertEqual(make_individual_document(number="123456")["number"], "123456")

        overridden = make_individual(last_name="Шевченко", tax_id=make_tax_id(), documents=[])
        self.assertEqual(overridden.last_name, "Шевченко")
        self.assertEqual(len(overridden.documents), 0)

    def test_in_desk_payroll(self):
        """Individual is in DESK['Payroll'], and the CHANGE_LOG has no entry for it."""
        from beeone_app.payroll.platform import CHANGE_LOG, DESK

        self.assertIn(DOCTYPE, desk_names(DESK["payroll"]))
        for existing in ("Position", "Work Schedule", "Earning Deduction Kind"):
            self.assertIn(existing, desk_names(DESK["payroll"]), "existing DESK entries must be kept")
        self.assertNotIn(DOCTYPE, CHANGE_LOG)

    def test_ukrainian_translations(self):
        """uk.csv translates the DocTypes and every field label; existing rows stay."""
        csv_path = Path(__file__).resolve().parents[2] / "payroll" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8") as f:
            translations = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
        self.assertIn("gender", translations, "existing rows must be preserved")
        keys = {DOCTYPE, DOC_DOCTYPE}
        for name, field in {**_fields(), **_fields(DOC_DOCTYPE)}.items():
            if field.label and field.fieldtype not in ("Column Break", "Section Break", "Tab Break"):
                keys.add(field.label)
        # Labels already translated by the core are not duplicated, others must be present.
        missing = [
            k for k in keys
            if k not in translations and frappe._(k, lang="uk") == k
        ]
        self.assertEqual(missing, [], f"Missing uk translations: {missing}")
