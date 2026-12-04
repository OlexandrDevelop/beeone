"""T-2589: auditable payroll history and vacation openings, on a dev copy only.

Contract: docs/зарплата/міграція-утп.md. No schema changes, no recalculation
of imported money, and no replacement of an accountant's opening balances.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

import frappe
from frappe.utils import add_months, getdate

from beeone_app.migration.utp.base import Context, date, enum, num
from beeone_app.migration.utp import payroll
from beeone_app.payroll import absences, employee_history

CUTOVER = "2026-11-19"
CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value or 0)).quantize(CENT, ROUND_HALF_UP)


def earned_days(working):
    """24 days per complete employment year, proportion of its actual length.

    A gap starts a new employment spell. Transfers do not reset the anniversary.
    """
    if not working:
        return Decimal(0)
    total = Decimal(0)
    days = sorted(working)
    start = previous = days[0]
    for day in days[1:] + [days[-1] + timedelta(days=2)]:
        if day != previous + timedelta(days=1):
            end = previous + timedelta(days=1)
            year = start
            while year < end:
                following = getdate(add_months(year, 12))
                total += Decimal(24) * Decimal((min(end, following) - year).days) / Decimal((following - year).days)
                year = following
            start = day
        previous = day
    return total.quantize(CENT, ROUND_HALF_UP)


def correct_compensation(ctx):
    """Repair only mapped compensation rows created by T-2543's old kind mapping.

    Preserve names, amounts, references, ledger entries and all unrelated rows.
    Conflicting source/target rows fail the transaction rather than being guessed.
    """
    changed = []
    for r in ctx.pkg.records(payroll.VACATION):
        if enum(r.get("ВидДокументаОтпуск")) != "КомпенсацияОтпуска":
            continue
        name = ctx.ref(r["Ссылка"], "Payroll Accrual")
        if not name:
            continue
        source = sum((money(x.get("Результат")) for x in r.get("Начисления") or []), Decimal(0))
        rows = frappe.get_all("Payroll Accrual Item", filters={"parent": name, "parenttype": "Payroll Accrual"},
                              fields=["name", "employee", "earning_kind", "amount", "qty"])
        expected_rows = sorted((ctx.ref(x.get("Сотрудник"), "Employee"), money(x.get("Результат")), money(x.get("ОплаченоДнейЧасов")))
                               for x in r.get("Начисления") or [] if money(x.get("Результат")))
        actual_rows = sorted((x.employee, money(x.amount), money(x.qty)) for x in rows)
        if expected_rows != actual_rows:
            raise ValueError(f"compensation employee/quantity conflict: {name}")
        if any(x.earning_kind not in ("vacation_pay", "vacation_comp") for x in rows) or sum((money(x.amount) for x in rows), Decimal(0)) != source:
            raise ValueError(f"compensation source/target conflict: {name}")
        for row in rows:
            if row.earning_kind == "vacation_pay":
                frappe.db.set_value("Payroll Accrual Item", row.name, "earning_kind", "vacation_comp", update_modified=False)
                changed.append(row.name)
        frappe.db.sql("""update `tabPayroll Register` set earning_kind = 'vacation_comp'
            where registrar_type = 'Payroll Accrual' and registrar = %s and earning_kind = 'vacation_pay'""", name)
    return changed


def sync_accrual_dates(ctx, src, r):
    """1C register period may differ from the document date (November compensation).

    Keep the original document date and amounts. A single source movement moment
    is required; ambiguous periods need a row-level mapping and are rejected.
    """
    name = ctx.ref(r["Ссылка"], "Payroll Accrual")
    moves = src.employees.get(r["Ссылка"]["ref"], [])
    if not name or not moves:
        return 0
    moments = {x["Период"] for x in moves}
    if len(moments) != 1:
        raise ValueError(f"multiple source movement periods: {name}")
    moment = next(iter(moments))
    changed = 0
    for doctype in ("Payroll Register", "Payroll Settlements"):
        for row in frappe.get_all(doctype, filters={"registrar_type": "Payroll Accrual", "registrar": name},
                                  fields=["name", "posting_date", "posting_time"]):
            from frappe.utils import get_time

            if str(row.posting_date) != date(moment) or get_time(row.posting_time) != get_time(moment[11:19]):
                frappe.db.set_value(doctype, row.name, {"posting_date": date(moment), "posting_time": moment[11:19]}, update_modified=False)
                changed += 1
    return changed


def opening_balances(ctx, cutover=CUTOVER):
    cutoff = getdate(cutover) - timedelta(days=1)
    rows = []
    employees = set()
    for r in ctx.pkg.records("Справочник.СотрудникиОрганизаций"):
        emp = ctx.ref(r["Ссылка"], "Employee")
        if emp:
            employees.add(emp)
    for emp in sorted(employees):
        current = frappe.db.get_value("Employee", emp, ["vacation_opening_date", "vacation_opening_days"], as_dict=True)
        if current.vacation_opening_date or current.vacation_opening_days:
            rows.append({"employee": emp, "status": "preserved"})
            continue
        history = employee_history.history(emp)
        if not history:
            raise ValueError(f"missing personnel history: {emp}")
        first = min(getdate(r.period) for r in history)
        working = absences.employment_days(emp, first, cutoff)
        earned = earned_days(working)
        used = set()
        for r in absences._posted("Vacation", emp, first, cutoff):
            if r.vacation_kind in ("annual_main", "annual_additional"):
                used.update(absences.days_between(max(first, getdate(r.date_from)), min(cutoff, getdate(r.date_to))))
        # Compensation source is the posted imported accrual, not a recalculated dismissal.
        compensated = frappe.db.sql("""select coalesce(sum(i.qty), 0) from `tabPayroll Accrual Item` i
            join `tabPayroll Accrual` a on a.name = i.parent and i.parenttype = 'Payroll Accrual'
            where a.docstatus = 1 and i.employee = %s and i.earning_kind = 'vacation_comp'
            and a.posting_date <= %s""", (emp, cutoff))[0][0]
        balance = earned - len(used) - money(compensated)
        frappe.db.set_value("Employee", emp, {"vacation_opening_date": cutover, "vacation_opening_days": float(balance)}, update_modified=False)
        rows.append({"employee": emp, "status": "created", "earned": float(earned), "used": len(used),
                     "compensated": float(compensated), "balance": float(balance)})
    return rows


def reconcile(ctx, cutover=CUTOVER):
    cutoff = str(getdate(cutover) - timedelta(days=1))
    hr = []
    for kind in payroll.HR_KINDS:
        for r in ctx.pkg.records(kind):
            if r.get("ПометкаУдаления") or date(r["Дата"]) > cutoff:
                continue
            name = ctx.ref(r["Ссылка"], "Hire Transfer Dismissal")
            expected = sorted((ctx.ref(x.get("Сотрудник"), "Employee"), date(x.get("ДатаПриема") or x.get("ДатаНачала") or x.get("ДатаУвольнения")) or date(r["Дата"]))
                              for x in r.get("РаботникиОрганизации") or [])
            actual = []
            valid = False
            if name and frappe.db.exists("Hire Transfer Dismissal", name):
                doc = frappe.get_doc("Hire Transfer Dismissal", name)
                actual = sorted((x.employee, str(x.effective_date)) for x in doc.employees)
                valid = str(doc.posting_date) == date(r["Дата"]) and doc.docstatus == int(bool(r.get("Проведен"))) and actual == expected
            hr.append({"source": r["Ссылка"]["ref"], "target": name, "match": valid})

    monthly = defaultdict(lambda: [Decimal(0), Decimal(0)])
    balances = defaultdict(lambda: [Decimal(0), Decimal(0)])
    missing = []
    for r in ctx.pkg.records(payroll.R_EMPLOYEES):
        if not r.get("Активность", True) or date(r["Период"]) > cutoff:
            continue
        org, emp = ctx.ref(r.get("Организация"), "Organization"), ctx.ref(r.get("Сотрудник"), "Employee")
        if not org or not emp:
            missing.append(r["Регистратор"]["ref"])
            continue
        amount = money(r.get("СуммаВзаиморасчетов"))
        receipt = enum(r.get("ВидДвижения")) in ("Receipt", "Приход")
        balances[(org, emp)][0] += amount if receipt else -amount
        if receipt:
            monthly[(org, r["Период"][:7])][0] += amount
    orgs = sorted({key[0] for key in balances})
    if orgs:
        for org, month, amount in frappe.db.sql("""select organization, to_char(pay_period, 'YYYY-MM'), sum(amount)
            from `tabPayroll Register` where record_kind = 'accrued' and posting_date <= %s and organization in %s group by 1, 2""", (cutoff, orgs)):
            monthly[(org, month)][1] += money(amount)
        for org, emp, amount in frappe.db.sql("""select organization, employee, sum(amount) from `tabPayroll Settlements`
            where posting_date <= %s and organization in %s group by 1, 2""", (cutoff, orgs)):
            balances[(org, emp)][1] += money(amount)
    averages, controls = [], []
    for r in ctx.pkg.records("РегистрРасчета.РасчетСреднегоЗаработка"):
        org, emp = ctx.ref(r.get("Организация"), "Organization"), ctx.ref(r.get("Сотрудник"), "Employee")
        month = getdate(date(r["БазовыйПериодНачало"]))
        amount, found = absences._month_earnings(org, emp, month, False)
        working = absences.employment_days(emp, month, getdate(date(r["БазовыйПериодКонец"]))) if emp else set()
        days = len(working - absences.unpaid_days(emp, month, getdate(date(r["БазовыйПериодКонец"])))) if emp else 0
        reason = None
        if days != num(r.get("КалендарныеДни")):
            reason = "Source calendar days differ from calendar employment days (Order 100 p.7); no source unpaid absence supports excluding the extra day"
        controls.append({"source": r["Регистратор"]["ref"], "row": r["НомерСтроки"], "month": str(month),
                         "source_amount": num(r.get("Результат")), "target_amount": float(amount), "source_days": num(r.get("КалендарныеДни")),
                         "target_days": days, "reason": reason, "match": found and money(amount) == money(r.get("Результат")) and days == num(r.get("КалендарныеДни"))})
    for r in ctx.pkg.records(payroll.VACATION):
        org, emp = ctx.ref(r.get("Организация"), "Organization"), ctx.ref(r.get("Сотрудник"), "Employee")
        stub = frappe._dict(organization=org, employee=emp, date_from=date(r["Дата"]), earnings=[])
        rows = absences.earnings_rows(stub) if emp else []
        total = sum((x["counted"] for x in rows), Decimal(0))
        days = sum(x["days"] for x in rows)
        average = money(total / days) if days else Decimal(0)
        source = money(r.get("СуммаСредней"))
        averages.append({"source": r["Ссылка"]["ref"], "date": date(r["Дата"]), "source_average": float(source),
                         "target_average": float(average), "earnings": float(total), "days": days,
                         "reason": None if source == average else "Source calculation uses reduced calendar days; see control rows. Order 100 p.7 divides by actual calendar days, without inventing unpaid absences",
                         "match": source == average})
    def pairs(values, fields):
        return [{**dict(zip(fields, key)), "source": float(v[0]), "target": float(v[1]), "match": money(v[0]) == money(v[1])} for key, v in sorted(values.items())]
    return {"cutoff": cutoff, "hr": hr, "monthly": pairs(monthly, ("organization", "month")),
            "settlements": pairs(balances, ("organization", "employee")), "controls": controls, "averages": averages, "missing_refs": missing}


def run(path="/tmp/t2589-utp-dump", dry=True, cutover=CUTOVER):
    """Repair data kinds, initialize openings, then report; default is rollback."""
    ctx = Context(path)
    dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
    try:
        corrected = correct_compensation(ctx)
        src = payroll.Source(ctx)
        dates = 0
        for kind in (payroll.ACCRUAL, payroll.VACATION):
            for r in ctx.pkg.records(kind):
                dates += sync_accrual_dates(ctx, src, r)
        report = reconcile(ctx, cutover)
        report["corrected_items"] = corrected
        report["corrected_register_dates"] = dates
        report["openings"] = opening_balances(ctx, cutover)
        if dry:
            frappe.db.rollback()
        else:
            frappe.db.commit()
        return report
    except Exception:
        frappe.db.rollback()
        raise
