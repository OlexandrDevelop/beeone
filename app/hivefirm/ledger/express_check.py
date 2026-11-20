# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-249: registry of the express checks of accounting methodology.

Source of truth: docs/бухоблік/звіт-експрес-перевірка.md. A check is registered with
@check(code, group, severity) and returns a list of problems {message, document, ...};
the checks never write to the database. The groups «Документи» and «Сальдо» are BUH-250, the rest BUH-251.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

SEVERITY_ERROR = "Помилка"
SEVERITY_WARNING = "Попередження"
SEVERITIES = (SEVERITY_ERROR, SEVERITY_WARNING)

GROUP_DOCUMENTS = "Документи"
GROUP_BALANCE = "Сальдо"
GROUP_VAT = "ПДВ"
GROUP_SETTLEMENTS = "Розрахунки"
GROUP_CLOSING = "Закриття"
GROUP_ASSETS = "Майно"
GROUP_PROVISIONS = "Резерви"
GROUP_CASH = "Гроші"
GROUPS = (
    GROUP_DOCUMENTS,
    GROUP_BALANCE,
    GROUP_VAT,
    GROUP_SETTLEMENTS,
    GROUP_CLOSING,
    GROUP_ASSETS,
    GROUP_PROVISIONS,
    GROUP_CASH,
)

REGISTRY = {}


def check(code, group, severity):
    """Register a check: fn(organization, date_from, date_to) -> list of problems."""
    if group not in GROUPS:
        raise ValueError(f"Unknown check group: {group}")
    if severity not in SEVERITIES:
        raise ValueError(f"Unknown severity: {severity}")

    def register(fn):
        if code in REGISTRY:
            raise ValueError(f"Duplicate check code: {code}")
        fn.code, fn.group, fn.severity = code, group, severity
        REGISTRY[code] = fn
        return fn

    return register


AUXILIARY_ACCOUNT = "000"
STOCK_PREFIXES = ("20", "22", "26", "28")
LEDGER_ENTRY = "Ledger Entry"


def money(value) -> str:
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def _accounting_doctypes():
    """The document types of the table «document -> entries»: with posting rules or declared Ledger Entry movements."""
    from frappe.beeone.registers import meta

    from hivefirm.ledger import postings

    ruled = {rule.doctype for rule in postings._RULES}
    declared = {doctype for doctype, registers in meta.movement_doctypes().items() if LEDGER_ENTRY in registers}
    return sorted(ruled | declared)


def _documents(doctype, organization, date_from, date_to, docstatus, extra=None):
    meta = frappe.get_meta(doctype)
    if not (meta.has_field("organization") and meta.has_field("posting_date")):
        return []
    filters = {
        "organization": organization,
        "docstatus": docstatus,
        "posting_date": ["between", [getdate(date_from), getdate(date_to)]],
        **(extra or {}),
    }
    return frappe.get_all(
        doctype, filters=filters, fields=["name", "posting_date"], order_by=None, ignore_permissions=True
    )


def _problem(message, doctype, name, date):
    return {"message": message, "document": name, "document_type": doctype, "date": str(date or "")}


def _pending(organization, date_from, date_to):
    """The conditions of the check are implemented in BUH-250, BUH-251."""
    return []


def _register_stub(code, group, severity):
    def stub(organization, date_from, date_to):
        return _pending(organization, date_from, date_to)

    stub.__name__ = code
    check(code, group, severity)(stub)


@check("unposted_document", GROUP_DOCUMENTS, SEVERITY_WARNING)
def unposted_document(organization, date_from, date_to):
    """Drafts of the documents that write entries, dated within the period."""
    problems = []
    for doctype in _accounting_doctypes():
        for row in _documents(doctype, organization, date_from, date_to, 0):
            message = _("Документ {0} {1} не проведено").format(_(doctype), row.name)
            problems.append(_problem(message, doctype, row.name, row.posting_date))
    return problems


