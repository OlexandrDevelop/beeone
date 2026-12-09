# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Зарплата» — the workplace of the payroll of a month (user 2026-11-24: «зручніше і крутіше ніж в 1С»).

One screen a month: the year as a strip of months with their state, the whole month of the organization (every accrual
document of it, the payments, the debt), «Розрахувати зарплату» — the accrual of the month filled by the planned
earnings, the taxes and the ЄСВ counted, in one click — the checks that need a look before posting (no salary plan,
hired / dismissed in the month, a jump against the previous month, below the minimum wage, no РНОКПП / IBAN), the
explanation of every number of an employee, «Провести і створити відомості» (by the payout method) and the budget
dates. docs/зарплата/робоче-місце-зарплата.md
"""

import calendar
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, get_last_day, getdate

ACCRUAL = "Payroll Accrual"
STATEMENT = "Payroll Statement"
MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")
JUMP = 0.25  # a change of the accrued amount against the previous month that is worth a look


def _period(value):
    return get_first_day(getdate(value))


def _check():
    frappe.has_permission(ACCRUAL, "read", throw=True)


def _tax_code(kind):
    cache = _cache("hf_payroll_tax_codes")
    if kind not in cache:
        tax = frappe.db.get_value("Earning Deduction Kind", kind, "tax") if kind else None
        cache[kind] = frappe.db.get_value("Tax Kind", tax, "code") if tax else None
    return cache[kind]


def _cache(name):
    found = getattr(frappe.local, name, None)
    if found is None:
        found = {}
        setattr(frappe.local, name, found)
    return found


def _paid_debt_all(organization, period):
    """{employee: (paid, debt)} of the month in one query."""
    return {r[0]: (flt(r[1], 2), flt(r[2], 2)) for r in frappe.db.sql(
        """select employee, coalesce(-sum(case when direction = 'expense' then amount else 0 end), 0), coalesce(sum(amount), 0)
           from `tabPayroll Settlements` where organization = %s and pay_period = %s group by employee""",
        (organization, _period(period)))}


def _docs(organization, period):
    return frappe.get_all(ACCRUAL, filters={"organization": organization, "pay_period": _period(period), "docstatus": ["<", 2]},
                          fields=["name", "docstatus", "monthly_run", "posting_date", "total_accrued", "total_net",
                                  "total_withheld", "total_ssc", "needs_recalc"], order_by="posting_date, creation")


def _main(organization, period):
    for d in _docs(organization, period):
        if d.monthly_run:
            return d
    return None


@frappe.whitelist()
def defaults():
    from beeone_app.company.settings import get_setting

    organization = get_setting("default_organization") or (frappe.get_list("Organization", pluck="name", limit=1) or [None])[0]
    return {"organization": organization, "period": str(get_first_day(getdate()))}


@frappe.whitelist()
def year(organization, year):
    """The 12 months of the year: accrued, to pay, paid, the debt and the state."""
    _check()
    year = cint(year)
    out = []
    for month in range(1, 13):
        period = date(year, month, 1)
        docs = _docs(organization, period)
        accrued = sum(flt(d.total_accrued) for d in docs if d.docstatus == 1)
        net = sum(flt(d.total_net) for d in docs if d.docstatus == 1)
        paid, debt = _paid_debt(organization, period)
        if not docs:
            state = "none"
        elif any(d.docstatus == 0 for d in docs):
            state = "draft"
        elif debt > 0.01:
            state = "posted"
        else:
            state = "paid"
        out.append({"period": str(period), "label": MONTHS[month - 1], "accrued": accrued, "net": net, "paid": paid,
                    "debt": debt, "state": state, "docs": len(docs)})
    return out


def _paid_debt(organization, period, employee=None):
    cond, values = "", {"organization": organization, "period": _period(period)}
    if employee:
        cond, values["employee"] = " and employee = %(employee)s", employee
    paid, balance = frappe.db.sql(
        f"""select coalesce(-sum(case when direction = 'expense' then amount else 0 end), 0), coalesce(sum(amount), 0)
            from `tabPayroll Settlements` where organization = %(organization)s and pay_period = %(period)s{cond}""",
        values)[0]
    return flt(paid, 2), flt(balance, 2)


def _by_employee(names):
    """{employee: {accrued, pit, military_levy, other_withheld, ssc, net, rows[]}} of the documents."""
    out = {}

    def get(employee):
        return out.setdefault(employee, {"accrued": 0.0, "pit": 0.0, "military_levy": 0.0, "other_withheld": 0.0,
                                         "ssc": 0.0, "rows": []})

    if not names:
        return out
    for r in frappe.get_all("Payroll Accrual Item", filters={"parent": ["in", names], "parenttype": ACCRUAL},
                            fields=["parent", "employee", "earning_kind", "qty", "rate", "amount", "date_from", "date_to"],
                            limit_page_length=0):
        e = get(r.employee)
        e["accrued"] += flt(r.amount)
        e["rows"].append(frappe._dict({"kind": "accrual", **r}))
    for r in frappe.get_all("Payroll Accrual Deduction", filters={"parent": ["in", names], "parenttype": ACCRUAL},
                            fields=["parent", "employee", "earning_kind", "base_amount", "rate_percent", "amount"],
                            limit_page_length=0):
        e = get(r.employee)
        code = _tax_code(r.earning_kind)
        key = "pit" if code == "pit" else "military_levy" if code == "military_levy" else "other_withheld"
        e[key] += flt(r.amount)
        e["rows"].append(frappe._dict({"kind": "deduction", **r}))
    for r in frappe.get_all("Payroll Accrual Contribution", filters={"parent": ["in", names], "parenttype": ACCRUAL},
                            fields=["parent", "employee", "earning_kind", "base_amount", "rate_percent", "amount"],
                            limit_page_length=0):
        e = get(r.employee)
        e["ssc"] += flt(r.amount)
        e["rows"].append(frappe._dict({"kind": "contribution", **r}))
    for e in out.values():
        e["net"] = flt(e["accrued"] - e["pit"] - e["military_levy"] - e["other_withheld"], 2)
    return out


def _events(employee, period):
    """«прийнято 10.11» / «звільнено 28.11» of the month by the employee history."""
    start, end = _period(period), get_last_day(period)
    out = []
    previous = None
    for h in frappe.get_all("Employee History", filters={"employee": employee, "period": ["<=", end]},
                            fields=["period", "is_working"], order_by="period asc, creation asc", limit_page_length=0):
        day = getdate(h.period)
        if day >= start and previous is not None and bool(h.is_working) != previous:
            out.append(("прийнято" if h.is_working else "звільнено") + " " + day.strftime("%d.%m"))
        elif day >= start and previous is None and h.is_working:
            out.append("прийнято " + day.strftime("%d.%m"))
        previous = bool(h.is_working)
    return out


def _minimum_wage(organization, period):
    from beeone_app.company.tax_parameters import tax_parameter

    return flt(tax_parameter("min_wage", organization, get_last_day(period)) or 0)


@frappe.whitelist()
def month(organization, period):
    """Everything of the month: the documents, the employees with their numbers and checks, the totals, the dates."""
    _check()
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import working_employees

    period = _period(period)
    docs = _docs(organization, period)
    main = next((d for d in docs if d.monthly_run), None)
    posted = [d.name for d in docs if d.docstatus == 1]
    current = _by_employee([d.name for d in docs])
    before = _by_employee([d.name for d in _docs(organization, add_months(period, -1)) if d.docstatus == 1])
    team = set(working_employees(frappe._dict(organization=organization, pay_period=period))) | set(current)
    min_wage = _minimum_wage(organization, period)
    money_of = _paid_debt_all(organization, period)
    rows, checks = [], []
    for employee in sorted(team, key=lambda e: frappe.db.get_value("Employee", e, "title") or e):
        info = frappe.db.get_value("Employee", employee, ["title", "position", "payout_method", "iban", "individual",
                                                          "employment_type"], as_dict=True) or frappe._dict()
        tin = frappe.db.get_value("Individual", info.individual, "tax_id") if info.individual else None
        now, prev = current.get(employee) or {}, before.get(employee) or {}
        paid, debt = money_of.get(employee, (0.0, 0.0))
        flags = []
        events = _events(employee, period)
        flags += [{"level": "info", "text": e} for e in events]
        if not now:
            flags.append({"level": "warn", "text": "не нараховано"})
        if now and prev.get("accrued") and abs(flt(now["accrued"]) - flt(prev["accrued"])) > JUMP * flt(prev["accrued"]):
            change = (flt(now["accrued"]) / flt(prev["accrued"]) - 1) * 100
            flags.append({"level": "warn", "text": f"{change:+.0f} % до минулого місяця"})
        if now and not events and min_wage and info.employment_type in (None, "", "main") and 0 < flt(now["accrued"]) < min_wage:
            flags.append({"level": "warn", "text": f"менше мінімальної зарплати ({min_wage:,.0f} грн)".replace(",", " ")})
        if not tin:
            flags.append({"level": "err", "text": "немає РНОКПП"})
        if info.payout_method == "card" and not info.iban:
            flags.append({"level": "err", "text": "немає IBAN для виплати на картку"})
        position = frappe.db.get_value("Position", info.position, "title") if info.position else ""
        rows.append({"employee": employee, "title": info.title or employee, "position": position,
                     "payout_method": info.payout_method, "accrued": flt(now.get("accrued")), "pit": flt(now.get("pit")),
                     "military_levy": flt(now.get("military_levy")), "other_withheld": flt(now.get("other_withheld")),
                     "ssc": flt(now.get("ssc")), "net": flt(now.get("net")), "paid": paid, "debt": debt,
                     "prev_accrued": flt(prev.get("accrued")), "flags": flags})
        for f in flags:
            if f["level"] != "info":
                checks.append({"employee": employee, "title": info.title or employee, **f})
    totals = {k: flt(sum(r[k] for r in rows), 2) for k in ("accrued", "pit", "military_levy", "other_withheld", "ssc", "net",
                                                             "paid", "debt")}
    totals["cost"] = flt(totals["accrued"] + totals["ssc"], 2)
    totals["prev_accrued"] = flt(sum(r["prev_accrued"] for r in rows), 2)
    statements = frappe.get_all(STATEMENT, filters={"organization": organization, "pay_period": period,
                                                    "statement_kind": ["!=", "contributions"],
                                                    "payroll_advance": ["is", "not set"]},
                                fields=["name", "state", "payout_method", "total_amount", "paid_amount"], order_by="creation")
    foreign = [d for d in docs if not d.monthly_run and d.docstatus == 1]
    done = _accrued_elsewhere(organization, period)
    open_team = [e for e in team if e not in done]
    return {
        "period": str(period), "label": f"{MONTHS[period.month - 1]} {period.year}",
        "docs": docs, "main": main, "statements": statements, "rows": rows, "checks": checks, "totals": totals,
        "can_calculate": bool(main) or bool(open_team),
        "blocked": _("Місяць нараховано документами {0} — перерахунок у цих документах").format(
            ", ".join(d.name for d in foreign)) if foreign and not main and not open_team else "",
        "elsewhere": sorted(done),
        "posted": bool(main and main.docstatus == 1),
        "dates": _dates(period),
        "min_wage": min_wage,
        "advance": _advance_info(organization, period),
    }


def _dates(period):
    """The budget dates of the month: ПДФО and ВЗ with the payout; ЄСВ by the 20th of the next month; the 4ДФ / Д1 —
    40 days after the quarter."""
    following = add_months(period, 1)
    quarter_end = date(period.year, ((period.month - 1) // 3 + 1) * 3, 1)
    report = get_last_day(quarter_end)
    return [
        {"what": "ПДФО і військовий збір", "when": "у день виплати зарплати"},
        {"what": "ЄСВ", "when": date(following.year, following.month, 20).strftime("%d.%m.%Y")},
        {"what": "Податковий розрахунок (4ДФ, Д1) за квартал",
         "when": frappe.utils.add_days(report, 40).strftime("%d.%m.%Y")},
    ]


@frappe.whitelist()
def employee(organization, period, employee):
    """Every number of the employee in the month explained: the accruals by kind with the way they are counted, the
    taxes from their base and rate, the ЄСВ, the payments, and the last six months."""
    _check()
    from beeone_app.payroll.calc.salary import calc_salary

    period = _period(period)
    data = _by_employee([d.name for d in _docs(organization, period)]).get(employee) or {"rows": []}
    lines = []
    for r in data["rows"]:
        kind = frappe.db.get_value("Earning Deduction Kind", r.earning_kind, ["title", "calc_method"], as_dict=True) \
            or frappe._dict(title=r.earning_kind)
        how = ""
        if r["kind"] == "accrual":
            if not flt(r.rate) and not flt(r.qty):
                how = _("сума документа {0}").format(r.parent)
            elif kind.calc_method == "salary":
                s = calc_salary(employee, r.rate, period, organization, r.get("date_from"), r.get("date_to"))
                source = "за табелем" if frappe.db.exists("Timesheet", {"organization": organization, "period_month": period,
                                                                         "docstatus": 1}) else "за графіком роботи"
                how = (f"оклад {_money(r.rate)} × {s['worked']:g} год / {s['norm']:g} год норми ({source})"
                       if s["norm"] else f"оклад {_money(r.rate)}")
                if r.get("date_from"):
                    how += f" за {frappe.utils.formatdate(r.date_from)}–{frappe.utils.formatdate(r.date_to)}"
            elif kind.calc_method == "hourly":
                how = f"{flt(r.qty):g} год × {_money(r.rate)}"
            elif kind.calc_method == "fixed":
                how = "фіксована сума"
            elif r.rate:
                how = f"{flt(r.rate):g} % × {_money(r.qty)}" if kind.calc_method and "percent" in kind.calc_method else \
                    f"{flt(r.qty):g} × {_money(r.rate)}"
        else:
            how = f"{_money(r.base_amount)} × {flt(r.rate_percent):g} %"
        lines.append({"kind": r["kind"], "title": kind.title or r.earning_kind, "how": how, "amount": flt(r.amount),
                      "document": r.parent})
    history = []
    for k in range(5, -1, -1):
        p = add_months(period, -k)
        d = _by_employee([x.name for x in _docs(organization, p) if x.docstatus == 1]).get(employee) or {}
        history.append({"label": f"{MONTHS[p.month - 1][:3]} {p.year % 100:02d}", "accrued": flt(d.get("accrued")),
                        "net": flt(d.get("net"))})
    paid, debt = _paid_debt(organization, period, employee)
    return {"lines": lines, "history": history, "paid": paid, "debt": debt,
            "title": frappe.db.get_value("Employee", employee, "title")}


def _posting_date(period):
    """The date of the accrual of the month: today within the month, its last day for a past one, its first day when
    counted in advance."""
    return max(_period(period), min(get_last_day(period), getdate()))


def _money(value):
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def _accrued_elsewhere(organization, period):
    """The employees whose month is accrued by a posted document that is not the month's run (an accrual of 1С, a
    final settlement on dismissal): their salary is there, the run does not count it twice."""
    names = [d.name for d in _docs(organization, period) if d.docstatus == 1 and not d.monthly_run]
    if not names:
        return set()
    salary = set(frappe.get_all("Earning Deduction Kind", filters={"calc_method": "salary"}, pluck="name"))
    return {r.employee for r in frappe.get_all("Payroll Accrual Item", filters={"parent": ["in", names], "parenttype": ACCRUAL},
                                               fields=["employee", "earning_kind"], limit_page_length=0)
            if r.earning_kind in salary}


@frappe.whitelist()
def calculate(organization, period):
    """«Розрахувати зарплату»: the accrual of the month (made once, marked as the month's) filled by the planned earnings
    of everyone who worked in the month, the taxes and the ЄСВ counted, saved as a draft. A posted one is unposted
    first (its movements go away) and counted again."""
    frappe.has_permission(ACCRUAL, "create", throw=True)
    from beeone_app.payroll.accrual_calc import recalc_deductions
    from beeone_app.payroll.accrual_fill import fill_accruals

    period = _period(period)
    info = month(organization, period)
    if not info["can_calculate"]:
        frappe.throw(info["blocked"])
    main = info["main"]
    if main and main.docstatus == 1:
        old = frappe.get_doc(ACCRUAL, main.name)
        # the posting is undone and the same document is counted again (no cancelled copy, as in 1C)
        old.cancel()
        doc = frappe.get_doc(ACCRUAL, main.name)
    elif main:
        doc = frappe.get_doc(ACCRUAL, main.name)
    else:
        doc = frappe.new_doc(ACCRUAL)
        doc.organization = organization
        doc.pay_period = period
        doc.posting_date = _posting_date(period)
        doc.posting_time = "23:00:00" if get_last_day(period) < getdate() else frappe.utils.nowtime()
        doc.comment = _("Розрахунок місяця (робоче місце «Зарплата»)")
    doc.monthly_run = 1
    warnings = fill_accruals(doc) or []
    done = _accrued_elsewhere(organization, period)
    if done:
        doc.set("accruals", [r for r in doc.get("accruals") or [] if r.employee not in done])
        warnings = [w for w in warnings if not any(frappe.db.get_value("Employee", e, "title") in w for e in done)]
    if not doc.get("accruals"):
        frappe.throw(_("Немає кого розраховувати: працівників місяця вже нараховано іншими документами"))
    recalc_deductions(doc)
    doc.save()
    return {"name": doc.name, "warnings": warnings}


@frappe.whitelist()
def post(organization, period):
    """«Провести і створити відомості»: the accrual of the month posted (counted again when it waits for it) and a draft
    payment statement for every payout method of its employees (card / cash), filled by the net pay."""
    frappe.has_permission(ACCRUAL, "submit", throw=True)
    from beeone_app.payroll.accrual_calc import recalc_deductions
    from beeone_app.payroll.doctype.payroll_statement.payroll_statement import make_statement_from_accrual

    period = _period(period)
    main = _main(organization, period)
    if not main:
        frappe.throw(_("Спершу розрахуйте зарплату місяця"))
    doc = frappe.get_doc(ACCRUAL, main.name)
    if doc.docstatus == 0:
        doc.posting_date = _posting_date(period)
        if doc.needs_recalc:
            recalc_deductions(doc)
            doc.save()
        doc.submit()
    made = []
    existing = {s.payout_method for s in frappe.get_all(STATEMENT, filters={"payroll_accrual": doc.name}, fields=["payout_method"])}
    methods = {}
    for row in doc.get("employee_totals") or []:
        if flt(row.net_pay) > 0:
            methods.setdefault(frappe.db.get_value("Employee", row.employee, "payout_method") or "card", []).append(row.employee)
    for method, employees in methods.items():
        if method in existing:
            continue
        statement = make_statement_from_accrual(doc.name)
        statement.payout_method = method
        statement.set("employees", [r for r in statement.get("employees") or [] if r.employee in employees])
        for idx, r in enumerate(statement.employees, 1):
            r.idx = idx
        statement.total_amount = flt(sum(flt(r.amount) for r in statement.employees), 2)
        if statement.employees:
            statement.insert()
            made.append(statement.name)
    return {"accrual": doc.name, "statements": made}


ADVANCE = "Payroll Advance"


@frappe.whitelist()
def advance(organization, period):
    """«Розрахувати аванс»: the advance of the first half of the month (up to the 15th) for everyone who worked in it —
    the draft of the month is counted again (a posted one with no paid statements is unposted and counted again), posted,
    and draft payment statements are made by payout method. The salary of the month is then accrued by «Розрахувати
    зарплату» in full: the paid advance lowers the debt, it is not accrued twice."""
    frappe.has_permission(ADVANCE, "create", throw=True)
    from beeone_app.payroll.doctype.payroll_advance.payroll_advance import make_statements

    period = _period(period)
    name = frappe.db.get_value(ADVANCE, {"organization": organization, "pay_period": period, "docstatus": ["<", 2]},
                               "name", order_by="docstatus desc, creation desc")
    doc = frappe.get_doc(ADVANCE, name) if name else None
    if doc and doc.docstatus == 1:
        statements = frappe.get_all(STATEMENT, filters={"payroll_advance": doc.name}, fields=["name", "state"])
        if any(s.state != "draft" for s in statements):
            frappe.throw(_("Відомість авансу вже затверджена або виплачена: розрахунок не змінюється"))
        for s in statements:
            frappe.delete_doc(STATEMENT, s.name)
        doc.cancel()
        doc = frappe.get_doc(ADVANCE, name)
    if not doc:
        doc = frappe.new_doc(ADVANCE)
        doc.organization = organization
        doc.pay_period = period
        doc.posting_date = min(max(getdate(), period.replace(day=15)), get_last_day(period))
        doc.posting_time = frappe.utils.nowtime()
        doc.comment = _("Аванс місяця (робоче місце «Зарплата»)")
    doc.fill()
    if not doc.employees:
        frappe.throw(_("Немає кому нараховувати аванс: ніхто не працював у першій половині місяця або немає окладів"))
    doc.save()
    doc.submit()
    return {"name": doc.name, "total": doc.total_net, "statements": make_statements(doc.name)}


def _advance_info(organization, period):
    row = frappe.db.get_value(ADVANCE, {"organization": organization, "pay_period": period, "docstatus": 1},
                              ["name", "total_net"], as_dict=True)
    if not row:
        return None
    statements = frappe.get_all(STATEMENT, filters={"payroll_advance": row.name}, fields=["name", "state", "total_amount"])
    return {"name": row.name, "total": flt(row.total_net), "statements": statements}
