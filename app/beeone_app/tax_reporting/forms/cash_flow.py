# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ф3 «Звіт про рух грошових коштів (за прямим методом)» (НП(С)БО 1, 1С: РегламентированныйОтчетДвижениеДенежныхСредств).

Every entry of the period between a cash account (30, 31, 33) and another account is a flow; the line is chosen by the
cash flow item of the entry when it has the Form 3 line of the direction (T-3037: the advances of the customers, the
payment for fixed assets or the loans are settled through the same accounts 36/63/68 as the debts, so the account cannot
tell them); without the item or its line — by the corresponding account (the first matching prefix of RECEIPTS /
PAYMENTS). The taxes paid are split by the tax kind of the debit of 64 (income_tax or 6413 → 3116, VAT or 6412 → 3117). The transfers between the cash accounts are not flows; the exchange differences of the cash (Дт 3х Кт 714,
Дт 945 Кт 3х) are line 3410. Thousands of hryvnias, the payments positive (in the form they are in brackets).

The VAT refunded by the budget (a receipt against 64 of the tax kind VAT) is in 3005 and in its «у тому числі» line 3006. The
interest received (732) is classified by the accounting policy of the organization — the activity of the cash flow item
of the receipt (T-2833): «операційна» → 3035 «відсотки за залишками коштів на поточних рахунках»; any other, or no item →
3215 «інвестиційна» (the default).
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.tax_reporting.forms import common as c

CASH = ("30", "31", "33")
OPERATING, INVESTING, FINANCING, TOTAL = "Ф3-I", "Ф3-II", "Ф3-III", "Ф3-Р"  # view.SECTION_TITLES
# (prefix of the corresponding account, line) — the first match wins
RECEIPTS = [("714", "3410"), ("36", "3000"), ("70", "3000"), ("71", "3095"), ("681", "3020"), ("371", "3025"),
            ("64", "3005"), ("48", "3010"), ("14", "3200"), ("35", "3200"), ("10", "3205"), ("11", "3205"),
            ("12", "3205"), ("373", "3215"), ("732", "3215"), ("731", "3220"), ("40", "3300"), ("42", "3300"),
            ("46", "3300"), ("50", "3305"), ("60", "3305"), ("52", "3305")]
PAYMENTS = [("945", "3410"), ("63", "3100"), ("20", "3100"), ("28", "3100"), ("66", "3105"), ("65", "3110"),
            ("64", "3115"), ("371", "3135"), ("681", "3140"), ("14", "3255"), ("35", "3255"), ("15", "3260"),
            ("10", "3260"), ("11", "3260"), ("12", "3260"), ("50", "3345"), ("60", "3345"), ("52", "3345"),
            ("671", "3350"), ("684", "3355"), ("951", "3355"), ("53", "3360"), ("672", "3370")]
