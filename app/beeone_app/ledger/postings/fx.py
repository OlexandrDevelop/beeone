# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A5 «Курсові різниці при розрахунках» (docs/бухоблік/проводки-документів.md, BUH-203).

When settling debt under a foreign-currency contract (not an advance), the difference between the accounting currency
valuation of the debt (at inception or last revaluation, read via ``entry_balances`` for the settlement document)
and the accounting currency settlement amount is posted:
- in favour of the enterprise (receivable settled at a higher rate or payable at a lower rate): Dr settlement account / Cr 714;
- not in favour: Dr 945 / Cr settlement account.

The subconto is taken from the settlement account; the currency amount of the entry is 0.
Exchange difference is calculated in the payment document (for settlement) and at period closing step K2 (for the balance);
advance movements are not revalued. Settlement under a UAH contract produces no difference.
Content: «Курсова різниця при розрахунках».
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.queries import entry_balances

RULE_CODE = "А5"
CONTENT = "Курсова різниця при розрахунках"
GAIN_ACCOUNT = "714"
LOSS_ACCOUNT = "945"
ADVANCE_ACCOUNTS = ("371", "681")
RECEIVABLE_PREFIXES = ("36", "37")
PAYABLE_PREFIXES = ("63", "68")
CUSTOMER_KINDS = ("with_customer", "with_commission_agent")
SUPPLIER_KINDS = ("with_supplier", "with_consignor")
CENT = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _accounting_currency() -> str:
    try:
        from beeone_app.company.settings import get_setting

        return get_setting("accounting_currency") or "UAH"
    except Exception:
        return "UAH"


def _organization(doc) -> str:
    if hasattr(doc, "get"):
        val = doc.get("organization") or doc.get("company")
        if val:
            return val
    return getattr(doc, "organization", None) or getattr(doc, "company", None) or ""


def _document_date(doc):
    if hasattr(doc, "get"):
        val = doc.get("posting_date") or doc.get("date")
        if val:
            return val
    val = getattr(doc, "posting_date", None) or getattr(doc, "date", None)
    if val:
        return val
    try:
        from frappe.beeone.registers import posting

        return posting.document_moment(doc).date
    except Exception:
        pass
    from frappe.utils import today

    return today()


def _extract_name(val) -> str | None:
    if not val:
        return None
    if isinstance(val, (tuple, list)) and len(val) >= 2:
        return str(val[1])
    if hasattr(val, "name"):
        return str(val.name)
    return str(val)


def _extract_doctype(val) -> str | None:
    if not val:
        return None
    if isinstance(val, (tuple, list)) and len(val) >= 2:
        return str(val[0])
    if hasattr(val, "doctype"):
        return str(val.doctype)
    return None


def _get_side_account(entry: dict, side: str | None) -> tuple[str | None, str]:
    """Find the settlement account and the side in `entry`."""
    side_str = str(side or "").strip().lower()
    norm = "dr" if side_str in ("dr", "debit", "дебет", "payable", "кредиторська") else (
        "cr" if side_str in ("cr", "credit", "кредит", "receivable", "дебіторська") else None
    )

    if norm:
        acc = entry.get(norm) or entry.get(f"account_{norm}")
        if acc:
            return str(acc), norm

    # Auto-detect from entry keys
    for candidate in ("cr", "dr"):
        acc = entry.get(candidate) or entry.get(f"account_{candidate}")
        if acc:
            return str(acc), candidate

    if entry.get("account"):
        return str(entry["account"]), "cr"

    return None, norm or "cr"


def _get_subconto(entry: dict, side: str) -> dict:
    other = "cr" if side == "dr" else "dr"
    for key in (
        f"{side}_subconto",
        f"subconto_{side}",
        "subconto",
        f"{other}_subconto",
        f"subconto_{other}",
    ):
        val = entry.get(key)
        if isinstance(val, dict):
            return dict(val)
    return {}


def _get_currency(entry: dict, side: str, subconto: dict, doc) -> str | None:
    other = "cr" if side == "dr" else "dr"
    for key in (f"currency_{side}", "currency", f"currency_{other}"):
        val = entry.get(key)
        if val:
            return str(val)

    contract = subconto.get("contract") or subconto.get("Д") or entry.get("contract")
    if not contract and hasattr(doc, "get"):
        contract = doc.get("contract")
    if not contract:
        contract = getattr(doc, "contract", None)

    if contract:
        if isinstance(contract, dict):
            return contract.get("settlement_currency")
        if hasattr(contract, "settlement_currency"):
            return contract.settlement_currency
        try:
            return frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
        except Exception:
            pass

    if hasattr(doc, "get") and doc.get("currency"):
        return str(doc.get("currency"))
    return getattr(doc, "currency", None)


def _get_currency_amount(entry: dict, side: str) -> Decimal:
    other = "cr" if side == "dr" else "dr"
    for key in (
        f"currency_amount_{side}",
        "currency_amount",
        "amount_currency",
        f"currency_amount_{other}",
        "amount_cur",
        "cur_amount",
    ):
        val = entry.get(key)
        if val is not None:
            return abs(_d(val))
    return Decimal(0)


def _is_advance(entry: dict, account: str, subconto: dict) -> bool:
    settlement_type = str(
        entry.get("settlement_type") or entry.get("type") or entry.get("kind") or ""
    ).strip().lower()
    if settlement_type in ("advance", "аванс"):
        return True

    acc_str = str(account or "")
    if any(acc_str.startswith(adv) for adv in ADVANCE_ACCOUNTS):
        return True

    # An advance movement does not settle a previous debt document
    settlement_doc = subconto.get("settlement_document") or subconto.get("ДР") or entry.get("settlement_document")
    if not settlement_doc:
        return True

    return False


