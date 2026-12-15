# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Податки» режиму ФОП (docs/фоп/режим-фоп.md §6.4, макет 4-podatky.png): суми з поясненням, квитанція з
реквізитами і QR НБУ, реквізити казначейства, «Позначити сплаченим» (T-2894).

Суми беруться з `fop_taxes.obligations`, пояснення — з `fop_taxes.explain`; нічого не зберігається, крім реквізитів
одержувача (Counterparty і Bank Account) та проведеного платежу.
"""

from __future__ import annotations

from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from beeone_app.tax_reporting import fop_taxes

ROLES = {"Бухгалтер", "Керівник", "Адміністратор"}
# the budget kind of a row of fop_taxes -> the code of the Tax Kind
TAX_CODES = {"single_tax": "single_tax", "military_levy": "military_levy", "ssc_self": "ssc"}
TREASURY_MFO = "899998"  # the Treasury single account: UA..899998..
NEAR_DAYS = 7
STATES = {"paid": "сплачено", "due": "до сплати", "soon": "скоро строк", "overdue": "прострочено"}


def check_access(user=None):
    user = user or frappe.session.user
    if user != "Administrator" and not ROLES.intersection(frappe.get_roles(user)):
        frappe.throw(_("Недостатньо прав для сторінки «Податки»"), frappe.PermissionError)


def _organization(organization=None):
    from beeone_app.company.fop_mode import _organization as resolve

    org = resolve(organization)
    if not org:
        frappe.throw(_("Вкажіть організацію"))
    return org


def _period(value):
    return getdate(value)


def _tax_kind(charge_kind):
    code = TAX_CODES.get(charge_kind)
    if not code:
        frappe.throw(_("Невідомий вид податку: {0}").format(charge_kind))
    tax = frappe.db.get_value("Tax Kind", {"code": code})
    if not tax:
        frappe.throw(_("Не знайдено вид податку з кодом {0}").format(code))
    return tax


def _find_row(organization, charge_kind, tax_period):
    period = _period(tax_period)
    for row in fop_taxes.obligations(organization, period.year, on=date(period.year, 12, 31)):
        if row["charge_kind"] == charge_kind and getdate(row["tax_period"]) == period:
            return row
    frappe.throw(_("Немає нарахування {0} за період {1}").format(fop_taxes.LABELS.get(charge_kind, charge_kind),
                                                                   period.strftime("%d.%m.%Y")))


def _state(row, today):
    if row["due"] <= 0:
        return "paid"
    deadline = getdate(row["deadline"])
    if deadline < today:
        return "overdue"
    return "soon" if deadline <= getdate(add_days(today, NEAR_DAYS)) else "due"


def taxes(organization=None, year=None, on=None) -> dict:
    """Rows of the table of the page: the single tax, the military levy and the ESV by periods, with the explanation."""
    check_access()
    org = _organization(organization)
    today = getdate(nowdate())
    year = cint(year) or today.year
    rows = []
    for row in fop_taxes.obligations(org, year, on=on):
        state = _state(row, today)
        rows.append({
            "charge_kind": row["charge_kind"], "tax_period": row["tax_period"], "period_label": row["period_label"],
            "label": fop_taxes.LABELS[row["charge_kind"]], "rate": row["rate"], "amount": row["amount"],
            "paid": row["paid"], "due": row["due"], "deadline": row["deadline"], "state": state,
            "state_label": STATES[state], "explain": fop_taxes.explain(row),
        })
    rows.sort(key=lambda r: (getdate(r["tax_period"]), list(fop_taxes.LABELS).index(r["charge_kind"])), reverse=True)
    return {
        "organization": org, "year": year, "rows": rows,
        "totals": {"amount": flt(sum(r["amount"] for r in rows), 2), "paid": flt(sum(r["paid"] for r in rows), 2),
                   "due": flt(sum(r["due"] for r in rows), 2)},
        "history": history(org, year, {(r["charge_kind"], getdate(r["tax_period"])): r["period_label"] for r in rows}),
    }


FIRST_YEARS = 5  # «Перевірка заборгованості» looks back at most this many years


def _first_year(org):
    first = frappe.get_all("Tax Book Entry", filters={"organization": org}, pluck="entry_date", order_by="entry_date asc", limit=1)
    return getdate(first[0]).year if first else None


def debt_check(organization=None, on=None) -> dict:
    """«Перевірка заборгованості» by the register of BeeOne, free and without a КЕП: by years and taxes, what was charged,
    paid, what is overdue (the debt), still to pay before the deadline, and overpaid. Penalties are not counted here —
    the cabinet of the ДПС (a КЕП) is the source of them."""
    check_access()
    org = _organization(organization)
    today = getdate(on or nowdate())
    start = max(_first_year(org) or today.year, today.year - FIRST_YEARS + 1)
    years = []
    for year in range(today.year, start - 1, -1):
        taxes_ = {}
        for row in fop_taxes.obligations(org, year, on=today):
            t = taxes_.setdefault(row["charge_kind"], {"charge_kind": row["charge_kind"], "label": fop_taxes.LABELS[row["charge_kind"]],
                                                      "amount": 0.0, "paid": 0.0, "debt": 0.0, "to_pay": 0.0, "overpaid": 0.0,
                                                      "overdue_since": None})
            t["amount"] += flt(row["amount"])
            t["paid"] += flt(row["paid"])
            if flt(row["due"]) > 0:
                if getdate(row["deadline"]) < today:
                    t["debt"] += flt(row["due"])
                    since = str(row["deadline"])
                    t["overdue_since"] = min(t["overdue_since"] or since, since)
                else:
                    t["to_pay"] += flt(row["due"])
            t["overpaid"] += max(flt(row["paid"]) - flt(row["amount"]), 0)
        rows = [{**t, **{k: flt(t[k], 2) for k in ("amount", "paid", "debt", "to_pay", "overpaid")}} for t in taxes_.values()]
        years.append({"year": year, "taxes": rows, "debt": flt(sum(r["debt"] for r in rows), 2),
                      "to_pay": flt(sum(r["to_pay"] for r in rows), 2), "overpaid": flt(sum(r["overpaid"] for r in rows), 2)})
    return {"organization": org, "on": str(today), "years": years,
            "debt": flt(sum(y["debt"] for y in years), 2), "overpaid": flt(sum(y["overpaid"] for y in years), 2)}


def history(organization, year, labels=None) -> list[dict]:
    """The payments of taxes posted in the year: «Bank Payment» of the kind tax_payment; `labels` name the periods."""
    check_access()
    labels = labels or {}
    year = cint(year)
    payments = frappe.get_all("Bank Payment", filters={
        "organization": organization, "operation_kind": "tax_payment", "docstatus": 1,
        "posting_date": ["between", [date(year, 1, 1), date(year, 12, 31)]],
    }, fields=["name", "posting_date"], order_by="posting_date desc, creation desc", limit_page_length=0,
        ignore_permissions=True)
    if not payments:
        return []
    dates = {p.name: p.posting_date for p in payments}
    order = {p.name: i for i, p in enumerate(payments)}
    rows = frappe.get_all("Bank Payment Tax", filters={"parent": ["in", list(dates)], "parenttype": "Bank Payment"},
                          fields=["parent", "idx", "charge_kind", "tax_period", "amount"], limit_page_length=0,
                          ignore_permissions=True)
    rows.sort(key=lambda r: (order[r.parent], r.idx))
    return [{"payment": r.parent, "posting_date": dates[r.parent], "charge_kind": r.charge_kind,
             "label": fop_taxes.LABELS.get(r.charge_kind, r.charge_kind), "tax_period": r.tax_period,
             "period_label": labels.get((r.charge_kind, getdate(r.tax_period))) or _month_label(r.tax_period), "amount": flt(r.amount, 2)} for r in rows]


def _month_label(tax_period):
    period = getdate(tax_period)
    return f"{fop_taxes.MONTHS[period.month - 1]} {period.year}"


def _recipient(tax, organization):
    from beeone_app.money.payment_assistant import tax_recipient

    return tax_recipient(tax, organization)


def requisites_fields(organization, charge_kind) -> dict:
    """What the form «Реквізити сплати» asks for the tax."""
    tax = _tax_kind(charge_kind)
    from beeone_app.ledger.data.tax_kinds import budget_code

    code = budget_code(tax, organization)
    name = frappe.db.get_value("Tax Kind", tax, "tax_name")
    return {"charge_kind": charge_kind, "tax": tax, "tax_name": name, "budget_code": code,
            "title": f"{code} {name}".strip(), "fields": ["iban", "recipient", "recipient_code"]}


def receipt(organization, charge_kind, tax_period) -> dict:
    """The receipt of the tax: the Treasury account, the amount due, the purpose and the NBU QR.

    Without the account of the recipient the answer is `{"need_requisites": True, ...}` with the fields of the form.
    """
    check_access()
    org = _organization(organization)
    tax = _tax_kind(charge_kind)
    row = _find_row(org, charge_kind, tax_period)
    counterparty, account = _recipient(tax, org)
    if not account:
        return {"need_requisites": True, "status": "need_requisites", **requisites_fields(org, charge_kind)}
    amount = row["due"] if row["due"] > 0 else row["amount"]
    iban, recipient, code = _account_requisites(account, counterparty)
    purpose = _purpose(org, row)
    qr_text = _qr_text(org, account, amount, recipient, code, purpose)
    return {
        "need_requisites": False, "charge_kind": charge_kind, "tax_period": row["tax_period"],
        "period_label": row["period_label"], "label": fop_taxes.LABELS[charge_kind], "recipient": recipient,
        "recipient_code": code, "iban": iban, "amount": flt(amount, 2), "due": row["due"], "paid": row["paid"],
        "deadline": row["deadline"], "purpose": purpose, "explain": fop_taxes.explain(row), "qr_text": qr_text,
        "qr_svg": _qr_image(qr_text),
    }


def _account_requisites(account, counterparty):
    iban = frappe.db.get_value("Bank Account", account, "iban")
    name, code = frappe.db.get_value("Counterparty", counterparty, ["counterparty_name", "edrpou"])
    return iban, name, code or ""


def _purpose(organization, row):
    from beeone_app.money.payment_assistant import tax_purpose

    return tax_purpose(organization, f"{fop_taxes.LABELS[row['charge_kind']]} за {row['period_label']}")


def _qr_text(organization, account, amount, recipient, code, purpose) -> str:
    """The shared NBU builder gives the format and the amount of the Treasury account; the recipient, its code and the
    purpose (lines 6, 9 and 12) are those of the receipt."""
    from beeone_app.sales.print_format.nbu_qr import build_payment_qr

    doc = frappe._dict(bank_account=account, organization=organization, currency="UAH", document_amount=amount,
                       posting_date=nowdate(), name="")
    lines = build_payment_qr(doc, "").split("\n")
    lines[5], lines[8], lines[11] = recipient, code, purpose
    return "\n".join(lines)


def _qr_image(text) -> str:
    from beeone_app.sales.print_format.qr_jinja import qr

    return qr(text)


def save_requisites(organization, charge_kind, iban, recipient, recipient_code) -> dict:
    """The form «Реквізити сплати»: a Counterparty (the tax office) and its Bank Account «<бюджетний код> <назва>»."""
    check_access()
    from beeone_app.core.localization import validate_iban

    org = _organization(organization)
    info = requisites_fields(org, charge_kind)
    iban = "".join(str(iban or "").split()).upper()
    validate_iban(iban)
    if iban[4:10] != TREASURY_MFO:
        frappe.throw(f"IBAN казначейства має вигляд UA__899998…: {iban}", frappe.ValidationError)
    recipient, code = (recipient or "").strip(), (recipient_code or "").strip()
    if not recipient or not code:
        frappe.throw(_("Вкажіть назву та ЄДРПОУ одержувача"), frappe.ValidationError)
    counterparty = frappe.db.get_value("Counterparty", {"edrpou": code, "is_group": 0})
    if not counterparty:
        counterparty = frappe.get_doc({
            "doctype": "Counterparty", "counterparty_name": recipient, "counterparty_kind": "legal_entity",
            "edrpou": code, "is_group": 0, "is_other_party": 1,
        }).insert(ignore_permissions=True).name
    account = frappe.get_doc({
        "doctype": "Bank Account", "owner_type": "counterparty", "owner": counterparty, "iban": iban,
        "bank": _treasury_bank(), "currency": _uah(), "title": info["title"],
    }).insert(ignore_permissions=True)
    return {"counterparty": counterparty, "bank_account": account.name, "title": account.title}


def _treasury_bank():
    bank = frappe.db.get_value("Bank", {"mfo": TREASURY_MFO})
    if bank:
        return bank
    return frappe.get_doc({"doctype": "Bank", "mfo": TREASURY_MFO, "title": "Казначейство", "is_manual": 1,
                           "is_active": 1}).insert(ignore_permissions=True).name


def _uah():
    return frappe.db.get_value("Currency", {"name": "UAH"}) or frappe.db.get_value("Currency", {"code": "UAH"}) or "UAH"


def mark_paid(organization, charge_kind, tax_period) -> dict:
    """Creates and posts the Bank Payment of the kind tax_payment from the main account for the amount due."""
    check_access()
    from beeone_app.money import fop_bank
    from beeone_app.money.doctype.bank_payment import bank_payment as payment_module
    from beeone_app.money.doctype.bank_payment.bank_payment_form import calculate_totals

    org = _organization(organization)
    tax = _tax_kind(charge_kind)
    row = _find_row(org, charge_kind, tax_period)
    if row["due"] <= 0:
        frappe.throw(_("За цим періодом уже все сплачено"))
    doc = payment_module._new_payment("tax_payment", org, None)
    doc.bank_account = fop_bank.main_account(org)
    doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    doc.append("taxes", {"tax": tax, "charge_kind": charge_kind, "tax_period": getdate(row["tax_period"]),
                         "amount": row["due"]})
    calculate_totals(doc)
    doc.payment_purpose = _purpose(org, row)[:250]
    doc.insert(ignore_permissions=True)
    doc.submit()
    after = _find_row(org, charge_kind, tax_period)
    return {"payment": doc.name, "paid": after["paid"], "due": after["due"]}
