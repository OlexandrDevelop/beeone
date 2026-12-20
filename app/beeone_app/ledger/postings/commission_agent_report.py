# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules for Commission Agent Report: ЗКН-1…ЗКН-6 (BUH-214).

Source of truth:
- docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › продажі (ЗКН)»)
- tasks/бухоблік/BUH-214-commission-agent-report.md
- docs/продажі/звіт-комісіонера.md

Rules:
- ЗКН-1: Revenue from sale through commission agent:
  Дт РО(розрахунки, Д) (К=комісіонер; Д; ДР=звіт) Кт РО(дохід, Н) (НГ)
  Amount: sale total with VAT (сума продажу з ПДВ), source: ТЧ «Запаси» (table:inventory).
  Content: «Дохід від продажу через комісіонера».
  Date (T-3049, П(С)БО 15 п. 8): `shipment_date` of the row, as ЗКН-2; a row without it takes the date of the report.
- ЗКН-2: VAT on sales (VAT payer only):
  Дт РО(дохід, Н) (НГ) Кт 6432 (first event) / 6431 (covered by a prepayment) (К; ДР), as ВН-3
  Amount: VAT of the row (ПДВ продажу), source: ТЧ (table:inventory).
  Content: «ПДВ з доходу».
  Date (T-3049, ПКУ ст. 187.1, 189.4): the entry is dated by `shipment_date` of the row (the shipment to the buyer by the
  commission agent — the first event), not by the date of the report; a row without it takes the date of the report.
- ЗКН-3: Cost of goods sold by commission agent:
  Дт РО(собівартість, Н) (НГ) Кт РО(запаси на комісії, Н) (Н; К)
  Amount: cost of goods sold (собівартість проданих), qty: qty_cr.
  Source: Рег «Запаси на комісії» (register:Consignment Stock).
  Content: «Собівартість товарів, проданих комісіонером».
- ЗКН-4: Commission expense (when commission > 0):
  Дт 93 (СДВ=стаття «Комісійна винагорода (витрата)», commission_expense; П) Кт РО(розрахунки, Д) (К; Д; ДР)
  Amount: commission without VAT (винагорода без ПДВ), source: Ш (header).
  Content: «Винагорода комісіонера».
- ЗКН-5: VAT on commission (when VAT payer and VAT on commission != 0):
  Дт 644 (К; ДР) Кт РО(розрахунки, Д) (К; Д; ДР)
  Amount: VAT on commission (ПДВ винагороди), source: Ш (header).
  Content: «ПДВ з винагороди комісіонера».
- ЗКН-6: Advance offset from commission agent:
  Дт РО(аванси, Д) Кт РО(розрахунки, Д)
  Amount: advance offset amount, source: Рег «Розрахунки з покупцями» (register:Customer Settlements).
  Content: «Залік авансу».
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings.amounts import to_base
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.postings.vat_flags import is_vat_payer
from beeone_app.ledger.resolver import account_for

DOCTYPE = "Commission Agent Report"
CENT = Decimal("0.01")
COMMISSION_EXPENSE = "commission_expense"


def _d(val) -> Decimal:
    return Decimal(str(val or 0))


def _field(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def _accounting_currency() -> str:
    return get_setting("accounting_currency") or "UAH"


def _contract_values(contract: str | None) -> dict:
    if not contract:
        return {}
    return frappe.db.get_value(
        "Counterparty Contract", contract, ["contract_kind", "settlement_currency"], as_dict=True
    ) or {}


def _item_category(item: str | None) -> str | None:
    if not item:
        return None
    return frappe.db.get_value("Item", item, "category")


def _income_expense_item(predefined_id: str) -> str:
    name = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})
    if not name and frappe.db.exists("Income Expense Item", predefined_id):
        name = predefined_id
    return name or predefined_id


def _commission_amount(doc) -> Decimal:
    val = doc.get("commission_amount")
    if val is not None and str(val) != "":
        return _d(val)
    return sum((_d(row.get("row_commission_amount")) for row in (doc.get("inventory") or [])), Decimal(0))


def _agent_is_vat_payer(doc) -> bool:
    """The agent is a VAT payer when it has an ITN (the ITN is assigned to VAT payers only)."""
    if not doc.get("counterparty"):
        return False
    return bool(frappe.db.get_value("Counterparty", doc.counterparty, "itn"))


