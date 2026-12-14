# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules for Service Act and Customer Return: АВР-1…АВР-4, ПП-1…ПП-4 (BUH-213).

Source of truth:
- docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › продажі (АВР, ПП)»)
- tasks/бухоблік/BUH-213-service-act-customer-return.md

Rules:
- АВР-1: Дт РО(розрахунки, Д) (К; Д; ДР = цей акт) Кт РО(дохід, Н) (НГ) — row total with VAT, ТЧ «Послуги».
- АВР-2: Дт РО(аванси, Д) Кт РО(розрахунки, Д) — advance offset, register «Розрахунки з покупцями».
- АВР-3: (VAT payer) Дт РО(дохід, Н) (НГ) Кт 643 (К; ДР) — row VAT.
- АВР-4: no entries. The cost of works is not posted by the act (the step К3 of the period closing closes 23 on 903).
- ПП-1: (month of return = month of sale) Дт РО(дохід, Н) (НГ) Кт РО(розрахунки, Д) (К; Д; ДР = sales document),
  row total with VAT, no negative amounts.
- ПП-2: (other month) Дт 704 (НГ) Кт РО(розрахунки, Д) (К; Д; ДР), row total with VAT.
- ПП-3: (VAT payer) Дт 643 (К; ДР = sales document) Кт РО(дохід, Н) (НГ) in the same month, Кт 704 (НГ) in another, row VAT.
- ПП-4: (stock rows) red storno of ВН-4: Дт РО(собівартість, Н) (НГ) Кт РО(запаси, Н, С) (Н; С) on minus the cost of the
  return, minus the quantity on the credit side; with the policy «партіями при проведенні» the cost is the one of the base
  shipment. The storno opens a ledger batch — the return itself (`batches`, T-2822), the next sale writes it off.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings.amounts import to_base
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.postings.vat_flags import is_vat_payer
from beeone_app.ledger.resolver import account_for

ACT = "Service Act"
RETURN = "Customer Return"
SALES_DOCTYPE = "Sales Shipment"
OTHER_MONTH_ACCOUNT = "704"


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


def _item_category(item):
    return frappe.db.get_value("Item", item, "category") if item else None


def _settlement_currency(doc):
    """The settlement currency of the contract when it is foreign, else None."""
    currency = frappe.db.get_value("Counterparty Contract", doc.contract, "settlement_currency") if doc.contract else None
    return currency if currency and currency != _accounting_currency() else None


def _settlements(doc, document):
    """Settlements account of the contract and its subconto (К; Д; ДР = ``document``) as ``(account, subconto, currency)``."""
    currency = _settlement_currency(doc)
    account = account_for("settlements", doc.organization, contract=doc.contract, currency=bool(currency)).account
    subconto = build(account, counterparty=doc.counterparty, contract=doc.contract, settlement_document=document)
    return account, subconto, currency


def _revenue(doc, item):
    account = account_for("revenue", doc.organization, obj=item).account
    return account, build(account, item_category=_item_category(item))


def _row_total(doc, row) -> Decimal:
    total = _d(_field(row, "total"))
    if total:
        return total
    amount, vat = _d(_field(row, "amount")), _d(_field(row, "vat_amount"))
    return amount if doc.get("amount_includes_vat") else amount + vat


def _base(doc, amount) -> Decimal:
    return to_base(amount, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, _accounting_currency())


def _vat_applies(doc) -> bool:
    return is_vat_payer(doc.organization, doc.posting_date) and doc.get("vat_taxation") not in ("not_taxable", "export")


def _tax_subconto(doc, account, document):
    return build(account, counterparty=doc.counterparty, settlement_document=document)


# ---------------------------------------------------------------- Service Act


def _act_bases(doc) -> dict:
    """{row idx: amount with VAT in the accounting currency} of АВР-1 (А3, T-2823): the rounding difference of the act goes
    to the largest row; the part offset against an advance of a foreign-currency contract is at the rate of the advance."""
    from beeone_app.ledger.postings import common

    parts = [
        (int(_field(row, "idx") or 0), _row_total(doc, row))
        for row in doc.get("services") or []
        if _field(row, "item") and _row_total(doc, row) > 0
    ]
    return common.allocate(doc, "АВР-1", parts, register="Customer Settlements")


def _absorbed_by_rows(doc) -> dict:
    """{row idx: the part of the row (without VAT) covered by the revenue recognized by the degree of completion}: the rows
    take it in their order (`services_deferred_income.absorbed_by_act`)."""
    from beeone_app.ledger.postings import common
    from beeone_app.ledger.postings.services_deferred_income import absorbed_by_act

    flags = getattr(doc, "flags", None)
    cache = flags.get("ledger_absorbed") if flags is not None else None
    if cache is not None:
        return cache
    left = absorbed_by_act(doc)
    result = {}
    for row in doc.get("services") or []:
        if left <= 0:
            break
        total = _row_total(doc, row)
        if not _field(row, "item") or total <= 0:
            continue
        net = common.base(doc, total - _d(_field(row, "vat_amount")))
        part = min(net, left)
        result[int(_field(row, "idx") or 0)] = part
        left -= part
    if flags is not None:
        flags.ledger_absorbed = result
    return result


