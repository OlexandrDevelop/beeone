"""Desktop widgets «Мій ФОП» (T-2887, docs/фоп/режим-фоп.md §6.1): the six widgets of the sole proprietor desktop.

The organization is `default_organization`; every figure is the one of the registers the sections «Доходи», «Податки»
and «Звіти» use (Tax Book Entry as the report «Книга обліку доходів» takes it, `fop_taxes.obligations`,
`limits.get_income_limit`, `reporting_calendar`), nothing is made up: a widget without data is `{"empty": 1}`.
Texts of the interface are written in Ukrainian here (the file uk.csv is not touched).
"""

import frappe
from frappe.utils import add_days, add_months, flt, getdate

from beeone_app.desk_widgets import common

BOOK = "Tax Book Entry"
WARNING_FROM = 80.0  # the share of the limit, %: from it «warning», above DANGER_ABOVE «danger»
DANGER_ABOVE = 95.0
DUE_TOP = 3
RECEIPTS = 10
REPORT_DAYS = 120
QUARTERS = ("I", "II", "III", "IV")
SHORT = {"single_tax": "ЄП", "military_levy": "ВЗ", "ssc_self": "ЄСВ"}
LIMIT_HINT = ("Якщо дохід перевищить ліміт, платник єдиного податку переходить на загальну систему оподаткування "
              "з першого числа наступного кварталу (ПКУ п. 291.4).")
REPORT_STATES = {"not_created": "не готова", "draft": "не готова", "filled": "готова", "checked": "готова",
                 "signed": "готова", "sent": "подана", "accepted": "прийнята", "rejected": "відхилена",
                 "outdated": "не готова", "expired": "термін минув", "active": "діє", "paid": "сплачено"}
ROUTES = {"invoice": "fop-invoice", "income": "fop-income", "bank": "fop-bank", "reports": "fop-reports",
          "taxes": "fop-taxes"}


def organization():
    from beeone_app.company.settings import get_setting

    return get_setting("default_organization") or None


def level(share):
    """`ok` below 80 %, `warning` from 80 % to 95 % inclusive, `danger` above 95 %."""
    if share is None:
        return None
    if share > DANGER_ABOVE:
        return "danger"
    return "warning" if share >= WARNING_FROM else "ok"


def _quarter(day):
    return (day.month - 1) // 3 + 1


def _quarter_start(day):
    return day.replace(month=3 * (_quarter(day) - 1) + 1, day=1)


def _incomes(org, first, last, kinds=("income",)):
    return frappe.get_list(
        "Tax Book Entry", filters={"organization": org, "entry_kind": ["in", list(kinds)],
                                   "entry_date": ["between", [first, last]]},
        fields=["entry_date", "amount"], limit_page_length=0)


def _sum(rows, first, last):
    return flt(sum(flt(r.amount) for r in rows if first <= getdate(r.entry_date) <= last), 2)


def income() -> dict:
    org = organization()
    if not org:
        return {"empty": 1}
    frappe.has_permission(BOOK, "read", throw=True)
    today = common.today()
    q_start = _quarter_start(today)
    q_end = add_days(add_months(q_start, 3), -1)
    prev_start = add_months(q_start, -3)
    prev_end = add_days(q_start, -1)
    year_start, year_end = today.replace(month=1, day=1), today.replace(month=12, day=31)
    rows = _incomes(org, min(prev_start, year_start), year_end)
    quarter, previous, year = _sum(rows, q_start, q_end), _sum(rows, prev_start, prev_end), _sum(rows, year_start, year_end)
    months = [_sum(rows, year_start.replace(month=m), add_days(add_months(year_start.replace(month=m), 1), -1))
              for m in range(1, 13)]
    return {
        "currency": common.currency(), "quarter": quarter, "year": year, "previous": previous,
        "quarter_label": f"{QUARTERS[_quarter(today) - 1]} квартал {today.year}", "year_label": f"{today.year} рік",
        "change": common.percent(quarter - previous, previous), "months": months, "month": today.month,
        "open": {"report": "Income Book", "filters": {"organization": org, "year": str(today.year)}},
    }


