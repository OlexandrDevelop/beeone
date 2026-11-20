# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Report Kind «Орган подання» and the statistical kinds on an existing site (ZVT-031, T-2284).
Source of truth: docs/звітність/види-звітів.md, docs/звітність/статистична-звітність.md.

Adds the `recipient` column (model sync of the DocType), fills it for the kinds that have none (predefined — the
supplied value, a user's kind — by the prefix of its form code), replaces the superseded supplied title of
`ssc_report` and adds the missing predefined kinds (`stat_enterprise_short`, `stat_labour`, ...). Rows, reports and
links that exist are kept: a kind is never renamed or deleted, a value the user entered is never overwritten.
Idempotent: a repeated run finds nothing to change.
"""

import frappe

from hivefirm.tax_reporting.data.report_kinds import ensure_predefined


def execute():
    frappe.reload_doc("tax_reporting", "doctype", "report_kind")
    ensure_predefined()
    frappe.db.commit()
