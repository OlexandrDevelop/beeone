"""ZVT-030 Budget Settlements Report.

Source of truth: docs/звітність/звіт-розрахунки-з-бюджетом.md. An organization with the ledger reads 641/642/651
by the subconto «Податки і збори» of the register «Ledger Entry»; an organization without it (FOP) reads the register
«Розрахунки з бюджетом» (Budget Settlement). A positive balance is a debt, a negative one an overpayment.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.ledger.policy import ledger_enabled_on
from beeone_app.ledger.report import structure

REPORT = "Budget Settlements Report"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")
TAX_ACCOUNTS = ("641", "642", "651")
PAYMENT_ACCOUNTS = ("30", "31")
# Tax Kind code -> budget_charge_kind of the register (the contribution is named differently)
CHARGE_KIND_BY_TAX = {"ssc": "ssc_self"}
TAX_BY_CHARGE_KIND = {v: k for k, v in CHARGE_KIND_BY_TAX.items()}
AMOUNTS = ("opening", "accrued", "paid", "other", "closing")

TOTAL_LABEL = "Total for the organization"
DATE_ORDER = "Period From must not be after Period To"


def get_report_structure(filters=None):
    """The tab «Структура»: tax → tax period (the period when «By Period» is set, as by default); the resources are
    the debt at the start over the one at the end and the movements (accrued, paid, other) one under another."""
    by_period = (filters or {}).get("by_period") in (1, "1", True)
    return structure.declare(
        [("tax", "Tax"), ("tax_period", "Tax Period")],
        ["tax", "tax_period"] if by_period else ["tax"],
        [
            ("debt", "Debt", (("opening", "Opening Debt"), ("closing", "Closing Debt"))),
            ("movement", "Movement", (("accrued", "Accrued"), ("paid", "Paid"), ("other", "Other Write-offs"))),
        ],
    )


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    given = filters.get("by_period") in (1, "1", True)
    apply_defaults(filters)
    validate_filters(filters)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    # the levels the user chose; «By Period» set in the parameters stays
    levels = None if given else structure.chosen_levels(report, settings)
    if levels:
        filters.by_period = int("tax_period" in levels)
    data = get_data(filters)
    if levels and data:
        data = [*_regroup(data[:-1], levels), data[-1]]
    return structure.stack(get_columns(filters), data, report, settings)


def _regroup(rows, levels):
    """The rows of the taxes under the levels the user chose (the total of the organization stays last)."""
    dimensions = {
        "tax": (lambda row: row["tax"], lambda row: row["tax"]),
        "tax_period": (lambda row: row.get("tax_period") or "", lambda row: row.get("tax_period"), lambda row: str(row.get("tax_period") or "")),
    }
    return structure.regroup(rows, levels, dimensions, dict.fromkeys(AMOUNTS, "sum"))


def check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def apply_defaults(filters):
    today = getdate(nowdate())
    if not filters.get("date_from"):
        filters.date_from = today.replace(month=1, day=1)
    if not filters.get("date_to"):
        filters.date_to = today
    if not filters.get("organization"):
        filters.organization = frappe.defaults.get_user_default("Organization")
    filters.by_period = 1 if filters.get("by_period") in (1, "1", True) else 0


def validate_filters(filters):
    if not filters.organization:
        frappe.throw(_("Organization is required"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(DATE_ORDER))


def get_columns(filters=None):
    filters = filters or {}
    columns = [
        {"fieldname": "tax", "label": _("Tax"), "fieldtype": "Link", "options": "Tax Kind", "width": 220},
    ]
    if filters.get("by_period"):
        columns.append({"fieldname": "tax_period", "label": _("Tax Period"), "fieldtype": "Date", "width": 110})
    labels = (("opening", "Opening Debt"), ("accrued", "Accrued"), ("paid", "Paid"),
              ("other", "Other Write-offs"), ("closing", "Closing Debt"))
    columns += [
        {"fieldname": name, "label": _(label), "fieldtype": "Currency", "precision": "2", "width": 140}
        for name, label in labels
    ]
    return columns


def get_data(filters):
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    if ledger_enabled_on(filters.organization, date_to):
        rows = ledger_rows(filters, date_from, date_to)
    else:
        rows = register_rows(filters, date_from, date_to)
    deadlines = overdue_deadlines(filters, date_to)
    data = []
    for key in sorted(rows, key=lambda k: (k[0], str(k[1] or ""))):
        row = rows[key]
        row["tax"], row["tax_period"] = key
        if not filters.by_period:
            row.pop("tax_period")
        finish(row)
        if not any(row[name] for name in AMOUNTS):
            continue
        deadline = deadlines.get(key if filters.by_period else (key[0], None))
        row["overdue"] = 1 if flt(row["closing"], 2) > 0 and deadline and deadline < date_to else 0
        data.append(row)
    if data:
        data.append(total_row(data))
    return data


def new_row():
    return {name: 0.0 for name in AMOUNTS}


def finish(row):
    for name in ("opening", "accrued", "paid", "other"):
        row[name] = flt(row[name], 2)
    row["closing"] = flt(row["opening"] + row["accrued"] - row["paid"] - row["other"], 2)


def total_row(data):
    total = {"tax": _(TOTAL_LABEL), "bold": 1, "overdue": 0}
    for name in AMOUNTS:
        total[name] = flt(sum(row[name] for row in data), 2)
    return total


def tax_account_condition(column):
    return "(" + " or ".join(f"{column} like '{code}%%'" for code in TAX_ACCOUNTS) + ")"


def ledger_rows(filters, date_from, date_to):
    """641/642/651 by the first subconto (Tax Kind): opening, credit turnover, debit turnover split by the correspondent."""
    organization = filters.organization
    rows = {}
    tax = filters.get("tax")
    tax_dr = "and subconto_dr_1 = %(tax)s" if tax else ""
    tax_cr = "and subconto_cr_1 = %(tax)s" if tax else ""
    values = {"organization": organization, "tax": tax, "date_from": date_from, "date_to": date_to}

    def add(rows_, tax_kind, name, amount):
        rows.setdefault((tax_kind or "", None), new_row())[name] += flt(amount)

    for tax_kind, amount in frappe.db.sql(
        f"""select subconto_cr_1, sum(amount) from "tabLedger Entry"
        where organization = %(organization)s and posting_date < %(date_from)s
        and {tax_account_condition('account_cr')} {tax_cr} group by subconto_cr_1""", values):
        add(rows, tax_kind, "opening", amount)
    for tax_kind, amount in frappe.db.sql(
        f"""select subconto_dr_1, sum(amount) from "tabLedger Entry"
        where organization = %(organization)s and posting_date < %(date_from)s
        and {tax_account_condition('account_dr')} {tax_dr} group by subconto_dr_1""", values):
        add(rows, tax_kind, "opening", -flt(amount))
    for tax_kind, amount in frappe.db.sql(
        f"""select subconto_cr_1, sum(amount) from "tabLedger Entry"
        where organization = %(organization)s and posting_date between %(date_from)s and %(date_to)s
        and {tax_account_condition('account_cr')} {tax_cr} group by subconto_cr_1""", values):
        add(rows, tax_kind, "accrued", amount)
    for tax_kind, account_cr, amount in frappe.db.sql(
        f"""select subconto_dr_1, account_cr, sum(amount) from "tabLedger Entry"
        where organization = %(organization)s and posting_date between %(date_from)s and %(date_to)s
        and {tax_account_condition('account_dr')} {tax_dr} group by subconto_dr_1, account_cr""", values):
        paid = any(str(account_cr or "").startswith(code) for code in PAYMENT_ACCOUNTS)
        add(rows, tax_kind, "paid" if paid else "other", amount)
    return rows


def register_rows(filters, date_from, date_to):
    """Register «Розрахунки з бюджетом»: both resources are receipts; the opening is the balance accrued − paid."""
    rows = {}
    conditions = ["organization = %(organization)s", "posting_date <= %(date_to)s"]
    values = {"organization": filters.organization, "date_to": date_to, "date_from": date_from}
    if filters.get("tax"):
        values["charge_kind"] = CHARGE_KIND_BY_TAX.get(filters.tax, filters.tax)
        conditions.append("charge_kind = %(charge_kind)s")
    for charge_kind, tax_period, opening, accrued, paid in frappe.db.sql(
        f"""select charge_kind, tax_period,
        sum(case when posting_date < %(date_from)s then accrued - paid else 0 end),
        sum(case when posting_date >= %(date_from)s then accrued else 0 end),
        sum(case when posting_date >= %(date_from)s then paid else 0 end)
        from "tabBudget Settlement" where {' and '.join(conditions)} group by charge_kind, tax_period""",
        values):
        tax = TAX_BY_CHARGE_KIND.get(charge_kind, charge_kind)
        key = (tax, tax_period if filters.by_period else None)
        row = rows.setdefault(key, new_row())
        row["opening"] += flt(opening)
        row["accrued"] += flt(accrued)
        row["paid"] += flt(paid)
    return rows


def overdue_deadlines(filters, date_to):
    """Earliest payment deadline of the accruals per tax (and period) from the register; a deadline passed marks the debt."""
    values = {"organization": filters.organization, "date_to": date_to}
    result = {}
    for charge_kind, tax_period, deadline in frappe.db.sql(
        """select charge_kind, tax_period, min(payment_deadline) from "tabBudget Settlement"
        where organization = %(organization)s and posting_date <= %(date_to)s and accrued > 0
        and payment_deadline is not null group by charge_kind, tax_period""", values):
        tax = TAX_BY_CHARGE_KIND.get(charge_kind, charge_kind)
        for key in ((tax, tax_period), (tax, None)):
            if key not in result or deadline < result[key]:
                result[key] = deadline
    return result


def drilldown(filters, tax, tax_period=None):
    """Target of the amount: the ledger account card (ledger) or the register rows (FOP)."""
    filters = frappe._dict(filters or {})
    date_to = getdate(filters.date_to or nowdate())
    if ledger_enabled_on(filters.organization, date_to):
        account = frappe.db.get_value("Tax Kind", tax, "account")
        return {"report": "Ledger Account Card", "filters": {
            "organization": filters.organization, "account": account,
            "date_from": filters.date_from, "date_to": filters.date_to}}
    return {"doctype": "Budget Settlement", "filters": {
        "organization": filters.organization, "charge_kind": CHARGE_KIND_BY_TAX.get(tax, tax)}}
