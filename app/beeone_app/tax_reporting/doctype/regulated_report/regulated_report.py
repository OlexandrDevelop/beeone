# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Regulated Report: base document of the tax reporting subsystem (ZVT-009).

Single source of truth: docs/звітність/регламентований-звіт.md. This module holds the structure, numbering and
row-level security by organization; the movements of «Розрахунки з бюджетом» are in
tax_reporting/budget_settlement_movements.py (T-2263); statistical kinds are filled by tax_reporting/statistics.py (ZVT-033); other filling, checks and state transitions belong to later tasks.
"""

import frappe
from frappe import _

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "РЗ"
ADMIN_ROLE = "Адміністратор"


def _allowed_organizations(user) -> list[str] | None:
    """Organizations the user is limited to by User Permission; None when there is no limit."""
    if user == "Administrator":
        return None
    roles = frappe.get_roles(user)
    if "System Manager" in roles or ADMIN_ROLE in roles:
        return None
    allowed = frappe.get_all(
        "User Permission", filters={"user": user, "allow": "Organization"}, pluck="for_value", ignore_permissions=True
    )
    return allowed or None


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    allowed = _allowed_organizations(user)
    if allowed is None:
        return True
    return (doc.get("organization") or None) in allowed


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    allowed = _allowed_organizations(user)
    if allowed is None:
        return ""
    return "`tabRegulated Report`.`organization` in ({})".format(", ".join(frappe.db.escape(o) for o in allowed))


class RegulatedReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        from beeone_app.tax_reporting.data.report_form_rows import FORM_NAMES

        if self.get("report_kind") in FORM_NAMES:
            from beeone_app.tax_reporting import statistics

            statistics.check_not_fop(self.organization)
            statistics.check_period(self, self.report_kind)

    def on_update(self):
        """Persist the filing date on the Business Units included in an accepted 20-ОПП."""
        if self.report_kind != "objects_20opp" or self.get("status") != "accepted":
            return
        import json
        from frappe.utils import nowdate

        for row in self.get("appendix_rows") or []:
            if row.get("appendix_code") != "20ОПП":
                continue
            try:
                data = json.loads(row.get("data") or "{}")
            except (TypeError, ValueError):
                continue
            if data.get("unit") and frappe.db.exists("Business Unit", data["unit"]):
                frappe.db.set_value("Business Unit", data["unit"], "opp_registered_on", nowdate(), update_modified=False)

    def before_validate(self):
        from beeone_app.tax_reporting import fill

        if not self.get("periodicity") and self.get("report_kind"):
            from beeone_app.tax_reporting.data.report_kinds import periodicity_for

            self.periodicity = periodicity_for(self.report_kind, self.get("organization"))[0]
        if self.get("periodicity") and (self.get("period_from") or (self.get("year") and self.get("period_number"))):
            fill.set_period(self)
        fill.set_requisites(self)

    def onload(self):
        from beeone_app.tax_reporting import view

        self.set_onload("form_view", view.render(self))

    @frappe.whitelist()
    def fill_all(self):
        """«Заповнити все»: the generator of the kind fills the lines, the appendices and the checks (tax_reporting.fill)."""
        from beeone_app.tax_reporting import fill

        if self.docstatus != 0:
            frappe.throw(_("Звіт проведено: створіть уточнюючий або скасуйте проведення"))
        if self.get("status") in ("signed", "sent", "accepted"):
            frappe.throw(_("Звіт підписано: зміни заборонені"))
        fill.fill_all(self)
        self.save()
        return self.name

    @frappe.whitelist()
    def fill_statistics(self):
        """«Заповнити» of the statistical kinds (ZVT-033): rows from the accounting, manual values are kept."""
        from beeone_app.tax_reporting import statistics

        if self.get("report_kind") not in statistics.GENERATORS:
            frappe.throw(_("Вид звіту не є статистичним"))
        statistics.fill(self)
        self.status = "filled"
        self.save()
        return self.name

    def make_movements(self):
        from beeone_app.tax_reporting.budget_settlement_movements import BUDGET_SETTLEMENT, report_rows

        return {BUDGET_SETTLEMENT: report_rows(self)}

    def _check_before_unpost(self):
        super()._check_before_unpost()
        from beeone_app.tax_reporting.budget_settlement_movements import SUBMITTED_STATUSES

        if self.get("status") in SUBMITTED_STATUSES:
            frappe.throw(_("Звіт подано: створіть уточнюючий"))