LINES = [
    (OPERATING, "3000", "Надходження від реалізації продукції (товарів, робіт, послуг)"),
    (OPERATING, "3005", "Повернення податків і зборів"),
    (OPERATING, "3006", "у т. ч. податку на додану вартість"),
    (OPERATING, "3010", "Цільового фінансування"),
    (OPERATING, "3020", "Надходження авансів від покупців і замовників"),
    (OPERATING, "3025", "Надходження від повернення авансів"),
    (OPERATING, "3035", "Надходження від відсотків за залишками коштів на поточних рахунках"),
    (OPERATING, "3095", "Інші надходження"),
    (OPERATING, "3100", "Витрачання на оплату товарів (робіт, послуг)"),
    (OPERATING, "3105", "Витрачання на оплату праці"),
    (OPERATING, "3110", "Витрачання на оплату відрахувань на соціальні заходи"),
    (OPERATING, "3115", "Витрачання на оплату зобов'язань з податків і зборів"),
    (OPERATING, "3116", "у т. ч. зобов'язань з податку на прибуток"),
    (OPERATING, "3117", "у т. ч. зобов'язань з податку на додану вартість"),
    (OPERATING, "3118", "у т. ч. зобов'язань з інших податків і зборів"),
    (OPERATING, "3135", "Витрачання на оплату авансів"),
    (OPERATING, "3140", "Витрачання на оплату повернення авансів"),
    (OPERATING, "3190", "Інші витрачання"),
    (OPERATING, "3195", "Чистий рух коштів від операційної діяльності"),
    (INVESTING, "3200", "Надходження від реалізації фінансових інвестицій"),
    (INVESTING, "3205", "Надходження від реалізації необоротних активів"),
    (INVESTING, "3215", "Надходження від отриманих відсотків"),
    (INVESTING, "3220", "Надходження від отриманих дивідендів"),
    (INVESTING, "3255", "Витрачання на придбання фінансових інвестицій"),
    (INVESTING, "3260", "Витрачання на придбання необоротних активів"),
    (INVESTING, "3295", "Чистий рух коштів від інвестиційної діяльності"),
    (FINANCING, "3300", "Надходження від власного капіталу"),
    (FINANCING, "3305", "Отримання позик"),
    (FINANCING, "3345", "Витрачання на погашення позик"),
    (FINANCING, "3350", "Витрачання на сплату дивідендів"),
    (FINANCING, "3355", "Витрачання на сплату відсотків"),
    (FINANCING, "3360", "Витрачання на сплату заборгованості з фінансової оренди"),
    (FINANCING, "3370", "Витрачання на виплати неконтрольованим часткам"),
    (FINANCING, "3395", "Чистий рух коштів від фінансової діяльності"),
    (TOTAL, "3400", "Чистий рух грошових коштів за звітний період"),
    (TOTAL, "3405", "Залишок коштів на початок року"),
    (TOTAL, "3410", "Вплив зміни валютних курсів на залишок коштів"),
    (TOTAL, "3415", "Залишок коштів на кінець року"),
]
OUTFLOWS = {"3100", "3105", "3110", "3115", "3135", "3140", "3190", "3255", "3260", "3345", "3350", "3355", "3360", "3370"}


def _is_cash(account):
    return (account or "")[:2] in CASH


def _line(account, rules, default):
    for prefix, code in rules:
        if (account or "").startswith(prefix):
            return code
    return default


def _tax_line(row):
    """3116 / 3117 / 3118 by the tax kind of the debit of 64 (the stored kind is the code: income_tax, vat) or its subaccount
    (6413 — the profit tax, 6412 — VAT; the chart of the accounts, Інструкція №291)."""
    for n in (1, 2, 3):
        if row.get(f"subconto_dr_kind_{n}") == "tax_kind":
            code = (row.get(f"subconto_dr_{n}") or "").lower()
            if code == "income_tax" or "profit" in code or "прибут" in code:
                return "3116"
            if code == "vat" or "пдв" in code:
                return "3117"
    account = row.account_dr or ""
    if account.startswith("6413"):
        return "3116"
    return "3117" if account.startswith("6412") else "3118"


def item_line(row, receipt, cache):
    """The Form 3 line of the cash flow item of the entry for the direction, or "" (the item is on the cash side first)."""
    sides = ("dr", "cr") if receipt else ("cr", "dr")
    for side in sides:
        for n in (1, 2, 3):
            if row.get(f"subconto_{side}_kind_{n}") == "cash_flow_item" and row.get(f"subconto_{side}_{n}"):
                item = row.get(f"subconto_{side}_{n}")
                if item not in cache:
                    cache[item] = frappe.db.get_value(
                        "Cash Flow Item", item, ["form3_receipt_line", "form3_payment_line"], as_dict=True) or {}
                line = cache[item].get("form3_receipt_line" if receipt else "form3_payment_line")
                if line:
                    return line
    return ""


def _is_vat_refund(row):
    """A receipt against 64 of the tax kind VAT (the credit of 64: the kind, or the VAT subaccount 6412)."""
    for n in (1, 2, 3):
        if row.get(f"subconto_cr_kind_{n}") == "tax_kind":
            code = (row.get(f"subconto_cr_{n}") or "").lower()
            if code == "vat" or "пдв" in code:
                return True
    return (row.account_cr or "").startswith("6412")