def limit() -> dict:
    from beeone_app.finance.report.income_expense_cash_report import limits

    org = organization()
    if not org:
        return {"empty": 1}
    frappe.has_permission(BOOK, "read", throw=True)
    today = common.today()
    cap = limits.get_income_limit(org, today)
    if not cap:
        return {"empty": 1}
    used = _sum(_incomes(org, today.replace(month=1, day=1), today), today.replace(month=1, day=1), today)
    share = limits.limit_share(used, cap)
    return {"currency": common.currency(), "limit": flt(cap, 2), "income": used, "share": share, "level": level(share),
            "left": flt(cap - used, 2), "hint": LIMIT_HINT, "year_label": f"{today.year} рік"}


def due() -> dict:
    from beeone_app.tax_reporting import fop_taxes

    org = organization()
    if not org:
        return {"empty": 1}
    frappe.has_permission("Budget Settlement", "read", throw=True)
    today = common.today()
    rows = [r for r in fop_taxes.obligations(org, today.year, today) if r["due"] > 0]
    if not rows:
        return {"empty": 1}
    rows.sort(key=lambda r: (r["deadline"], r["charge_kind"]))
    items = []
    for row in rows[:DUE_TOP]:
        short = SHORT.get(row["charge_kind"], row["charge_kind"])
        rate = f" {flt(row['rate']):g} %" if row["charge_kind"] != "ssc_self" else ""
        items.append({"label": f"{short}{rate}", "period": row["period_label"], "amount": row["due"],
                      "deadline": str(row["deadline"]), "overdue": int(getdate(row["deadline"]) < today)})
    return {"currency": common.currency(), "items": items, "total": flt(sum(r["due"] for r in rows), 2),
            "route": ROUTES["taxes"]}


def reports() -> dict:
    from beeone_app.tax_reporting.report.reporting_calendar import reporting_calendar

    org = organization()
    if not org:
        return {"empty": 1}
    frappe.has_permission("Regulated Report", "read", throw=True)
    today = common.today()
    data = reporting_calendar.execute({"organizations": [org], "kind": "Reports", "date_from": today,
                                       "date_to": add_days(today, REPORT_DAYS)})[1]
    row = next((r for r in data if isinstance(r, dict) and r.get("deadline")), None)
    if not row:
        return {"empty": 1}
    status = row.get("status") or "not_created"
    return {"title": row.get("item"), "period": row.get("period_label") or "", "deadline": str(row["deadline"]),
            "state": status, "state_label": REPORT_STATES.get(status, status), "route": ROUTES["reports"]}


def actions() -> dict:
    from beeone_app.money.bank_exchange import settings

    org = organization()
    account = frappe.db.get_value("Organization", org, "main_bank_account") if org else None
    items = [{"key": "invoice", "label": "Виставити рахунок", "icon": "cash", "route": ROUTES["invoice"]},
             {"key": "income", "label": "Додати дохід", "icon": "plus", "route": ROUTES["income"]}]
    if not settings.find_rule(account):
        items.append({"key": "bank", "label": "Підключити банк", "icon": "wallet", "route": ROUTES["bank"]})
    items.append({"key": "reports", "label": "Подати декларацію", "icon": "calendar", "route": ROUTES["reports"]})
    return {"items": items}


def receipts() -> dict:
    org = organization()
    if not org:
        return {"empty": 1}
    frappe.has_permission(BOOK, "read", throw=True)
    rows = frappe.get_list(
        "Tax Book Entry", filters={"organization": org, "entry_kind": ["in", ["income", "non_income"]]},
        fields=["name", "entry_date", "amount", "description", "counterparty", "entry_kind"],
        order_by="entry_date desc, creation desc", limit_page_length=RECEIPTS)
    if not rows:
        return {"empty": 1}
    names = common.titles("Counterparty", [r.counterparty for r in rows], field="counterparty_name")
    return {"currency": common.currency(), "items": [
        {"date": str(r.entry_date), "from": names.get(r.counterparty) or r.description or "", "amount": flt(r.amount, 2),
         "income": int(r.entry_kind == "income")} for r in rows]}
