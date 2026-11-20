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


VAT_ACCOUNTS = ("643", "644")
VAT_MAX_DAYS = 30
CLOSING = "Закриття"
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


VAT_ACCOUNTS = ("643", "644")
VAT_MAX_DAYS = 30
ADVANCE_PAIRS = (
    # (account prefix of the settlements, account of the advance, the side of the settlements balance)
    ("36", "681", "debit"),
    ("37", "631", "credit"),
)
CLOSING = "Ledger Period Closing"
SETTLEMENT_DOCUMENT_SLOT = 1
NOT_CURRENT_STATES = ("pending", "error")
CLASSES_TO_CLOSE = ("7", "9")
CASH_PREFIXES = ("30", "31")


def _month_starts(date_from, date_to):
    """First days of the months of the period whose last day is inside it: a month that has not ended is not checked."""
    from frappe.utils import add_months, get_first_day, get_last_day

    month = getdate(get_first_day(getdate(date_from)))
    end = getdate(date_to)
    months = []
    while getdate(get_last_day(month)) <= end:
        months.append(month)
        month = getdate(add_months(month, 1))
    return months


def _month_label(month) -> str:
    return getdate(month).strftime("%m.%Y")


def _leaf_accounts(predicate):
    """{name: code} of the not group, balance accounts whose code satisfies `predicate`."""
    rows = frappe.get_all(
        "Ledger Account",
        filters={"is_group": 0, "off_balance": 0, "deletion_mark": 0},
        fields=["name", "code"],
        order_by="code asc",
        ignore_permissions=True,
    )
    return {row.name: row.code or row.name for row in rows if predicate(row.code or row.name)}


def _subconto_totals(organization, accounts, on_date):
    """{(account, subconto 1, subconto 2, subconto 3): (amount, types of the subconto)} of the debit-signed balances."""
    from hivefirm.ledger.queries import entry_balances

    totals = {}
    for row in entry_balances(organization, list(accounts), on_date):
        subs = tuple(row["subs"][i] or "" for i in range(3))
        key = (row["account"], *subs)
        amount, types = totals.get(key, (0, tuple(row["types"])))
        totals[key] = (amount + row["amount"], types)
    return totals


@check("vat_unmatched", GROUP_VAT, SEVERITY_WARNING)
def vat_unmatched(organization, date_from, date_to):
    """The balance of 643 / 644 by a settlement document older than 30 days: there is no tax invoice."""
    from frappe.utils import date_diff

    accounts = _leaf_accounts(lambda code: code in VAT_ACCOUNTS)
    if not accounts:
        return []
    end = getdate(date_to)
    rows = []
    for key, (amount, types) in _subconto_totals(organization, accounts, end).items():
        document = key[1 + SETTLEMENT_DOCUMENT_SLOT]
        doctype = types[SETTLEMENT_DOCUMENT_SLOT] if len(types) > SETTLEMENT_DOCUMENT_SLOT else None
        if flt(amount, 2) and document and doctype:
            rows.append((accounts[key[0]], doctype, document, amount))
    problems = []
    for code, doctype, document, amount in sorted(rows):
        if not frappe.db.exists("DocType", doctype) or not frappe.get_meta(doctype).has_field("posting_date"):
            continue
        posted = frappe.db.get_value(doctype, document, "posting_date")
        if not posted or date_diff(end, posted) <= VAT_MAX_DAYS:
            continue
        message = _("Рахунок {0}: сальдо {1} за документом {2} {3} від {4} без податкової накладної понад {5} днів").format(
            code, money(abs(amount)), _(doctype), document, getdate(posted).strftime("%d.%m.%Y"), VAT_MAX_DAYS
        )
        problems.append(_problem(message, doctype, document, posted))
    return sorted(problems, key=lambda p: p["date"])