def _vat_share(doc) -> Decimal:
    """Share of VAT in the commission (VAT included): rate / (100 + rate) of the agent's tax invoice, else of the rows.

    1. The submitted incoming tax invoice of the agent for this report (its VAT / (base + VAT));
    2. the rows of the report: Σ VAT / Σ total (its rate or the mix of rates);
    3. no data: the standard rate 20 % (20 / 120).
    """
    if doc.get("name") and frappe.db.table_exists("Incoming Tax Invoice"):
        invoice = frappe.db.get_value(
            "Incoming Tax Invoice",
            {"purchase_document_type": DOCTYPE, "purchase_document": doc.name, "counterparty": doc.counterparty, "docstatus": 1},
            ["total_base", "total_vat"],
            as_dict=True,
        )
        if invoice and _d(invoice.total_base) + _d(invoice.total_vat) > 0:
            return _d(invoice.total_vat) / (_d(invoice.total_base) + _d(invoice.total_vat))
    rows = doc.get("inventory") or []
    total = sum((_d(_field(r, "total")) for r in rows), Decimal(0))
    if total > 0:
        vat = sum((_d(_field(r, "vat_amount")) for r in rows), Decimal(0))
        return vat / total
    return Decimal(20) / Decimal(120)


def _commission_parts(doc) -> tuple[Decimal, Decimal]:
    """Return (commission_net, commission_vat) in accounting currency; no VAT for a non-payer agent or a zero rate."""
    return tuple(_split(doc, base=True))


def _commission_parts_currency(doc) -> tuple[Decimal, Decimal]:
    """(commission_net, commission_vat) in the currency of the document (the settlement currency of the contract)."""
    return tuple(_split(doc, base=False))


def _split(doc, base: bool) -> tuple[Decimal, Decimal]:
    base_currency = _accounting_currency()
    total = _commission_amount(doc)
    if total <= 0:
        return Decimal(0), Decimal(0)
    vat = Decimal(0)
    if (
        is_vat_payer(doc.organization, doc.posting_date)
        and doc.get("vat_taxation") not in ("not_taxable", "export")
        and _agent_is_vat_payer(doc)
    ):
        vat = (total * _vat_share(doc)).quantize(CENT, rounding=ROUND_HALF_UP)
    net = total - vat
    if not base:
        return net, vat
    total_base = to_base(total, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, base_currency)
    if total_base <= 0:
        return Decimal(0), Decimal(0)
    vat_base = to_base(vat, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, base_currency)
    return total_base - vat_base, vat_base


# ---------------------------------------------------------------- ЗКН-1: Revenue


@rule("ЗКН-1", DOCTYPE, source="table:inventory")
def rule_zkn_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = _field(row, "item")
    if not row or not item:
        return []

    total = _d(_field(row, "total"))
    if total == 0:
        amount = _d(_field(row, "amount"))
        vat_amount = _d(_field(row, "vat_amount"))
        total = amount if doc.get("amount_includes_vat") else amount + vat_amount
    if total <= 0:
        return []

    base_currency = _accounting_currency()
    values = _contract_values(doc.contract)
    contract_currency = values.get("settlement_currency")
    foreign = bool(contract_currency and contract_currency != base_currency)

    account_dr = account_for("settlements", doc.organization, contract=doc.contract, currency=foreign).account
    subconto_dr = build(
        account_dr,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )

    account_cr = account_for("revenue", doc.organization, obj=item).account
    subconto_cr = build(
        account_cr,
        item_category=_item_category(item),
    )

    amount_base = to_base(total, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, base_currency)
    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": amount_base,
        "content": "Дохід від продажу через комісіонера",
    }
    date = _shipment_date(doc, row)
    if date:
        entry["date"] = date  # revenue is recognized when the risks pass to the buyer — on the shipment (П(С)БО 15 п. 8)
    if foreign:
        entry["currency_dr"] = contract_currency
        entry["currency_amount_dr"] = total
    return [entry]


# ---------------------------------------------------------------- ЗКН-2: VAT on sales


def _when_zkn_2(ctx: PostingContext) -> bool:
    doc = ctx.doc
    if not is_vat_payer(doc.organization, _shipment_date(doc, ctx.row) or doc.posting_date):
        return False
    if doc.get("vat_taxation") in ("not_taxable", "export"):
        return False
    return True


