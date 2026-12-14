# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""SSC Self Calculation: quarterly ESV of a sole proprietor for oneself (ZVT-016).

Single source of truth: docs/звітність/есв-фоп-за-себе.md. This module holds the structure, numbering and
row-level security by organization, the Budget Settlement movements (tax_reporting/budget_settlement_movements.py,
T-2263), the filling of the three months, the totals, the checks and create_for_quarter (T-2883).

Rules of the filling (validate): the months are filled from the tax parameters when the table is empty; a row without an
amount gets round(base × rate / 100, 2) (А1); an exempt row has base and amount 0; the amounts typed by the user are
kept (the form handlers in ssc_self_calculation_form.py recount the rows when the kind or the dates change).
"""

import calendar
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЄС"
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
    return "`tabSSC Self Calculation`.`organization` in ({})".format(", ".join(frappe.db.escape(o) for o in allowed))


SOLE_PROPRIETOR = "individual_entrepreneur"
CHARGE_KIND = "ssc_self"
MONTH_NAMES = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень",
               "жовтень", "листопад", "грудень")
PARAMETER_TITLES = {"min_wage": "Мінімальна заробітна плата", "ssc_max_multiplier": "Кратність максимальної бази ЄСВ"}


def quarter_label(year, quarter):
    return f"{('I', 'II', 'III', 'IV')[cint(quarter) - 1]} кв. {cint(year)}"


def quarter_months(year, quarter):
    first = 3 * (cint(quarter) - 1) + 1
    return [date(cint(year), month, 1) for month in range(first, first + 3)]


def _month_end(day):
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


def _money(value):
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def _parameter(name, organization, day):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter(name, organization, day)
    if value is None:
        frappe.throw(_("Не задано параметр „{0}“ на {1}").format(
            _(PARAMETER_TITLES.get(name, name)), getdate(day).strftime("%d.%m.%Y")))
    return flt(value)


def limits(organization, day):
    """(minimum, maximum) of the monthly base on the date: the minimum wage and ssc_max_multiplier × the minimum wage."""
    minimum = _parameter("min_wage", organization, day)
    return minimum, flt(minimum * _parameter("ssc_max_multiplier", organization, day), 2)


def quarter_rate(doc):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter("ssc_rate", doc.organization, quarter_months(doc.year, doc.quarter)[0])
    return flt(value if value is not None else doc.get("rate") or 22)


def is_exempt(doc, month):
    """A month is exempt when the base is «Звільнено» and the whole month lies in the exemption dates."""
    if doc.get("base_kind") != "exempt" or not doc.get("exempt_from") or not doc.get("exempt_to"):
        return False
    return getdate(doc.exempt_from) <= month and getdate(doc.exempt_to) >= _month_end(month)


def fill_months(doc, recount=False):
    """The three months of the quarter. `recount`: the bases and amounts are recomputed by the kind (a minimum base for
    «Мінімальний», the typed base kept for «Обрана база», 0 for the exempt months); otherwise the typed rows are kept."""
    rate = quarter_rate(doc)
    typed = {getdate(r.month): r for r in doc.get("months") or [] if r.get("month")}
    if not recount and len(typed) == len(doc.get("months") or []) and len(typed) == 3:
        rows = list(doc.months)
    else:
        rows = []
    if not rows:
        doc.set("months", [])
        for month in quarter_months(doc.year, doc.quarter):
            old = typed.get(month)
            base = flt(old.base) if old and doc.base_kind == "chosen" else _parameter("min_wage", doc.organization, month)
            rows.append(doc.append("months", {"month": month, "base": base, "rate": rate, "amount": 0}))
        recount = True
    for row in rows:
        row.rate = rate
        row.exempt = 1 if is_exempt(doc, getdate(row.month)) else 0
        if row.exempt:
            row.base = row.amount = 0
        elif recount or not flt(row.amount):
            row.amount = flt(flt(row.base) * rate / 100, 2)


def payment_deadline(year, quarter):
    """The 20th of the month after the quarter (ст. 9 Закону про ЄСВ), moved to a working day."""
    from beeone_app.tax_reporting.fop_taxes import _ssc_deadline

    return _ssc_deadline(cint(year), cint(quarter))


def paid_for(organization, year, quarter):
    rows = frappe.get_all("Budget Settlement", filters={
        "organization": organization, "charge_kind": CHARGE_KIND, "tax_period": quarter_months(year, quarter)[0],
    }, pluck="paid", limit_page_length=0, ignore_permissions=True)
    return flt(sum(flt(paid) for paid in rows), 2)


def calculate_totals(doc):
    doc.rate = quarter_rate(doc)
    doc.total_amount = flt(sum(flt(r.amount) for r in doc.get("months") or []), 2)
    doc.paid_amount = paid_for(doc.organization, doc.year, doc.quarter)
    doc.due_amount = max(flt(doc.total_amount - doc.paid_amount, 2), 0)
    doc.payment_deadline = payment_deadline(doc.year, doc.quarter)


class SSCSelfCalculation(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_organization()
        self.check_period()
        self.check_unique()
        self.check_exemption()
        fill_months(self)
        self.check_months()
        calculate_totals(self)

    def before_submit(self):
        self.check_bases()

    def check_organization(self):
        kind = frappe.db.get_value("Organization", self.organization, "legal_entity_kind") if self.organization else None
        if kind != SOLE_PROPRIETOR:
            frappe.throw(_("ЄСВ за себе нараховується лише для ФОП"))

    def check_period(self):
        if cint(self.quarter) not in (1, 2, 3, 4):
            frappe.throw(_("Квартал має бути від 1 до 4"))
        if quarter_months(self.year, self.quarter)[0] > getdate(nowdate()):
            frappe.throw(_("Період не може бути в майбутньому"))
        if quarter_rate(self) <= 0:
            frappe.throw(_("Ставка ЄСВ має бути більшою за нуль"))

    def check_unique(self):
        found = frappe.db.exists("SSC Self Calculation", {
            "organization": self.organization, "year": self.year, "quarter": self.quarter,
            "docstatus": ["<", 2], "name": ["!=", self.name or ""],
        })
        if found:
            frappe.throw(_("Розрахунок за {0} вже існує").format(quarter_label(self.year, self.quarter)))

    def check_exemption(self):
        if self.base_kind != "exempt":
            return
        if getdate(self.exempt_to) < getdate(self.exempt_from):
            frappe.throw(_("Дата «Звільнено по» не може бути раніше за «Звільнено з»"))
        months = quarter_months(self.year, self.quarter)
        first, last = months[0], _month_end(months[-1])
        if getdate(self.exempt_from) < first or getdate(self.exempt_to) > last:
            frappe.throw(_("Дати звільнення мають бути в межах кварталу"))

    def check_months(self):
        expected = quarter_months(self.year, self.quarter)
        if [getdate(r.month) for r in self.months or []] != expected:
            frappe.throw(_("У розрахунку має бути рівно три місяці кварталу"))

    def check_bases(self):
        """On posting: the base of every non-exempt month between the minimum wage and the maximum base."""
        for row in self.months:
            if row.exempt:
                continue
            minimum, maximum = limits(self.organization, getdate(row.month))
            if not minimum <= flt(row.base) <= maximum:
                month = getdate(row.month)
                frappe.throw(_("База ЄСВ у {0} {1} поза допустимими межами: від {2} до {3} грн").format(
                    _(MONTH_NAMES[month.month - 1]), month.year, _money(minimum), _money(maximum)))

    def make_movements(self):
        from beeone_app.tax_reporting.budget_settlement_movements import BUDGET_SETTLEMENT, ssc_rows

        return {BUDGET_SETTLEMENT: ssc_rows(self)}


@frappe.whitelist()
def create_for_quarter(organization, year, quarter, submit=1):
    """The SSC Self Calculation of the quarter: the existing one (not cancelled) or a new one with the base kind of the
    policy («Мінімальний внесок» unless the policy says «Обрана база»). Idempotent: a second call returns the same
    document; with `submit` a draft is posted. Returns the name."""
    from beeone_app.company.policy import default_ssc_base_kind

    year, quarter = cint(year), cint(quarter)
    name = frappe.db.get_value("SSC Self Calculation", {
        "organization": organization, "year": year, "quarter": quarter, "docstatus": ["<", 2],
    }, "name", order_by="creation desc")
    if name:
        doc = frappe.get_doc("SSC Self Calculation", name)
    else:
        last_day = _month_end(quarter_months(year, quarter)[-1])
        kind = default_ssc_base_kind(organization, last_day)
        doc = frappe.get_doc({
            "doctype": "SSC Self Calculation", "organization": organization, "year": year, "quarter": quarter,
            "posting_date": nowdate(), "posting_time": frappe.utils.nowtime(),
            "base_kind": kind if kind == "chosen" else "minimum",
        }).insert()
    if cint(submit) and doc.docstatus == 0:
        doc.submit()
    return doc.name