@check("no_entries", GROUP_DOCUMENTS, SEVERITY_ERROR)
def no_entries(organization, date_from, date_to):
    """Posted documents that reflect in the ledger but wrote no entries, as К0 step 4."""
    from hivefirm.ledger.closing.step_k0 import _registrars

    problems = []
    for doctype in _accounting_doctypes():
        extra = {"reflect_in_ledger": 1} if frappe.get_meta(doctype).has_field("reflect_in_ledger") else None
        rows = {row.name: row for row in _documents(doctype, organization, date_from, date_to, 1, extra)}
        if not rows:
            continue
        for name in sorted(set(rows) - _registrars(LEDGER_ENTRY, doctype, list(rows))):
            message = _("Документ {0} {1} проведено без проводок; перепроведіть його").format(_(doctype), name)
            problems.append(_problem(message, doctype, name, rows[name].posting_date))
    return problems


@check("red_balance", GROUP_BALANCE, SEVERITY_ERROR)
def red_balance(organization, date_from, date_to):
    """Active accounts with a credit and passive with a debit balance by the first subconto: the same as К0 step 5."""
    from hivefirm.ledger.closing.step_k0 import _opposite_message, opposite_balances

    problems = []
    for code, subconto, amount in opposite_balances(organization, date_to):
        account = frappe.db.get_value("Ledger Account", {"code": code}, "name") or code
        problems.append(_problem(_opposite_message(code, subconto, amount), "Ledger Account", account, date_to))
    return problems


@check("negative_stock", GROUP_BALANCE, SEVERITY_ERROR)
def negative_stock(organization, date_from, date_to):
    """Negative quantity on the stock accounts 20x, 22, 26, 28x by the item and the warehouse (subconto 1 and 2)."""
    from hivefirm.ledger.queries import balance

    accounts = frappe.get_all(
        "Ledger Account",
        filters={"is_group": 0, "off_balance": 0, "deletion_mark": 0},
        fields=["name", "code"],
        order_by="code asc",
        ignore_permissions=True,
    )
    stock = {a.name: a for a in accounts if (a.code or a.name).startswith(STOCK_PREFIXES)}
    if not stock:
        return []
    problems = []
    for row in sorted(balance(organization, list(stock), date_to, levels=(1, 2)), key=lambda r: (r["account"], r["levels"])):
        quantity = flt(row["quantity"], 6)
        if quantity >= 0:
            continue
        code = stock[row["account"]].code or row["account"]
        values = ", ".join(str(v) for v in row["levels"] if v)
        message = _("Рахунок {0}: від'ємна кількість {1} ({2})").format(code, quantity, values)
        problems.append(_problem(message, "Ledger Account", row["account"], date_to))
    return problems


@check("aux_account_balance", GROUP_BALANCE, SEVERITY_ERROR)
def aux_account_balance(organization, date_from, date_to):
    """The balance of the account 000 at the end of the period is not zero."""
    from hivefirm.ledger.queries import balance

    total = sum(row["amount"] for row in balance(organization, [AUXILIARY_ACCOUNT], date_to))
    if not flt(total, 2):
        return []
    message = _("Сальдо допоміжного рахунку 000: {0}. Перевірте введення залишків").format(money(total))
    return [_problem(message, "Ledger Account", AUXILIARY_ACCOUNT, date_to)]


for _code, _group, _severity in (
    ("vat_unmatched", GROUP_VAT, SEVERITY_WARNING),
    ("advances_offset", GROUP_SETTLEMENTS, SEVERITY_WARNING),
    ("closing_not_done", GROUP_CLOSING, SEVERITY_ERROR),
    ("classes_not_closed", GROUP_CLOSING, SEVERITY_ERROR),
    ("depreciation_missing", GROUP_ASSETS, SEVERITY_ERROR),
    ("provisions_missing", GROUP_PROVISIONS, SEVERITY_WARNING),
    ("cash_limit", GROUP_CASH, SEVERITY_ERROR),
):
    _register_stub(_code, _group, _severity)


def run_checks(organization, date_from, date_to, groups=None):
    """Problems of the selected groups (all when omitted): list of dicts with code, group, severity, date."""
    problems = []
    for code, fn in REGISTRY.items():
        if groups is not None and fn.group not in groups:
            continue
        for problem in fn(organization, date_from, date_to) or []:
            problems.append({**problem, "code": code, "group": fn.group, "severity": fn.severity})
    return problems