def _find_balance_row(rows: list[dict], settlement_doc_name: str | None, currency: str | None) -> dict | None:
    if not rows:
        return None

    if settlement_doc_name:
        for r in rows:
            subs = [str(s) for s in (r.get("subs") or []) if s]
            matches_doc = any(
                s == settlement_doc_name or s.endswith(f"|{settlement_doc_name}")
                for s in subs
            )
            if matches_doc:
                if currency and r.get("currency") and r.get("currency") != currency:
                    continue
                return r

    matching_cur = [r for r in rows if not r.get("currency") or not currency or r.get("currency") == currency]
    if len(matching_cur) == 1:
        return matching_cur[0]

    if len(rows) == 1:
        return rows[0]

    return None


def _determine_is_receivable(
    account: str,
    matched_row: dict | None,
    contract: str | None,
    debt_side: str | None,
) -> bool:
    if matched_row:
        amount = _d(matched_row.get("amount"))
        if amount > 0 or (matched_row.get("debit", 0) > matched_row.get("credit", 0)):
            return True
        if amount < 0 or (matched_row.get("credit", 0) > matched_row.get("debit", 0)):
            return False

    acc_str = str(account or "")
    if any(acc_str.startswith(p) for p in RECEIVABLE_PREFIXES):
        return True
    if any(acc_str.startswith(p) for p in PAYABLE_PREFIXES):
        return False

    if contract:
        try:
            kind = frappe.db.get_value("Counterparty Contract", contract, "contract_kind")
            if kind in CUSTOMER_KINDS:
                return True
            if kind in SUPPLIER_KINDS:
                return False
        except Exception:
            pass

    side_str = str(debt_side or "").strip().lower()
    if side_str in ("receivable", "дебіторська", "cr", "credit", "кредит"):
        return True
    if side_str in ("payable", "кредиторська", "dr", "debit", "дебет"):
        return False

    return True


def settlement_difference(doc, entry, debt_side: str | None = None) -> dict | list[dict] | None:
    """FX difference on settlement under a foreign currency contract (BUH-203, A5).

    Returns an entry dict if an exchange difference arises, or None if no difference / UAH / advance.
    If a list of entries is passed, returns a list of difference entries.
    """
    if not doc or not entry:
        return None

    if isinstance(entry, list):
        results = [settlement_difference(doc, item, debt_side) for item in entry]
        return [r for r in results if r is not None]

    account, side = _get_side_account(entry, debt_side)
    if not account:
        return None

    subconto = _get_subconto(entry, side)
    if _is_advance(entry, account, subconto):
        return None

    currency = _get_currency(entry, side, subconto, doc)
    base_currency = _accounting_currency()
    if not currency or currency == base_currency:
        return None

    settlement_doc = subconto.get("settlement_document") or subconto.get("ДР") or entry.get("settlement_document")
    settlement_doc_name = _extract_name(settlement_doc)
    if not settlement_doc_name:
        return None

    org = _organization(doc)
    on_date = _document_date(doc)

    rows = entry_balances(org, [account], on_date)
    matched_row = _find_balance_row(rows, settlement_doc_name, currency)
    if not matched_row:
        return None

    balance_amount = _d(matched_row.get("amount"))
    balance_cur_amount = _d(matched_row.get("currency_amount"))
    debt_base_total = abs(_round(balance_amount))
    debt_cur_total = abs(balance_cur_amount)

    paid_cur = _get_currency_amount(entry, side)
    paid_base = _round(_d(entry.get("amount")))

    if not debt_cur_total or not paid_cur:
        return None

    if paid_cur == debt_cur_total:
        debt_valuation = debt_base_total
    else:
        debt_valuation = _round(paid_cur * debt_base_total / debt_cur_total)

    contract = _extract_name(subconto.get("contract") or subconto.get("Д") or entry.get("contract"))
    is_receivable = _determine_is_receivable(account, matched_row, contract, debt_side)

    if is_receivable:
        diff = paid_base - debt_valuation
    else:
        diff = debt_valuation - paid_base

    if diff == 0:
        return None

    diff_amount = _round(abs(diff))
    if diff_amount == 0:
        return None

    gain = diff > 0
    if gain:
        account_dr = account
        account_cr = GAIN_ACCOUNT
        subconto_dr = dict(subconto)
        subconto_cr = {}
    else:
        account_dr = LOSS_ACCOUNT
        account_cr = account
        subconto_dr = {}
        subconto_cr = dict(subconto)

    diff_entry = {
        "account_dr": account_dr,
        "account_cr": account_cr,
        "dr": account_dr,
        "cr": account_cr,
        "subconto_dr": subconto_dr,
        "subconto_cr": subconto_cr,
        "dr_subconto": subconto_dr,
        "cr_subconto": subconto_cr,
        "subconto": dict(subconto),
        "amount": diff_amount,
        "currency_dr": currency,
        "currency_cr": currency,
        "currency_amount_dr": Decimal("0"),
        "currency_amount_cr": Decimal("0"),
        "currency_amount": Decimal("0"),
        "content": CONTENT,
        "rule_code": RULE_CODE,
    }

    return diff_entry


def settlement_differences(doc, entries: list[dict], debt_side: str | None = None) -> list[dict]:
    """Helper for multiple entries: returns difference entries for all debt entries."""
    if not isinstance(entries, list):
        entries = [entries]
    results = [settlement_difference(doc, e, debt_side) for e in entries]
    return [r for r in results if r is not None]
