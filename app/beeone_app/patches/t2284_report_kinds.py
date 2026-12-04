# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Report Kind «Орган подання» and the statistical kinds on an existing site (ZVT-031, T-2284).
Source of truth: docs/звітність/види-звітів.md, docs/звітність/статистична-звітність.md.

Adds the `recipient` column (model sync of the DocType), fills it for the kinds that have none (predefined — the
supplied value, a user's kind — by the prefix of its form code), replaces the superseded supplied title of
`ssc_report` and adds the missing predefined kinds (`stat_enterprise_short`, `stat_labour`, ...). Rows, reports and
links that exist are kept: a kind is never renamed or deleted, a value the user entered is never overwritten.
Adds the supplied appendices of the kinds (ZVT-032, `ensure_appendices` inside `ensure_predefined`: a user row is kept).
Then adds the matrix rows Ю1–Ю4 of the statistical kinds (ZVT-035: `ensure_statistics_rows`).
Idempotent: a repeated run finds nothing to change.
"""

import frappe

from beeone_app.tax_reporting.data.report_kinds import ensure_predefined
from beeone_app.tax_reporting.data.reporting_matrix import ensure_statistics_rows


def execute():
    frappe.reload_doc("tax_reporting", "doctype", "report_kind")
    ensure_predefined()
    ensure_statistics_rows()
    frappe.db.commit()