@rule("АВР-1", ACT, source="table:services")
def rule_avr_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    total = _row_total(doc, row)
    if not row or not _field(row, "item") or total <= 0:
        return []
    dr, dr_subconto, currency = _settlements(doc, (doc.doctype, doc.name))
    cr, cr_subconto = _revenue(doc, _field(row, "item"))
    amount = _act_bases(doc).get(int(_field(row, "idx") or 0), _base(doc, total))
    # П(С)БО 15 п. 10 (T-2867): the revenue already recognized by the degree of completion is not posted again
    amount -= _absorbed_by_rows(doc).get(int(_field(row, "idx") or 0), Decimal(0))
    if amount <= 0:
        return []
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": amount,
        "content": "Дохід від робіт і послуг",
    }
    if currency:
        entry["currency_dr"] = currency
        entry["currency_amount_dr"] = total
    return [entry]


def _when_advance(ctx: PostingContext) -> bool:
    row = ctx.row
    kind = str(_field(row, "settlement_type") or "").strip().lower() if row else ""
    return kind in ("advance", "аванс")


@rule("АВР-2", ACT, source="register:Customer Settlements", when=_when_advance)
def rule_avr_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = abs(_d(_field(row, "amount")))
    if amount <= 0:
        return []
    currency = _settlement_currency(doc)
    dr = account_for("advances", doc.organization, contract=doc.contract, currency=bool(currency)).account
    pair_doc, pair_name = _field(row, "settlement_document_type"), _field(row, "settlement_document")
    dr_subconto = build(
        dr,
        counterparty=_field(row, "counterparty") or doc.counterparty,
        contract=_field(row, "contract") or doc.contract,
        settlement_document=(pair_doc, pair_name) if pair_doc and pair_name else None,
    )
    cr, cr_subconto, _currency = _settlements(doc, (doc.doctype, doc.name))
    if dr == cr:
        return []  # аванси на рахунку розрахунків (як у 1С УТП): залік не проводиться
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": amount,
        "content": "Залік авансу покупця",
    }
    if currency:
        in_currency = abs(_d(_field(row, "amount_currency")))
        entry.update(
            currency_dr=currency, currency_amount_dr=in_currency, currency_cr=currency, currency_amount_cr=in_currency
        )
    return [entry]


def _when_act_vat(ctx: PostingContext) -> bool:
    return _vat_applies(ctx.doc)


@rule("АВР-3", ACT, source="table:services", when=_when_act_vat)
def rule_avr_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    vat = _d(_field(row, "vat_amount"))
    if not row or not _field(row, "item") or vat <= 0:
        return []
    dr, dr_subconto = _revenue(doc, _field(row, "item"))
    # як у 1С (T-2717): ПДВ першої події — Кт 6432, покритий передоплатою — Кт 6431
    from beeone_app.vat import first_event_1c as fe

    from beeone_app.ledger.postings import common

    rows = [r for r in doc.get("services") or [] if _d(_field(r, "vat_amount")) > 0]
    split = fe.row_parts(doc, rows)
    first, rest = split.get(int(_field(row, "idx") or 0), (vat, Decimal(0)))
    accounts = (fe.account("6432", "643"), fe.account("6431", "643"))
    parts = []
    for other in rows:
        if not _field(other, "item"):
            continue
        pair = split.get(int(_field(other, "idx") or 0), (_d(_field(other, "vat_amount")), Decimal(0)))
        parts += [((int(_field(other, "idx") or 0), code), value) for code, value in zip(accounts, pair)]
    # А3 (T-2823): the rounding difference of the act goes to the largest part
    bases = common.allocate(doc, "АВР-3", parts)
    out = []
    for code, amount in zip(accounts, (first, rest)):
        if amount:
            out.append({
                "dr": dr,
                "dr_subconto": dr_subconto,
                "cr": code,
                "cr_subconto": _tax_subconto(doc, code, (doc.doctype, doc.name)),
                "amount": bases.get((int(_field(row, "idx") or 0), code), _base(doc, amount)),
                "content": "ПДВ з доходу",
            })
    return out


# АВР-4: the act posts no cost of works (docs: Рішення акт не має ТЧ «Матеріали» і рухів регістра «Запаси»), so no rule is registered.


# ---------------------------------------------------------------- Customer Return


def _sales_document(doc) -> tuple[str, str]:
    """The sales document the return refers to; the return itself when it has no basis."""
    base = doc.get("base_shipment")
    return (SALES_DOCTYPE, base) if base else (doc.doctype, doc.name)