@check("advances_offset", GROUP_SETTLEMENTS, SEVERITY_WARNING)
def advances_offset(organization, date_from, date_to):
    """A debit and a credit balance of one counterparty and contract at once: 36x and 681, or 63x and 371."""
    accounts = _leaf_accounts(lambda code: code.startswith(("36", "37", "63", "681")))
    if not accounts:
        return []
    by_pair = {}
    for key, (amount, _types) in _subconto_totals(organization, accounts, date_to).items():
        if not flt(amount, 2) or not key[1]:
            continue
        code = accounts[key[0]]
        side = by_pair.setdefault((key[1], key[2]), {})
        side[code] = side.get(code, 0) + amount
    problems = []
    for (counterparty, contract), codes in sorted(by_pair.items()):
        # 36x debit with 681 credit (advance received); 371 debit with 63x credit (advance given)
        receivable = sum(v for c, v in codes.items() if c.startswith("36") and v > 0)
        received = -codes.get("681", 0) if codes.get("681", 0) < 0 else 0
        given = codes.get("371", 0) if codes.get("371", 0) > 0 else 0
        payable = -sum(v for c, v in codes.items() if c.startswith("63") and v < 0)
        for debit, credit, debit_text, credit_text, account in (
            (receivable, received, "36x", "681", "681"),
            (given, payable, "371", "63x", "371"),
        ):
            if not (flt(debit, 2) > 0 and flt(credit, 2) > 0):
                continue
            message = _("Контрагент {0}, договір {1}: одночасно дебетове сальдо {2} ({3}) і кредитове {4} ({5}); залікуйте аванс").format(
                counterparty, contract or "—", money(debit), debit_text, money(credit), credit_text
            )
            problems.append(_problem(message, "Ledger Account", _account_name(account), date_to))
    return problems


def _account_name(code):
    return frappe.db.get_value("Ledger Account", {"code": code}, "name") or code


def _closings(organization, months):
    """{first day of the month: closing_state} of the posted closings of the months."""
    rows = frappe.get_all(
        CLOSING,
        filters={"organization": organization, "docstatus": 1, "period": ["in", months]},
        fields=["name", "period", "closing_state"],
        order_by=None,
        ignore_permissions=True,
    )
    return {getdate(row.period): row for row in rows}


@check("closing_not_done", GROUP_CLOSING, SEVERITY_ERROR)
def closing_not_done(organization, date_from, date_to):
    """The month of the period has no posted closing, or the closing is outdated (a step is not done)."""
    from frappe.utils import get_last_day

    months = _month_starts(date_from, date_to)
    closings = _closings(organization, months)
    problems = []
    for month in months:
        closing = closings.get(month)
        if not closing:
            message = _("Місяць {0} не закрито закриттям періоду").format(_month_label(month))
            problems.append(_problem(message, "Organization", organization, get_last_day(month)))
        elif closing.closing_state in NOT_CURRENT_STATES:
            message = _("Закриття місяця {0} {1} неактуальне; виконайте закриття знову").format(
                _month_label(month), closing.name
            )
            problems.append(_problem(message, CLOSING, closing.name, get_last_day(month)))
    return problems


@check("classes_not_closed", GROUP_CLOSING, SEVERITY_ERROR)
def classes_not_closed(organization, date_from, date_to):
    """After the closing of the month there is a balance on the accounts of classes 7 and 9 (except 91)."""
    from frappe.utils import get_last_day

    from hivefirm.ledger.queries import balance

    accounts = _leaf_accounts(lambda code: code.startswith(CLASSES_TO_CLOSE) and not code.startswith("91"))
    if not accounts:
        return []
    months = _month_starts(date_from, date_to)
    closed = _closings(organization, months)
    months = [m for m in months if m in closed]
    problems = []
    for month in months:
        last_day = getdate(get_last_day(month))
        for row in sorted(balance(organization, list(accounts), last_day), key=lambda r: accounts[r["account"]]):
            if not flt(row["amount"], 2):
                continue
            code = accounts[row["account"]]
            message = _("Рахунок {0}: після закриття {1} залишилось сальдо {2}").format(
                code, _month_label(month), money(row["amount"])
            )
            problems.append(_problem(message, "Ledger Account", row["account"], last_day))
    return problems


def _assets_in_use(organization, first_day):
    """Number of the assets in use with depreciation and a cost balance in the organization before `first_day`."""
    rows = frappe.db.sql(
        """select count(*) from (
            select b.asset from "tabAsset Balance" b
            join "tabFixed Asset" a on a.name = b.asset
            where b.organization = %s and b.posting_date < %s and a.asset_state = 'in_use'
                and a.is_group = 0 and a.deletion_mark = 0 and coalesce(a.depreciation_method, 'none') != 'none'
            group by b.asset having sum(b.cost) > 0
        ) t""",
        (organization, first_day),
    )
    return rows[0][0] if rows else 0


