# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Vacation Reserve Inventory document, «Інвентаризація резерву відпусток» (ZAR-096, ZAR-097):
structure, numbering, rights, header behavior, the command «Заповнити», the required reserve and the totals, checks.

Source: docs/зарплата/інвентаризація-резерву-відпусток.md. Movements (РЕЗ-7, РЕЗ-8) are not implemented here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Vacation Reserve Inventory"
DEFAULT_PREFIX = "ІР"
RESERVE_ACCOUNT = "471"
VACATION_KIND = "vacation_pay"
ANNUAL_DAYS = Decimal(24)  # calendar days of the annual leave per year of work (ЗУ «Про відпустки», ст. 6)
YEAR_DAYS = Decimal(365)
CENT = Decimal("0.01")
SETTINGS_FIELDS = ("planned_vacation_pay_year", "planned_wage_fund_year", "ssc_rate", "vacation_expense_item")


def _dec(value):
    return Decimal(str(value or 0))


def _round(value):
    return _dec(value).quantize(CENT, ROUND_HALF_UP)


def year_end(year=None):
    return getdate(f"{year or getdate(nowdate()).year}-12-31")


def row_amount(unused_days, average_daily_pay, ssc_rate):
    """required_amount = round(unused_days × average_daily_pay × (1 + ssc_rate / 100), 2)."""
    return _round(_dec(unused_days) * _dec(average_daily_pay) * (1 + _dec(ssc_rate) / 100))


def reserve_settings(organization):
    """Provision Settings of the organization (named by it); None when absent."""
    if not organization or not frappe.db.exists("Provision Settings", organization):
        return None
    return frappe.get_doc("Provision Settings", organization)


def settings_ssc_rate(organization):
    settings = reserve_settings(organization)
    return settings.ssc_rate if settings and settings.ssc_rate is not None else None


def reserve_balance(organization, on_date, exclude_registrar=None):
    """Credit balance of 471 on the end of the date, the movements of the registrar excluded."""
    query = """select coalesce(sum(case when account_cr = %(a)s then amount else 0 end), 0)
        - coalesce(sum(case when account_dr = %(a)s then amount else 0 end), 0)
        from `tabLedger Entry`
        where organization = %(o)s and posting_date <= %(d)s and (account_cr = %(a)s or account_dr = %(a)s)"""
    values = {"a": RESERVE_ACCOUNT, "o": organization, "d": getdate(on_date)}
    if exclude_registrar:
        query += " and not (registrar_type = %(rt)s and registrar = %(rn)s)"
        values.update(rt=DOCTYPE, rn=exclude_registrar)
    return _round(frappe.db.sql(query, values)[0][0])


def vacation_days_used(employee, organization, on_date):
    """Days paid by the posted Payroll Accrual rows of the kind «Відпустка» up to the date."""
    value = frappe.db.sql(
        """select coalesce(sum(i.qty), 0) from `tabPayroll Accrual Item` i
        join `tabPayroll Accrual` a on a.name = i.parent
        where a.docstatus = 1 and a.organization = %s and i.employee = %s and i.earning_kind = %s and a.pay_period <= %s""",
        (organization, employee, VACATION_KIND, getdate(on_date)),
    )[0][0]
    return _dec(value)


def vacation_days_entitled(employee, on_date):
    """Right to the annual leave from the hire date to the date (24 days per year of work, pro rata)."""
    from beeone_app.payroll.employee_history import current_fields

    hire_date = current_fields(employee, on_date)["hire_date"]
    if not hire_date:
        return Decimal(0)
    days = (getdate(on_date) - getdate(hire_date)).days + 1
    return (ANNUAL_DAYS * days / YEAR_DAYS).quantize(CENT, ROUND_HALF_UP) if days > 0 else Decimal(0)


def unused_days(employee, organization, on_date):
    return max(vacation_days_entitled(employee, on_date) - vacation_days_used(employee, organization, on_date), Decimal(0))


