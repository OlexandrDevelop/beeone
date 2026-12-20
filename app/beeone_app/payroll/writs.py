"""Executive deductions. Contract: docs/зарплата/виконавчі-документи.md."""

from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate

KIND = "writ_deduction"
WRIT = "Writ of Execution"
CENT = Decimal("0.01")
# T-3041: the severance pay is not a base of the deductions: ЗУ «Про виконавче провадження», ст. 73 (the list of the incomes
# the recovery does not touch)
WRIT_EXCLUDED = ("severance_pay",)


def lock(organization):
    frappe.db.sql(
        'select name from "tabWrit of Execution" where organization=%s order by name for update',
        (organization,),
    )


def d(value):
    return Decimal(str(value or 0))


def money(value):
    return d(value).quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(base, claims, already=0):
    """Claims: name, amount, priority, received_date, cap (20/50/70). Amounts are remaining claims."""
    base = max(d(base), d(0))
    cap = max((c["cap"] for c in claims), default=20)
    if len(claims) > 1:
        cap = max(cap, 50)
    budget = max(d(0), money(base * d(cap) / 100) - d(already))
    result = {c["name"]: d(0) for c in claims}
    groups = {}
    for claim in claims:
        key = (
            claim["priority"],
            str(claim["received_date"]) if claim["priority"] == 3 else "",
        )
        groups.setdefault(key, []).append(claim)
    for key in sorted(groups):
        rows = groups[key]
        amounts = {
            c["name"]: max(
                d(0),
                min(d(c["amount"]), money(base * d(c["cap"]) / 100) - d(c.get("paid"))),
            )
            for c in rows
        }
        total = sum(amounts.values(), d(0))
        take = min(total, budget)
        if not total or not take:
            continue
        exact = {name: take * amount / total for name, amount in amounts.items()}
        shares = {
            name: value.quantize(CENT, rounding=ROUND_DOWN)
            for name, value in exact.items()
        }
        cents = int((take - sum(shares.values())) / CENT)
        for name in sorted(exact, key=lambda n: (-(exact[n] - shares[n]), n))[:cents]:
            shares[name] += CENT
        result.update(shares)
        budget -= take
    return result


def posted_rows(organization, employee=None, exclude=None):
    return frappe.db.sql(
        """select r.writ_of_execution, r.amount, p.pay_period, p.name
        from `tabPayroll Accrual Deduction` r join `tabPayroll Accrual` p on p.name=r.parent
        where p.docstatus=1 and p.organization=%(org)s
        and (%(employee)s is null or r.employee=%(employee)s)
        and (%(exclude)s is null or p.name!=%(exclude)s)
        and coalesce(r.writ_of_execution, '')!=''""",
        {"org": organization, "employee": employee, "exclude": exclude},
        as_dict=True,
    )


def remaining(writ, until=None, exclude=None):
    if not writ.total_debt:
        return None
    paid = sum(
        (
            d(r.amount)
            for r in posted_rows(writ.organization, writ.employee, exclude)
            if r.writ_of_execution == writ.name
            and (not until or getdate(r.pay_period) <= getdate(until))
        ),
        d(0),
    )
    return max(d(0), money(d(writ.total_debt) - paid))


def excluded_net(doc, employee, first, prior_rows):
    """Net (after PIT and military levy at the rates of the month) of the accruals that are no base of the deductions."""
    from beeone_app.payroll.rates import rate_for_month

    gross = d(prior_rows) + sum((d(r.amount) for r in doc.accruals if r.employee == employee and r.earning_kind in WRIT_EXCLUDED), d(0))
    if not gross:
        return d(0)
    percent = sum((d(rate_for_month(kind, first.year, first.month)["rate"]) for kind in ("pit", "military_levy")), d(0))
    return money(gross - gross * percent / 100)


