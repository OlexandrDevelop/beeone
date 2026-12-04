# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: the command «Розрахувати утримання» and the recalculation of the following documents (ZAR-065).

Source: docs/зарплата/нарахування-зарплати.md (Підсумки документа; Алгоритми А5–А9; Форми; Скасування і повторне
проведення). `recalc_deductions` rebuilds the tables «Утримання», «Внески» and «Підсумки» of every employee of the
document, in the order of `calc_order` of the kinds; the manual deduction rows are kept.
"""

import json

import frappe
from frappe import _

from beeone_app.payroll.calc.military_levy import calc_military_levy
from beeone_app.payroll.calc.pit import calc_pit, money, recalc_amount
from beeone_app.payroll.calc.other_deductions import planned_deductions
from beeone_app.payroll.calc.ssc import calc_ssc
from beeone_app.payroll.calc.ssc_distribution import distribute_ssc
from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import calc_payroll_accrual_totals

DOCTYPE = "Payroll Accrual"
KIND = "Earning Deduction Kind"
TAX_METHODS = {"pit": calc_pit, "military_levy": calc_military_levy}
PLANNED_METHODS = ("fixed", "percent_of_base")
# the rows of these methods are rebuilt on every calculation; the rows of the method «manual» stay
REPLACED_METHODS = ("pit", "military_levy", *PLANNED_METHODS)
SSC_METHOD = "ssc"


def _steps(doc, employee):
    """Calculation steps of the employee as (calc_order, kind, method, record), by calc_order and then by name."""
    kinds = frappe.get_all(
        KIND,
        filters={"earning_class": ("in", ("deduction", "employer_contribution"))},
        fields=["name", "calc_method", "calc_order", "earning_class"],
        limit_page_length=0,
    )
    methods = {k.name: k for k in kinds}
    from beeone_app.payroll.planned import plan_day, planned_on

    planned_ssc = {r["earning_kind"] for r in planned_on(employee, plan_day(employee, doc.pay_period))
                   if methods.get(r["earning_kind"]) and methods[r["earning_kind"]].calc_method == SSC_METHOD}
    if len(planned_ssc) > 1:
        frappe.throw(_("Only one SSC contribution kind may be planned for an employee"))
    selected_ssc = next(iter(planned_ssc), "ssc")
    steps = [(k.calc_order or 0, k.name, k.calc_method, None) for k in kinds
             if k.calc_method in TAX_METHODS or (k.calc_method == SSC_METHOD and k.name == selected_ssc)]
    for record in planned_deductions(employee, doc.pay_period):
        kind = methods.get(record["earning_kind"])
        if kind:
            steps.append((kind.calc_order or 0, kind.name, kind.calc_method, record))
    return sorted(steps, key=lambda s: (s[0], s[1])), methods


def _planned_row(doc, employee, kind, method, record):
    flt = frappe.utils.flt
    if method == "fixed":
        return {"base_amount": 0, "rate_percent": 0, "amount": money(record["amount"])}
    base_kinds = set(frappe.get_all("Earning Deduction Base", filters={"parent": kind}, pluck="base_kind"))
    base = sum(
        flt(r.get("amount"))
        for r in doc.get("accruals") or []
        if r.get("employee") == employee and r.get("earning_kind") in base_kinds
    )
    rate = flt(record["percent"])
    return {"base_amount": money(base), "rate_percent": rate, "amount": recalc_amount(base, rate)}


def _drop_rows(doc, table, employee, keep):
    doc.set(table, [r for r in doc.get(table) or [] if r.get("employee") != employee or keep(r)])


def recalc_deductions(doc):
    """Rebuild «Утримання», «Внески» and «Підсумки» of every employee of the document; clears `needs_recalc`.

    T-2597: the automatic minimum wage top-up rows of «Нарахування» are rebuilt first, so they are in the tax bases."""
    from beeone_app.payroll.calc.min_wage import rebuild as rebuild_min_wage

    rebuild_min_wage(doc)
    employees = list(dict.fromkeys(r.employee for r in doc.get("accruals") or [] if r.get("employee")))
    # rows of employees who have no accruals any more are dropped too
    for table in ("deductions", "contributions"):
        doc.set(table, [r for r in doc.get(table) or [] if r.get("employee") in employees])
    for employee in employees:
        steps, methods = _steps(doc, employee)
        selected_ssc = {kind for _order, kind, method, _record in steps if method == SSC_METHOD}
        _drop_rows(doc, "contributions", employee,
                   lambda r: not methods.get(r.earning_kind) or methods[r.earning_kind].calc_method != SSC_METHOD
                   or r.earning_kind in selected_ssc)
        _drop_rows(
            doc,
            "deductions",
            employee,
            lambda r: not methods.get(r.earning_kind) or methods[r.earning_kind].calc_method not in REPLACED_METHODS,
        )
        for _order, kind, method, record in steps:
            if method == SSC_METHOD:
                _calc_contribution(doc, employee, kind)
                continue
            values = TAX_METHODS[method](doc, employee) if method in TAX_METHODS else _planned_row(doc, employee, kind, method, record)
            if not values or not values["amount"]:
                continue  # zero rows are not created
            doc.append("deductions", {"employee": employee, "earning_kind": kind, **{k: values[k] for k in ("base_amount", "rate_percent", "amount")}})
    from beeone_app.payroll.writs import rebuild

    rebuild(doc)
    doc.needs_recalc = 0
    calc_payroll_accrual_totals(doc)
    return doc


def _calc_contribution(doc, employee, kind):
    values = calc_ssc(doc, employee, kind)
    if not values or not values["amount"]:
        _drop_rows(doc, "contributions", employee, lambda r: r.earning_kind != kind)
        return
    distribute_ssc(doc, employee, values["amount"], values["base_amount"], kind)


def following_documents(doc):
    """Posted documents of the same month and organization, later by date and time, with a common employee."""
    employees = {r.employee for r in doc.get("accruals") or [] if r.get("employee")}
    if not employees:
        return []
    later = frappe.get_all(
        DOCTYPE,
        filters={"docstatus": 1, "organization": doc.organization, "pay_period": doc.pay_period, "name": ("!=", doc.name)},
        fields=["name", "posting_date", "posting_time"],
        limit_page_length=0,
    )
    mine = (str(doc.posting_date), str(doc.posting_time or ""), doc.name)
    later = [d for d in later if (str(d.posting_date), str(d.posting_time or ""), d.name) > mine]
    result = []
    for item in sorted(later, key=lambda d: (str(d.posting_date), str(d.posting_time or ""), d.name)):
        common = frappe.db.exists("Payroll Accrual Item", {"parent": item.name, "parenttype": DOCTYPE, "employee": ("in", list(employees))})
        if common:
            result.append(item.name)
    return result


def following_message(names):
    return _("Наступні документи місяця потребують перерахунку: {0}").format(", ".join(names))


@frappe.whitelist()
def recalc(doc):
    """Command «Розрахувати утримання» of the form: returns the rebuilt tables, nothing is saved."""
    doc = json.loads(doc) if isinstance(doc, str) else doc
    doc = frappe.get_doc(doc)
    doc.check_permission("write")
    recalc_deductions(doc)
    return {table: [r.as_dict() for r in doc.get(table)] for table in ("accruals", "deductions", "contributions", "employee_totals")} | {
        "total_accrued": doc.total_accrued,
        "total_withheld": doc.total_withheld,
        "total_net": doc.total_net,
        "total_ssc": doc.total_ssc,
    }


@frappe.whitelist()
def recalc_following(name, execute=0):
    """Command «Перерахувати наступні» of a posted document.

    Without `execute` it only warns with the list of the following documents; with it, each of them is recalculated
    and reposted in chronological order, so the cumulative totals of the month follow each other."""
    doc = frappe.get_doc(DOCTYPE, name)
    if doc.docstatus != 1:
        frappe.throw(_("Команда доступна лише в проведеному документі"), frappe.ValidationError)
    doc.check_permission("write")
    names = following_documents(doc)
    if not frappe.utils.cint(execute):
        if names:
            frappe.msgprint(following_message(names), indicator="orange")
        return names
    for following in names:
        item = frappe.get_doc(DOCTYPE, following)
        item.flags.skip_following_notice = True
        item.save()  # a posted document is edited in place: the save recalculates it and reposts the movements
    return names
