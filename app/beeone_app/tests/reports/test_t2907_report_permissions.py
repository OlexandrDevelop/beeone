"""T-2907: every role of a report reads and reports the report's ref_doctype, otherwise frappe.desk.query_report
refuses the report with «У вас немає права отримати звіт» (has_permission(ref_doctype, "report"))."""

import glob
import json
import os
import unittest

import frappe

APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# the reports whose roles the user named in the task, by report name
REPORTED = {
    "Budget Settlements Report": "Budget Settlement",
    "Vacation Balance": "Employee",
    "Personnel Settlements": "Payroll Settlements",
    "Credit Line Usage": "Counterparty Contract",
    "Advance Holders Report": "Advance Holder Settlements",
}


def load(pattern):
    out = {}
    for path in glob.glob(os.path.join(APP, pattern), recursive=True):
        if os.path.basename(os.path.dirname(path)) + ".json" != os.path.basename(path):
            continue
        with open(path, encoding="utf-8") as f:
            out[path] = json.load(f)
    return out


def doctypes():
    return {d["name"]: d for d in load("**/doctype/*/*.json").values()}


def reports():
    return [r for r in load("**/report/*/*.json").values() if r.get("doctype") == "Report" and r.get("ref_doctype")]


class TestReportRolesCanReportRefDoctype(unittest.TestCase):
    def test_every_report_role_has_read_and_report_on_ref_doctype(self):
        dts = doctypes()
        missing = []
        for report in reports():
            dt = dts.get(report["ref_doctype"])
            if dt is None or dt.get("istable") or dt.get("issingle"):
                continue  # core doctypes (Activity Log), child tables and singles are not checked
            for role in (r["role"] for r in report.get("roles", [])):
                if role == "System Manager":
                    continue
                granted = any(
                    p["role"] == role and not p.get("permlevel") and p.get("read") and p.get("report")
                    for p in dt.get("permissions", [])
                )
                if not granted:
                    missing.append(f"{report['name']}: {role} on {report['ref_doctype']}")
        self.assertEqual(missing, [])

    def test_the_five_reported_reports_are_still_checked(self):
        by_name = {r["name"]: r["ref_doctype"] for r in reports()}
        for name, ref in REPORTED.items():
            self.assertEqual(by_name.get(name), ref, name)

    def test_site_doctype_grants_every_report_role_the_report_right(self):
        for name, ref in REPORTED.items():
            granted = {p.role for p in frappe.get_meta(ref).permissions if p.read and p.report and not p.permlevel}
            roles = {r.role for r in frappe.get_doc("Report", name).roles} - {"System Manager"}
            self.assertFalse(roles - granted, f"{name}: {ref}")