@check("depreciation_missing", GROUP_ASSETS, SEVERITY_ERROR)
def depreciation_missing(organization, date_from, date_to):
    """No posted depreciation document of the month while there are assets in use."""
    from frappe.utils import get_last_day

    problems = []
    for month in _month_starts(date_from, date_to):
        last_day = getdate(get_last_day(month))
        if frappe.db.exists(
            "Depreciation",
            {
                "organization": organization,
                "docstatus": 1,
                "deletion_mark": 0,
                "period_month": ["between", [month, last_day]],
            },
        ):
            continue
        count = _assets_in_use(organization, month)
        if count:
            message = _("Не нараховано амортизацію за {0}: активів в експлуатації {1}").format(_month_label(month), count)
            problems.append(_problem(message, "Organization", organization, last_day))
    return problems


@check("provisions_missing", GROUP_PROVISIONS, SEVERITY_WARNING)
def provisions_missing(organization, date_from, date_to):
    """A reserve enabled in the provision settings has no posted accrual document in the month."""
    from frappe.utils import get_last_day

    from hivefirm.ledger.provisions import settings_of

    settings = settings_of(organization)
    if not settings or settings.deletion_mark:
        return []
    enabled = (
        ("doubtful_debts", bool(settings.doubtful_method), _("сумнівні борги")),
        ("vacation", bool(settings.vacation_reserve), _("відпустки")),
        ("warranty", bool(settings.warranty_provision), _("гарантії")),
    )
    problems = []
    for month in _month_starts(date_from, date_to):
        last_day = getdate(get_last_day(month))
        for kind, on, label in enabled:
            if not on or frappe.db.exists(
                "Provision Accrual",
                {
                    "organization": organization,
                    "operation_kind": kind,
                    "docstatus": 1,
                    "deletion_mark": 0,
                    "posting_date": ["between", [month, last_day]],
                },
            ):
                continue
            message = _("Не нараховано резерв ({0}) за {1}").format(label, _month_label(month))
            problems.append(_problem(message, "Provision Settings", organization, last_day))
    return problems


@check("cash_limit", GROUP_CASH, SEVERITY_ERROR)
def cash_limit(organization, date_from, date_to):
    """A negative balance of 30x, 31x at the end of a day of the period (days with movements)."""
    from frappe.utils import add_days

    from hivefirm.ledger.queries import balance

    accounts = _leaf_accounts(lambda code: code.startswith(CASH_PREFIXES))
    if not accounts:
        return []
    start, end = getdate(date_from), getdate(date_to)
    running = {}
    for row in balance(organization, list(accounts), add_days(start, -1)):
        running[row["account"]] = running.get(row["account"], 0) + row["amount"]
    deltas = {}
    for side, sign in (("account_dr", 1), ("account_cr", -1)):
        for entry in frappe.get_all(
            LEDGER_ENTRY,
            filters={"organization": organization, "posting_date": ["between", [start, end]], side: ["in", list(accounts)]},
            fields=[side, "posting_date", "amount"],
            order_by=None,
            limit_page_length=0,
            ignore_permissions=True,
        ):
            key = (getdate(entry.posting_date), entry[side])
            deltas[key] = deltas.get(key, 0) + sign * flt(entry.amount)
    problems = []
    for day, account in sorted(deltas, key=lambda k: (k[0], accounts[k[1]])):
        running[account] = running.get(account, 0) + deltas[(day, account)]
        if flt(running[account], 2) < 0:
            message = _("Рахунок {0}: від'ємне сальдо {1} на кінець {2}").format(
                accounts[account], money(running[account]), day.strftime("%d.%m.%Y")
            )
            problems.append(_problem(message, "Ledger Account", account, day))
    return problems


def run_checks(organization, date_from, date_to, groups=None):
    """Problems of the selected groups (all when omitted): list of dicts with code, group, severity, date."""
    problems = []
    for code, fn in REGISTRY.items():
        if groups is not None and fn.group not in groups:
            continue
        for problem in fn(organization, date_from, date_to) or []:
            problems.append({**problem, "code": code, "group": fn.group, "severity": fn.severity})
    return problems