@rule("ЗКН-2", DOCTYPE, source="table:inventory", when=_when_zkn_2)
def rule_zkn_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = _field(row, "item")
    if not row or not item:
        return []

    vat_amount = _d(_field(row, "vat_amount"))
    if vat_amount <= 0:
        return []

    base_currency = _accounting_currency()
    account_dr = account_for("revenue", doc.organization, obj=item).account
    subconto_dr = build(
        account_dr,
        item_category=_item_category(item),
    )

    # як у ВН-3 (T-2717, vat/first_event_1c.py): ПДВ першої події — Кт 6432, ПДВ, покритий передоплатою комітента
    # (її першою подією), — Кт 6431
    from beeone_app.vat import first_event_1c as fe

    rows = [r for r in doc.get("inventory") or [] if _d(_field(r, "vat_amount")) > 0]
    first, rest = _row_parts(doc, rows).get(int(_field(row, "idx") or 0), (vat_amount, Decimal(0)))
    out = []
    date = _shipment_date(doc, row)
    for code, amount in ((fe.account("6432", "643"), first), (fe.account("6431", "643"), rest)):
        if amount <= 0:
            continue
        out.append(
            {
                "dr": account_dr,
                "dr_subconto": subconto_dr,
                "cr": code,
                "cr_subconto": build(code, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
                "amount": to_base(amount, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, base_currency),
                "content": "ПДВ з доходу",
                **({"date": date} if date else {}),
            }
        )
    return out


def _shipment_date(doc, row):
    """Date of the first event of the row (ПКУ ст. 187.1) when it differs from the date of the report, else None."""
    from frappe.utils import getdate

    value = _field(row, "shipment_date")
    if not value or getdate(value) == getdate(doc.get("posting_date")):
        return None
    return getdate(value)


def _event_first_vat(doc, vat_total: Decimal) -> Decimal:
    """VAT of the report that is the first event: the part of the sale not covered by earlier payments of the deal."""
    from beeone_app.vat import first_event_1c as fe

    amount = _d(doc.get("document_amount"))
    if amount <= 0 or not doc.get("contract"):
        return vat_total
    date, time = fe._moment(doc)
    order = fe.deal(doc.contract, None)
    prepaid = -fe.balance(
        "sale", doc.organization, doc.contract, order, date, time,
        events_inclusive=False, payments_inclusive=True, exclude=(doc.doctype, doc.name), returns=True,
    )
    covered = min(amount, max(prepaid, Decimal(0)))
    return (vat_total * (amount - covered) / amount).quantize(CENT, rounding=ROUND_HALF_UP)


def _row_parts(doc, rows) -> dict:
    """{idx: (first-event VAT, rest)}: the first-event VAT of the report is spread over the rows in order."""
    flags = getattr(doc, "flags", None)
    if flags is None:
        return _spread(doc, rows)
    cache = flags.get("zkn_first_event_rows") or {}
    key = tuple(int(_field(r, "idx") or 0) for r in rows)
    if key not in cache:
        cache[key] = _spread(doc, rows)
        flags.zkn_first_event_rows = cache
    return cache[key]


def _spread(doc, rows) -> dict:
    """The prepayment covers the earliest shipments first (by shipment date, then by row): the covered VAT goes to 6431,
    the rest is the first event of the shipment date (6432). The VAT First Event register takes the same parts."""
    total = sum((_d(_field(r, "vat_amount")) for r in rows), Decimal(0))
    left = _event_first_vat(doc, total)
    covered = total - left
    parts = {}
    for r in sorted(rows, key=lambda r: (str(_shipment_date(doc, r) or doc.get("posting_date")), int(_field(r, "idx") or 0))):
        vat = _d(_field(r, "vat_amount"))
        under_prepayment = min(vat, covered)
        covered -= under_prepayment
        parts[int(_field(r, "idx") or 0)] = (vat - under_prepayment, under_prepayment)
    return parts


# ---------------------------------------------------------------- ЗКН-3: Cost of goods sold


@rule("ЗКН-3", DOCTYPE, source="register:Consignment Stock")
def rule_zkn_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    if not row:
        return []

    # Expense movements in Consignment Stock represent stock sold/written off
    qty_val = _d(_field(row, "qty"))
    amt_val = _d(_field(row, "amount"))
    direction = _field(row, "direction")
    if direction and direction != "expense" and qty_val >= 0 and amt_val >= 0:
        return []

    qty = abs(qty_val)
    cost = abs(amt_val)
    if cost == 0 and qty == 0:
        return []

    item = _field(row, "item")
    counterparty = _field(row, "counterparty") or doc.counterparty

    account_dr = account_for("cost_of_sales", doc.organization, obj=item).account
    subconto_dr = build(
        account_dr,
        item_category=_item_category(item),
    )

    account_cr = account_for("consigned_stock", doc.organization, obj=item).account
    subconto_cr = build(
        account_cr,
        item=item,
        counterparty=counterparty,
    )

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": cost,
        "qty_cr": float(qty) if qty else None,
        "content": "Собівартість товарів, проданих комісіонером",
    }
    return [entry]


