# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing step К0 «Перевірка» (BUH-112): checks only, no entries.

Source: docs/бухоблік/закриття-періоду.md (Алгоритми › К0).
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.desk.search import get_link_title
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate

CLOSING = "Ledger Period Closing"
MONTH_CLOSING = "Month Closing"
LEDGER_ENTRY = "Ledger Entry"
AUXILIARY_ACCOUNT = "000"
OPPOSITE = {"active": "credit", "passive": "debit"}
# income and expense accounts: closed every month, their balance is checked by the account total
RESULT_CLASSES = ("7", "8", "9")
MONTHS_UK = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


@dataclass
class StepResult:
    """The result of К0: state error / warning / done; the messages, errors first; no entries."""

    state: str
    messages: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    count: int = 0
    amount: float = 0


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def month_label(month) -> str:
    """«квітень 2026»."""
    month = getdate(month)
    return f"{MONTHS_UK[month.month - 1]} {month.year}"


def money(value) -> str:
    """40 -> '40,00'; thousands separated by a non-breaking space."""
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


# ---------------------------------------------------------------- the checks


def _previous_month_check(organization, month):
    """(1) the previous month, if the ledger was kept in it, is closed by a posted closing document."""
    from beeone_app.ledger.policy import ledger_enabled_on

    previous = add_months(month, -1)
    # the start month of the ledger has no previous month with the ledger
    if not ledger_enabled_on(organization, get_last_day(previous)):
        return None
    if frappe.db.exists(CLOSING, {"organization": organization, "period": previous, "docstatus": 1}):
        return None
    return _("Спершу закрийте {0}").format(month_label(previous))


def _management_closing_check(organization, month):
    """(2) the management month closing of the month and the organization is posted."""
    if frappe.db.exists(MONTH_CLOSING, {"organization": organization, "period_month": month, "docstatus": 1}):
        return None
    return _("Не виконано закриття місяця (управлінське) за {0}: собівартість не розрахована").format(
        month_label(month)
    )


def _auxiliary_balance_check(organization, last_day):
    """(3) the balance of the account 000 at the end of the month is zero."""
    from beeone_app.ledger.queries import balance

    total = sum(row["amount"] for row in balance(organization, [AUXILIARY_ACCOUNT], last_day))
    if not flt(total, 2):
        return None
    return _("Сальдо допоміжного рахунку 000: {0}. Перевірте введення залишків").format(money(total))


def _posted_documents(doctype, organization, first_day, last_day):
    """The posted documents of the month that reflect in the ledger: a document with «Відображати в бухобліку» off (the
    management only documents of 1С, series «УО») writes no entries by design."""
    meta = frappe.get_meta(doctype)
    if not (meta.has_field("organization") and meta.has_field("posting_date")):
        return []
    filters = {
        "organization": organization,
        "docstatus": 1,
        "posting_date": ["between", [first_day, last_day]],
    }
    if meta.has_field("reflect_in_ledger"):
        filters["reflect_in_ledger"] = 1
    return frappe.get_all(
        doctype,
        filters=filters,
        pluck="name",
        order_by=None,
        ignore_permissions=True,
    )


def _registrars(register, doctype, names):
    """The documents of `names` that wrote rows into the register."""
    from frappe.beeone.registers.meta import get_register

    reg = get_register(register)
    filters = {reg.registrar_field: ["in", names]}
    if reg.registrar_type_field:
        filters[reg.registrar_type_field] = doctype
    rows = frappe.get_all(
        reg.register_doctype,
        filters=filters,
        pluck=reg.registrar_field,
        distinct=True,
        order_by=None,
        ignore_permissions=True,
    )
    return set(rows)


def documents_without_entries(organization, first_day, last_day) -> int:
    """(4) the number of documents of the month with movements of the management registers and no entries.

    Only the document types that have posting rules are checked: the others never write entries.
    """
    from frappe.beeone.registers import meta

    from beeone_app.ledger import postings

    ruled = {rule.doctype for rule in postings._RULES}
    declared = {doctype for doctype, registers in meta.movement_doctypes().items() if LEDGER_ENTRY in registers}
    count = 0
    for doctype, registers in meta.movement_doctypes().items():
        management = [register for register in registers if register != LEDGER_ENTRY]
        if not management or doctype not in ruled | declared:
            continue
        names = _posted_documents(doctype, organization, first_day, last_day)
        if not names:
            continue
        with_movements = set()
        for register in management:
            with_movements |= _registrars(register, doctype, names)
        if with_movements:
            count += len(with_movements - _registrars(LEDGER_ENTRY, doctype, list(with_movements)))
    return count