def interest_line(row):
    """3035 when the cash flow item of the interest received (732) is an operating one, else 3215 (the investing default)."""
    for n in (1, 2, 3):
        if row.get(f"subconto_dr_kind_{n}") == "cash_flow_item" and row.get(f"subconto_dr_{n}"):
            activity = frappe.db.get_value("Cash Flow Item", row.get(f"subconto_dr_{n}"), "cash_flow_activity")
            return "3035" if activity == "operating" else "3215"
    return "3215"


def flows(organization, date_from, date_to) -> dict:
    """{line: hryvnias} of the period."""
    out = {}
    items = {}
    rows = frappe.db.sql(
        """select account_dr, account_cr, amount, subconto_dr_kind_1, subconto_dr_1, subconto_dr_kind_2, subconto_dr_2,
                  subconto_dr_kind_3, subconto_dr_3, subconto_cr_kind_1, subconto_cr_1, subconto_cr_kind_2, subconto_cr_2,
                  subconto_cr_kind_3, subconto_cr_3
           from `tabLedger Entry` where organization = %s and posting_date between %s and %s
             and (left(account_dr, 2) in %s or left(account_cr, 2) in %s)""",
        (organization, getdate(date_from), getdate(date_to), CASH, CASH), as_dict=True)
    for r in rows:
        dr_cash, cr_cash = _is_cash(r.account_dr), _is_cash(r.account_cr)
        if dr_cash and cr_cash:
            continue
        amount = c.flt(r.amount)
        if dr_cash:
            code = _line(r.account_cr, RECEIPTS, "3095")
            if code != "3410":  # the exchange differences are not a flow of an item
                code = item_line(r, True, items) or code
            if code == "3215" and (r.account_cr or "").startswith("732") and not item_line(r, True, items):
                code = interest_line(r)
            elif code == "3005" and _is_vat_refund(r):
                out["3006"] = out.get("3006", 0) + amount
        else:
            code = _line(r.account_dr, PAYMENTS, "3190")
            if code != "3410":
                code = item_line(r, False, items) or code
            if code == "3410":
                amount = -amount
            if code == "3115":
                out[_tax_line(r)] = out.get(_tax_line(r), 0) + amount
        out[code] = out.get(code, 0) + amount
    return out


def compute(organization, date_from, date_to) -> dict:
    v = {k: c.thousands(x) for k, x in flows(organization, date_from, date_to).items()}
    get = lambda *codes: sum(v.get(k, 0) for k in codes)  # noqa: E731
    v["3195"] = get("3000", "3005", "3010", "3020", "3025", "3035", "3095") - get("3100", "3105", "3110", "3115", "3135", "3140", "3190")
    v["3295"] = get("3200", "3205", "3215", "3220") - get("3255", "3260")
    v["3395"] = get("3300", "3305") - get("3345", "3350", "3355", "3360", "3370")
    v["3400"] = get("3195", "3295", "3395")
    v["3405"] = c.thousands(c.balance(organization, CASH, add_days(getdate(date_from), -1)))
    v["3415"] = c.thousands(c.balance(organization, CASH, date_to))
    v.setdefault("3410", 0)
    return v


def execute(filters=None):
    f = frappe._dict(filters or {})
    v = compute(f.organization, f.date_from, f.date_to)
    data = [c.line(code, title, v.get(code, 0), section) for section, code, title in LINES]
    return c.COLUMNS, data


def run_controls(filters):
    f = frappe._dict(filters or {})
    v = compute(f.organization, f.date_from, f.date_to)
    diff = v["3405"] + v["3400"] + v["3410"] - v["3415"]
    # the rounding of every line to thousands may leave 1–2 thousand
    return [c.check("Ф3-1", "Залишок на кінець = на початок + чистий рух + вплив курсів (3415 = 3405 + 3400 + 3410)",
                    abs(diff) <= 2, f"Різниця {diff} тис. грн: є рух коштів з невідомим рахунком або курсова різниця",
                    warning=True)]