class VacationReserveInventory(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    # ---------------------------------------------------------------- behavior

    def before_validate(self):
        if not self.posting_date:
            self.posting_date = year_end()
        if self.ssc_rate is None and self.organization:
            self.ssc_rate = settings_ssc_rate(self.organization)
        self.recalculate()

    def recalculate(self):
        """Row amounts, the total, the balance of 471 without this document and the delta."""
        for row in self.rows or []:
            row.required_amount = float(row_amount(row.unused_days, row.average_daily_pay, self.ssc_rate))
        self.required_amount = float(_round(sum(_dec(row.required_amount) for row in self.rows or [])))
        self.recalculate_balance()

    def recalculate_balance(self):
        balance = Decimal(0)
        if self.organization and self.posting_date:
            balance = reserve_balance(self.organization, self.posting_date, self.name if not self.is_new() else None)
        self.current_balance = float(balance)
        self.delta = float(_round(_dec(self.required_amount) - balance))

    def on_organization_change(self):
        self.rows = []
        self.ssc_rate = settings_ssc_rate(self.organization)
        self.recalculate()

    @frappe.whitelist()
    def fill(self):
        """Command «Заповнити»: working employees of the organization with unused days and their average daily pay."""
        from beeone_app.payroll import average_pay
        from beeone_app.payroll.employee_history import state_on

        if not self.organization:
            frappe.throw(_("Вкажіть організацію"))
        on_date = getdate(self.posting_date or year_end())
        employees = frappe.get_all(
            "Employee", filters={"organization": self.organization, "deletion_mark": 0}, pluck="name", order_by="name"
        )
        self.rows = []
        for employee in employees:
            state = state_on(employee, on_date)
            if not state or not state["is_working"]:
                continue
            days = unused_days(employee, self.organization, on_date)
            if days <= 0:
                continue
            pay = average_pay.average_daily_pay(employee, self.organization, on_date)
            self.append("rows", {"employee": employee, "unused_days": float(days), "average_daily_pay": float(pay)})
        self.recalculate()
        return self.as_dict()

    # ---------------------------------------------------------------- checks

    def validate(self):
        self._check_date()
        self._check_organization()
        self._check_ssc_rate()
        self._check_rows()

    def _check_date(self):
        date = getdate(self.posting_date)
        if (date.month, date.day) != (12, 31):
            frappe.throw(_("Інвентаризацію резерву відпусток проводять станом на 31 грудня"))
        other = frappe.db.get_value(
            DOCTYPE,
            {
                "organization": self.organization,
                "docstatus": 1,
                "name": ["!=", self.name or ""],
                "posting_date": ["between", [f"{date.year}-01-01", f"{date.year}-12-31"]],
            },
            "name",
        )
        if other:
            frappe.throw(_("Інвентаризацію за {0} уже проведено: {1}").format(date.year, other))

    def _check_organization(self):
        settings = reserve_settings(self.organization)
        if not settings or not settings.vacation_reserve:
            frappe.throw(_("Резерв відпусток не ведеться в організації {0}").format(self.organization))

    def _check_ssc_rate(self):
        if self.ssc_rate is None or not 0 <= _dec(self.ssc_rate) <= 100:
            frappe.throw(_("Ставка ЄСВ має бути в межах 0–100"))

    def _check_rows(self):
        seen = set()
        for row in self.rows or []:
            if row.employee in seen:
                frappe.throw(_("Рядок {0}: працівник уже є в таблиці").format(row.idx))
            seen.add(row.employee)
            if _dec(row.unused_days) < 0 or _dec(row.average_daily_pay) < 0:
                frappe.throw(_("Рядок {0}: дні і оплата не можуть бути від'ємними").format(row.idx))

    def before_submit(self):
        settings = reserve_settings(self.organization)
        if not settings or any(settings.get(field) in (None, "") for field in SETTINGS_FIELDS):
            frappe.throw(_("Заповніть налаштування резервів організації"))

    # ---------------------------------------------------------------- cancel

    def before_cancel(self):
        """Cancel is blocked once a vacation reserve accrual of a later period is posted. The document writes no payroll
        registers (only РЕЗ-7 / РЕЗ-8 entries, written by the ledger postings and removed on cancel)."""
        date = getdate(self.posting_date)
        later = frappe.db.exists(
            "Provision Accrual",
            {
                "docstatus": 1,
                "organization": self.organization,
                "operation_kind": "vacation",
                "posting_date": [">", date],
            },
        )
        if later:
            frappe.throw(_("Є нарахування резерву відпусток після {0}").format(date.strftime("%d.%m.%Y")))