def _subconto_text(kind, value) -> str:
    if not value:
        return ""
    doctype = frappe.db.get_value("Subconto Kind", kind, "reference_doctype") if kind else None
    try:
        return (get_link_title(doctype, value) if doctype else None) or value
    except Exception:
        return value


def opposite_balances(organization, last_day) -> list:
    """(5) [(account, subconto text, amount)] of the active accounts with a credit and passive with a debit balance.

    The balance is taken by the first subconto; «active-passive» accounts are never checked. The accounts of the classes
    7–9 (income, expenses, closed into 79 every month) are checked by their total: a closing of 1С wrote 702 / 902 → 791
    without the subconto, so their subconto keep opposite sums that net to zero.
    """
    from beeone_app.ledger.queries import entry_balances

    accounts = frappe.get_all(
        "Ledger Account",
        filters={"account_kind": ["in", list(OPPOSITE)], "is_group": 0, "off_balance": 0, "deletion_mark": 0},
        fields=["name", "code", "account_kind"],
        order_by="code asc",
        ignore_permissions=True,
    )
    kinds = {account.name: account for account in accounts}
    if not kinds:
        return []
    totals = {}
    for row in entry_balances(organization, list(kinds), last_day):
        by_total = str(kinds[row["account"]].code or "").startswith(RESULT_CLASSES)
        key = (row["account"], "", "") if by_total else (row["account"], row["types"][0] or "", row["subs"][0] or "")
        totals[key] = totals.get(key, 0) + row["amount"]
    result = []
    for (account, kind, value), amount in sorted(totals.items(), key=lambda item: (kinds[item[0][0]].code, item[0][2])):
        amount = flt(amount, 2)
        if not amount:
            continue
        side = "credit" if amount < 0 else "debit"
        if OPPOSITE[kinds[account].account_kind] == side:
            result.append((kinds[account].code or account, _subconto_text(kind, value), abs(amount)))
    return result


def _opposite_message(account, subconto, amount) -> str:
    shown = f"{subconto}: {money(amount)}" if subconto else money(amount)
    return _("Рахунок {0}: сальдо протилежне виду рахунку ({1})").format(account, shown)


PROVISION_ACCRUAL = "Provision Accrual"
PROVISION_SETTINGS = "Provision Settings"
# (accrual kind, settings flag; None — by the accounting policy, name of the kind)
PROVISION_KINDS = (
    ("doubtful_debts", None, "Резерв сумнівних боргів"),
    ("vacation", "vacation_reserve", "Резерв відпусток"),
    ("warranty", "warranty_provision", "Забезпечення гарантійних зобов'язань"),
)


def unaccrued_provisions(organization, first_day, last_day) -> list:
    """(6) the names of the enabled provision kinds that have no posted accrual for the month.

    No provision settings of the organization — nothing to accrue, no warning.
    """
    from beeone_app.company.policy import bad_debt_reserve_on_date

    settings = frappe.db.get_value(PROVISION_SETTINGS, {"organization": organization}, ["*"], as_dict=True)
    if not settings:
        return []
    result = []
    for kind, flag, name in PROVISION_KINDS:
        enabled = bad_debt_reserve_on_date(organization, last_day) if flag is None else settings.get(flag)
        if not enabled:
            continue
        if frappe.db.exists(
            PROVISION_ACCRUAL,
            {
                "organization": organization,
                "operation_kind": kind,
                "docstatus": 1,
                "posting_date": ["between", [first_day, last_day]],
            },
        ):
            continue
        result.append(name)
    return result


# ---------------------------------------------------------------- the step


def run_k0(doc) -> StepResult:
    """К0 «Перевірка»: errors (1, 2) → «error», warnings (3–6) → «warning», else «done». Writes no entries."""
    organization = _get(doc, "organization")
    month = get_first_day(getdate(_get(doc, "period")))
    last_day = get_last_day(month)
    errors, warnings = [], []

    error = _previous_month_check(organization, month)
    if error:
        errors.append(error)
    error = _management_closing_check(organization, month)
    if error:
        errors.append(error)

    warning = _auxiliary_balance_check(organization, last_day)
    if warning:
        warnings.append(warning)

    missing = documents_without_entries(organization, month, last_day)
    if missing:
        # the form offers the command «Перепровести» for this message
        warnings.append(_("{0} документів без проводок; перепроведіть їх").format(missing))

    warnings.extend(_opposite_message(*item) for item in opposite_balances(organization, last_day))

    month_text = month_label(month)
    for kind in unaccrued_provisions(organization, month, last_day):
        warnings.append(_("Не нараховано {0} за {1}").format(kind, month_text))

    state = "error" if errors else "warning" if warnings else "done"
    return StepResult(state=state, messages=errors + warnings, errors=errors, warnings=warnings)