def _same_month(doc) -> bool:
    """Whether the return is in the month of the sale. A return without a sales document is a deduction of another month."""
    base = doc.get("base_shipment")
    sold = frappe.db.get_value(SALES_DOCTYPE, base, "posting_date") if base else None
    if not sold:
        return False
    sold, returned = frappe.utils.getdate(sold), frappe.utils.getdate(doc.posting_date)
    return (sold.year, sold.month) == (returned.year, returned.month)


def _income_side(doc, item):
    """Account of the income that the return reduces: ``РО(дохід, Н)`` in the sales month, 704 in another."""
    if _same_month(doc):
        return _revenue(doc, item)
    return OTHER_MONTH_ACCOUNT, build(OTHER_MONTH_ACCOUNT, item_category=_item_category(item))


def _when_from_customer(ctx: PostingContext) -> bool:
    return (ctx.doc.get("operation_kind") or "from_customer") == "from_customer"


def _return_entry(ctx: PostingContext, content: str) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    total = _row_total(doc, row)
    if not row or not _field(row, "item") or total <= 0:
        return []
    dr, dr_subconto = _income_side(doc, _field(row, "item"))
    cr, cr_subconto, currency = _settlements(doc, _sales_document(doc))
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": _base(doc, total),
        "content": content,
    }
    if currency:
        entry["currency_cr"] = currency
        entry["currency_amount_cr"] = total
    return [entry]


def _when_pp_1(ctx: PostingContext) -> bool:
    return _when_from_customer(ctx) and _same_month(ctx.doc)


def _when_pp_2(ctx: PostingContext) -> bool:
    return _when_from_customer(ctx) and not _same_month(ctx.doc)


@rule("ПП-1", RETURN, source="table:inventory", when=_when_pp_1)
def rule_pp_1(ctx: PostingContext) -> list[dict]:
    return _return_entry(ctx, "Повернення доходу (той самий місяць)")


@rule("ПП-2", RETURN, source="table:inventory", when=_when_pp_2)
def rule_pp_2(ctx: PostingContext) -> list[dict]:
    return _return_entry(ctx, "Вирахування з доходу (повернення)")


def _when_pp_3(ctx: PostingContext) -> bool:
    return _when_from_customer(ctx) and _vat_applies(ctx.doc)


@rule("ПП-3", RETURN, source="table:inventory", when=_when_pp_3)
def rule_pp_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    vat = _d(_field(row, "vat_amount"))
    if not row or not _field(row, "item") or vat <= 0:
        return []
    cr, cr_subconto = _income_side(doc, _field(row, "item"))
    # як у 1С (рішення користувача 2026-12-03, T-2723): червоне сторно ВН-3 — Дт доходу Кт 643 від'ємною сумою
    return [
        {
            "dr": cr,
            "dr_subconto": cr_subconto,
            "cr": "643",
            "cr_subconto": _tax_subconto(doc, "643", _sales_document(doc)),
            "amount": -_base(doc, vat),
            "content": "ПДВ при поверненні (сторно)",
        }
    ]


@rule("ПП-4", RETURN, source="register:Stock")
def rule_pp_4(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    qty, cost = _d(_field(row, "qty")), _d(_field(row, "amount"))
    # only the receipt of the return: the movements of the register carry the cost estimate of А10; a zero cost keeps the
    # quantity (T-2822)
    if not row or qty <= 0 or cost < 0:
        return []
    item = _field(row, "item")
    warehouse = _field(row, "warehouse") or doc.get("warehouse")
    stock = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    expense = account_for("cost_of_sales", doc.organization, obj=item).account
    from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

    if ledger_cost_on_posting(doc):
        cost = _shipment_cost(doc, stock, item, qty) or cost
    # як у 1С (рішення користувача 2026-12-03, T-2723): червоне сторно ВН-4 — Дт 902 Кт запасів від'ємною сумою
    return [
        {
            "dr": expense,
            "dr_subconto": build(expense, item_category=_item_category(item)),
            "cr": stock,
            "cr_subconto": build(stock, item=item, warehouse=warehouse),
            "amount": -cost,
            "qty_cr": -float(qty),
            "content": "Повернення собівартості (сторно)",
        }
    ]


def _shipment_cost(doc, stock, item, qty):
    """Собівартість повернення — за ціною списання товару відвантаженням, на яке посилається повернення (як партія 1С)."""
    base = doc.get("base_shipment")
    if not base:
        return None
    slots = " or ".join(f"(subconto_cr_kind_{i} = 'item' and subconto_cr_{i} = %(item)s)" for i in (1, 2, 3))
    row = frappe.db.sql(
        f"""select coalesce(sum(amount), 0), coalesce(sum(qty_cr), 0) from `tabLedger Entry`
        where registrar_type = %(doctype)s and registrar = %(name)s and account_cr = %(stock)s and ({slots})""",
        {"doctype": SALES_DOCTYPE, "name": base, "stock": stock, "item": item},
    )[0]
    amount, sold = _d(row[0]), _d(row[1])
    if not sold:
        return None
    return (amount * qty / sold).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
