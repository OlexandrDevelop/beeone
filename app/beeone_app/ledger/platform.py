# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «бухоблік» (ledger)."""

POSTED_EDITABLE = ["Ledger Operation"]

DESK = {
    "ledger": [
        "Subconto Kind",
        "Tax Kind",
        "Ledger Policy",
        "Ledger Account Mapping",
        {"doctype": "Ledger Account", "subsection": "План рахунків"},
        {"doctype": "Ledger Operation", "subsection": "Операції"},
        {"doctype": "Ledger Entry", "subsection": "Операції", "column": "reps"},
        {"doctype": "Ledger Period Closing", "subsection": "Закриття періоду"},
        {"doctype": "Ledger Totals", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Card", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Analysis", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Turnover", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Subconto Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Subconto Analysis", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Subconto Card", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Journal", "subsection": "Операції", "column": "reps"},
        {"doctype": "Journal Order", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Balance Sheet F1", "subsection": "Фінансова звітність", "column": "reps"},
        {"doctype": "Income Statement F2", "subsection": "Фінансова звітність", "column": "reps"},
    ],
}

ACCOUNTING_TOTALS: dict[str, str] = {"Ledger Entry": "beeone_app.ledger.totals.accounting_totals_mapping"}

MOVEMENT_EXTENDERS = ["beeone_app.ledger.postings.engine.extend_movements"]

import beeone_app.ledger.postings.commission_agent_report  # noqa: F401
import beeone_app.ledger.postings.sales_shipment_revenue  # noqa: F401
import beeone_app.ledger.postings.sales_shipment_cost  # noqa: F401

# BUH-106: Ledger Operation has no create-on-the-basis entries (docs: «Введення на підставі» — none).
BASIS: list = []

import beeone_app.ledger.postings.service_act_return  # noqa: F401
import beeone_app.ledger.postings.opening_balances  # noqa: F401

# T-2267: the rules of the other documents of docs/бухоблік/проводки-документів.md
import beeone_app.ledger.postings.purchases  # noqa: F401
import beeone_app.ledger.postings.inventory  # noqa: F401
import beeone_app.ledger.postings.manufacturing  # noqa: F401
import beeone_app.ledger.postings.retail  # noqa: F401
import beeone_app.ledger.postings.money_cash  # noqa: F401
import beeone_app.ledger.postings.money_bank  # noqa: F401
import beeone_app.ledger.postings.finance  # noqa: F401
import beeone_app.ledger.postings.debts  # noqa: F401
import beeone_app.ledger.postings.payroll  # noqa: F401
import beeone_app.ledger.postings.assets  # noqa: F401
import beeone_app.ledger.postings.vat  # noqa: F401

# BUH-215: Налаштування резервів і забезпечень (docs/бухоблік/налаштування-резервів.md)
DESK["ledger"].append("Provision Settings")
# BUH-231: Dividend Accrual
POSTED_EDITABLE.append("Dividend Accrual")
DESK["ledger"].append({"doctype": "Dividend Accrual", "subsection": "Операції"})
# BUH-218: Provision Accrual
POSTED_EDITABLE.append("Provision Accrual")
DESK["ledger"].append({"doctype": "Provision Accrual", "subsection": "Операції"})
# BUH-241: General Ledger (Головна книга)
DESK["ledger"].append({"doctype": "General Ledger", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
# BUH-252: Tax Differences Report
DESK["ledger"].append({"doctype": "Tax Differences Report", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
import beeone_app.ledger.postings.dividends  # noqa: F401  # BUH-234
import beeone_app.ledger.postings.other_settlements  # noqa: F401  # BUH-221
import beeone_app.ledger.postings.provisions  # noqa: F401  # BUH-228
import beeone_app.ledger.postings.vacation_reserve  # noqa: F401  # BUH-264
import beeone_app.ledger.postings.asset_revaluation  # noqa: F401  # BUH-225
import beeone_app.ledger.postings.asset_impairment  # noqa: F401  # T-2869
import beeone_app.ledger.postings.first_event_vat  # noqa: F401  # T-2717


# BUH-235: Dividend Accrual → Bank Payment / Cash Payment «Інші розрахунки з контрагентами» (founder, account 671, `net` of
# the row) and Bank Payment «Сплата податків» (`pit`, `military_levy`). Source: docs/бухоблік/нарахування-дивідендів.md.
import frappe  # noqa: E402

_DIVIDEND_MODULE = "beeone_app.ledger.platform"
_DIVIDEND_ARGS = {"source_name": "{name}"}
BASIS.extend(
    {
        "source": "Dividend Accrual",
        "target": _target,
        "label": _label,
        "method": f"{_DIVIDEND_MODULE}.{_method}",
        "args": dict(_DIVIDEND_ARGS),
        "submitted": 1,
    }
    for _target, _label, _method in (
        ("Bank Payment", "Списання з рахунку (виплата дивідендів)", "make_bank_payment_from_dividend_accrual"),
        ("Cash Payment", "Видаток з каси (виплата дивідендів)", "make_cash_payment_from_dividend_accrual"),
        ("Bank Payment", "Списання з рахунку (сплата податків)", "make_tax_payment_from_dividend_accrual"),
    )
)


def _dividend_accrual(source_name):
    import frappe

    accrual = frappe.get_doc("Dividend Accrual", source_name)
    if accrual.docstatus != 1:
        frappe.throw("Документ-підстава не проведений")
    return accrual


def _dividend_row(accrual, row=None):
    """The founder row: the named one, else the first row with an amount payable."""
    import frappe

    rows = accrual.get("founders") or []
    if row:
        found = [r for r in rows if r.name == row or r.get("founder") == row]
        if found:
            return found[0]
        frappe.throw("Рядок учасника не знайдено")
    for candidate in rows:
        if frappe.utils.flt(candidate.get("net")) > 0:
            return candidate
    frappe.throw("Немає суми до виплати")


def _dividend_payment(doctype, accrual, row):
    import frappe

    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate
    from beeone_app.money.settlement_account import cash_flow_item_by_account

    account = frappe.db.get_value("Ledger Account", {"code": "671"}, "name")
    doc = frappe.new_doc(doctype)
    doc.operation_kind = "other_settlements"
    doc.organization = accrual.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.counterparty = row.get("founder")
    doc.ledger_account = account
    doc.document_amount = frappe.utils.flt(row.get("net"), 2)
    doc.cash_flow_item = cash_flow_item_by_account(account)
    found = get_rate(doc.get("currency"), doc.posting_date)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    return doc



def _dividend_purpose(accrual):
    return f"Виплата дивідендів згідно з рішенням {accrual.get('decision') or ''}".strip()[:250]


def _set_rate(doc):
    import frappe

    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    found = get_rate(doc.get("currency"), doc.posting_date)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


@frappe.whitelist()
def make_bank_payment_from_dividend_accrual(source_name, row=None):
    """A posted Dividend Accrual → a draft Bank Payment «Інші розрахунки з контрагентами»: founder, 671, `net` of the row."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import main_bank_account

    accrual = _dividend_accrual(source_name)
    doc = _dividend_payment("Bank Payment", accrual, _dividend_row(accrual, row))
    doc.bank_account = main_bank_account(accrual.organization)
    doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None
    _set_rate(doc)
    doc.payment_purpose = _dividend_purpose(accrual)
    return doc.as_dict()


@frappe.whitelist()
def make_cash_payment_from_dividend_accrual(source_name, row=None):
    """A posted Dividend Accrual → a draft Cash Payment of the same kind and amount."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import main_cash_box

    accrual = _dividend_accrual(source_name)
    founder_row = _dividend_row(accrual, row)
    doc = _dividend_payment("Cash Payment", accrual, founder_row)
    doc.cash_box = main_cash_box(accrual.organization)
    doc.currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency") if doc.cash_box else None
    _set_rate(doc)
    doc.issued_to = frappe.db.get_value("Counterparty", founder_row.get("founder"), "name") or founder_row.get("founder")
    doc.basis = _dividend_purpose(accrual)
    return doc.as_dict()


@frappe.whitelist()
def make_tax_payment_from_dividend_accrual(source_name):
    """A posted Dividend Accrual → a draft Bank Payment «Сплата податків» with the sums of `pit` and `military_levy`."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import default_tax_period
    from beeone_app.money.doctype.cash_payment.cash_payment_form import main_bank_account

    accrual = _dividend_accrual(source_name)
    rows = accrual.get("founders") or []
    sums = {
        "pit": sum(frappe.utils.flt(r.get("pit")) for r in rows),
        "military_levy": sum(frappe.utils.flt(r.get("military_levy")) for r in rows),
    }
    if not any(value > 0 for value in sums.values()):
        frappe.throw("Немає податків до сплати")
    doc = frappe.new_doc("Bank Payment")
    doc.operation_kind = "tax_payment"
    doc.organization = accrual.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.bank_account = main_bank_account(accrual.organization)
    doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None
    _set_rate(doc)
    period = default_tax_period(doc)
    for code, value in sums.items():
        tax = frappe.db.get_value("Tax Kind", {"code": code, "deletion_mark": 0}, "name")
        if value > 0:
            doc.append("taxes", {"tax": tax, "charge_kind": code, "tax_period": period, "amount": frappe.utils.flt(value, 2)})
    doc.document_amount = frappe.utils.flt(sum(r.amount for r in doc.taxes), 2)
    doc.payment_purpose = "Сплата ПДФО і військового збору з дивідендів"
    return doc.as_dict()
# BUH-240: Ledger Chess Sheet (Шахова відомість)
DESK["ledger"].append({"doctype": "Ledger Chess Sheet", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
import beeone_app.ledger.postings.tolling  # noqa: F401  # BUH-263

# BUH-255: Founder Settlements Report
DESK["ledger"].append({"doctype": "Founder Settlements Report", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
import beeone_app.ledger.postings.customs_import  # noqa: F401  # BUH-261
import beeone_app.ledger.postings.packaging  # noqa: F401  # BUH-260
import beeone_app.ledger.postings.leases  # noqa: F401  # BUH-223
import beeone_app.ledger.postings.special_wear  # noqa: F401  # BUH-224
import beeone_app.ledger.postings.loans  # noqa: F401  # BUH-220
import beeone_app.delivery.settlement  # noqa: F401  # T-2788: ЕН-1, ЕН-2, НД-1…НД-3 of the delivery section
import beeone_app.ledger.postings.inventory_writedown  # noqa: F401  # T-2834: УЦ-1, УЦ-2 of «Уцінка запасів»
# T-2867: Deferred Income (69) and Revenue Recognition by the degree of completion (П(С)БО 15)
POSTED_EDITABLE.append("Deferred Income")
POSTED_EDITABLE.append("Revenue Recognition")
DESK["ledger"].append({"doctype": "Deferred Income", "subsection": "Операції"})
DESK["ledger"].append({"doctype": "Revenue Recognition", "subsection": "Операції"})
import beeone_app.ledger.postings.services_deferred_income  # noqa: F401  # T-2867