# ---------------------------------------------------------------- ЗКН-4: Commission expense


def _when_zkn_4(ctx: PostingContext) -> bool:
    return _commission_amount(ctx.doc) > 0


@rule("ЗКН-4", DOCTYPE, source="header", when=_when_zkn_4)
def rule_zkn_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    net_base, _vat_base = _commission_parts(doc)
    if net_base <= 0:
        return []

    base_currency = _accounting_currency()
    values = _contract_values(doc.contract)
    contract_currency = values.get("settlement_currency")
    foreign = bool(contract_currency and contract_currency != base_currency)

    account_dr = "93"
    subconto_dr = build(
        account_dr,
        income_expense_item=_income_expense_item(COMMISSION_EXPENSE),
        department=doc.department,
    )

    account_cr = account_for("settlements", doc.organization, contract=doc.contract, currency=foreign).account
    subconto_cr = build(
        account_cr,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": net_base,
        "content": "Винагорода комісіонера",
    }
    if foreign:
        entry["currency_cr"] = contract_currency
        entry["currency_amount_cr"] = _commission_parts_currency(doc)[0]
    return [entry]


# ---------------------------------------------------------------- ЗКН-5: VAT on commission


def _when_zkn_5(ctx: PostingContext) -> bool:
    doc = ctx.doc
    if not is_vat_payer(doc.organization, doc.posting_date):
        return False
    if doc.get("vat_taxation") in ("not_taxable", "export"):
        return False
    _net_base, vat_base = _commission_parts(doc)
    return vat_base > 0


@rule("ЗКН-5", DOCTYPE, source="header", when=_when_zkn_5)
def rule_zkn_5(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    _net_base, vat_base = _commission_parts(doc)
    if vat_base <= 0:
        return []

    base_currency = _accounting_currency()
    values = _contract_values(doc.contract)
    contract_currency = values.get("settlement_currency")
    foreign = bool(contract_currency and contract_currency != base_currency)

    account_dr = "644"
    subconto_dr = build(
        account_dr,
        counterparty=doc.counterparty,
        settlement_document=(doc.doctype, doc.name),
    )

    account_cr = account_for("settlements", doc.organization, contract=doc.contract, currency=foreign).account
    subconto_cr = build(
        account_cr,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": vat_base,
        "content": "ПДВ з винагороди комісіонера",
    }
    if foreign:
        entry["currency_cr"] = contract_currency
        entry["currency_amount_cr"] = _commission_parts_currency(doc)[1]
    return [entry]


# ---------------------------------------------------------------- ЗКН-6: Advance offset


def _when_zkn_6(ctx: PostingContext) -> bool:
    row = ctx.row
    if not row:
        return False
    settlement_type = str(_field(row, "settlement_type") or "").strip().lower()
    return settlement_type in ("advance", "аванс")


def _settlement_pair(row) -> tuple[str, str] | None:
    doctype = _field(row, "settlement_document_type")
    name = _field(row, "settlement_document")
    return (doctype, name) if doctype and name else None


@rule("ЗКН-6", DOCTYPE, source="register:Customer Settlements", when=_when_zkn_6)
def rule_zkn_6(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = abs(_d(_field(row, "amount")))
    if amount <= 0:
        return []

    base_currency = _accounting_currency()
    values = _contract_values(doc.contract)
    contract_currency = values.get("settlement_currency")
    foreign = bool(contract_currency and contract_currency != base_currency)

    account_dr = account_for("advances", doc.organization, contract=doc.contract, currency=foreign).account
    subconto_dr = build(
        account_dr,
        counterparty=_field(row, "counterparty") or doc.counterparty,
        contract=_field(row, "contract") or doc.contract,
        settlement_document=_settlement_pair(row),
    )

    account_cr = account_for("settlements", doc.organization, contract=doc.contract, currency=foreign).account
    if account_cr == account_dr:
        return []  # аванси на рахунку розрахунків (як у 1С УТП): залік не проводиться
    subconto_cr = build(
        account_cr,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": amount,
        "content": "Залік авансу",
    }
    if foreign:
        amount_cur = abs(_d(_field(row, "amount_currency")))
        entry["currency_dr"] = contract_currency
        entry["currency_amount_dr"] = amount_cur
        entry["currency_cr"] = contract_currency
        entry["currency_amount_cr"] = amount_cur
    return [entry]
