from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.forms import tck_notice
from beeone_app.tax_reporting.blanks.forms import _official_forms
from beeone_app.tests.base import HiveFirmTestCase


class TestT2575Military(HiveFirmTestCase):
    def test_individual_military_schema_and_recipient(self):
        meta = frappe.get_meta("Individual")
        fields = {field.fieldname: field for field in meta.fields}
        # labels are English source strings, the user sees the uk translation (docs/05-платформа.md)
        self.assertEqual(fields["military_section"].label, "Military Registration")
        self.assertEqual(frappe._(fields["military_section"].label, lang="uk"), "Військовий облік")
        self.assertEqual(frappe._(fields["tck"].label, lang="uk"), "ТЦК та СП, де перебуває на обліку")
        for name in ("military_status", "military_rank", "military_specialty", "military_category",
                     "military_document", "tck", "is_reserved", "reserved_until"):
            self.assertIn(name, fields)
        self.assertEqual(fields["military_status"].options.splitlines(), ["", "liable", "conscript", "reservist", "not_liable"])
        for name in ("military_rank", "military_specialty", "military_category", "military_document", "tck"):
            self.assertLessEqual(fields[name].length, 140)
        self.assertEqual(report_kinds.BY_CODE["tck_hire_notice"]["recipient"], "ТЦК та СП")
        self.assertEqual(report_kinds.BY_CODE["military_headcount"]["deadline_days"], 15)

    def test_headcount_counts_workers_military_reserved_and_conscripts(self):
        employees = [SimpleNamespace(individual=str(n)) for n in range(3)]
        persons = {
            "0": {"military_status": "liable", "is_reserved": 1, "reserved_until": "2026-12-31"},
            "1": {"military_status": "reservist", "is_reserved": 0, "reserved_until": None},
            "2": {"military_status": "conscript", "is_reserved": 0, "reserved_until": None},
        }
        with patch.object(tck_notice.c, "employees_on", return_value=employees), \
             patch.object(frappe.db, "get_value", side_effect=lambda doctype, name, fields, **kwargs: persons[name]):
            values = tck_notice._headcount(SimpleNamespace(organization="ORG", date_to="2026-12-31"))
        self.assertEqual(values, {"1": 3, "2": 2, "3": 1, "4": 1})

    def test_tck_controls_missing_document_is_error_and_empty_is_warning(self):
        with patch.object(tck_notice, "_events", return_value=[{"full_name": "Іван Петренко", "military_document": ""}]):
            checks = tck_notice.run_controls({"report_kind": "tck_hire_notice"})
        self.assertEqual(checks[0]["result"], "Помилка")
        with patch.object(tck_notice, "_events", return_value=[]):
            checks = tck_notice.run_controls({"report_kind": "tck_hire_notice"})
        self.assertEqual(checks[1]["result"], "Попередження")

    def test_both_print_forms_return_html(self):
        doc = frappe._dict({"organization": "ORG", "filed_on": "2026-12-31", "rows": [], "appendix_rows": []})
        with patch.object(_official_forms.s, "org_info", return_value=frappe._dict(name="Орг", code="123")), \
             patch.object(_official_forms.s, "signatures", return_value="<signature>"), \
             patch.object(_official_forms, "_military_table", return_value=[]):
            self.assertIn("ТЦК", _official_forms.tck_hire_notice(doc))
            self.assertIn("ВІЙСЬКОВОЗОБОВ", _official_forms.military_headcount(doc))