def calculate(doc, employee):
    first, last = get_first_day(doc.pay_period), get_last_day(doc.pay_period)
    writs = frappe.get_all(
        WRIT,
        filters={
            "organization": doc.organization,
            "employee": employee,
            "date_from": ["<=", last],
            "deletion_mark": 0,
        },
        fields=["*"],
        order_by="name",
        limit_page_length=0,
    )
    writs = [w for w in writs if not w.date_to or getdate(w.date_to) >= first]
    if not writs:
        return []
    # Include the whole posted month, excluding this document (reposting is idempotent).
    prior = frappe.db.sql(
        """select coalesce(sum(a.amount),0) from `tabPayroll Accrual Item` a
        join `tabPayroll Accrual` p on p.name=a.parent where p.docstatus=1 and p.organization=%s
        and p.pay_period=%s and p.name!=%s and a.employee=%s""",
        (doc.organization, first, doc.name or "", employee),
    )[0][0]
    prior_excluded = frappe.db.sql(
        """select coalesce(sum(a.amount),0) from `tabPayroll Accrual Item` a
        join `tabPayroll Accrual` p on p.name=a.parent where p.docstatus=1 and p.organization=%s
        and p.pay_period=%s and p.name!=%s and a.employee=%s and a.earning_kind in %s""",
        (doc.organization, first, doc.name or "", employee, WRIT_EXCLUDED),
    )[0][0]
    taxes = frappe.db.sql(
        """select coalesce(sum(r.amount),0) from `tabPayroll Accrual Deduction` r
        join `tabPayroll Accrual` p on p.name=r.parent join `tabEarning Deduction Kind` k on k.name=r.earning_kind
        where p.docstatus=1 and p.organization=%s and p.pay_period=%s and p.name!=%s
        and r.employee=%s and k.calc_method in ('pit','military_levy')""",
        (doc.organization, first, doc.name or "", employee),
    )[0][0]
    base = max(
        d(0),
        money(
            d(prior)
            + sum((d(r.amount) for r in doc.accruals if r.employee == employee), d(0))
            - d(taxes)
            - excluded_net(doc, employee, first, prior_excluded)
            - sum(
                (
                    d(r.amount)
                    for r in doc.deductions
                    if r.employee == employee
                    and r.earning_kind in ("pit", "military_levy")
                ),
                d(0),
            )
        ),
    )
    history = posted_rows(doc.organization, employee, doc.name)
    claims = []
    for writ in writs:
        paid = sum(
            (
                d(r.amount)
                for r in history
                if r.writ_of_execution == writ.name and getdate(r.pay_period) == first
            ),
            d(0),
        )
        wanted = (
            money(base * d(writ.rate_percent) / 100)
            if writ.writ_kind == "alimony_percent"
            else money(writ.monthly_amount)
        )
        amount = max(d(0), wanted - paid)
        balance = remaining(writ, exclude=doc.name)
        if balance is not None:
            amount = min(amount, balance)
        cap = 20 if writ.writ_kind == "other" else (70 if writ.minor_child else 50)
        claims.append(
            {
                "name": writ.name,
                "amount": amount,
                "priority": writ.priority,
                "received_date": writ.received_date,
                "cap": cap,
                "paid": paid,
            }
        )
    already = sum(
        (d(r.amount) for r in history if getdate(r.pay_period) == first), d(0)
    )
    allocated = allocate(base, claims, already)
    return [
        {
            "employee": employee,
            "earning_kind": KIND,
            "writ_of_execution": w.name,
            "payee": w.payee,
            "base_amount": base,
            "amount": allocated[w.name],
        }
        for w in writs
        if allocated[w.name]
    ]


def rebuild(doc):
    doc.set(
        "deductions",
        [
            r
            for r in doc.deductions
            if r.earning_kind != KIND and not r.get("writ_of_execution")
        ],
    )
    for employee in sorted({r.employee for r in doc.accruals if r.employee}):
        for values in calculate(doc, employee):
            doc.append("deductions", values)


def validate_rows(doc):
    expected = {}
    for employee in {r.employee for r in doc.accruals if r.employee}:
        for row in calculate(doc, employee):
            expected[(employee, row["writ_of_execution"])] = (
                money(row["amount"]),
                row["payee"],
            )
    actual = {}
    for row in doc.deductions:
        if row.earning_kind == KIND or row.get("writ_of_execution"):
            key = (row.employee, row.get("writ_of_execution"))
            if key in actual or row.earning_kind != KIND:
                frappe.throw(_("Невірні утримання за виконавчими документами"))
            actual[key] = (money(row.amount), row.get("payee"))
    if actual != expected:
        frappe.throw(_("Перерахуйте утримання за виконавчими документами"))
