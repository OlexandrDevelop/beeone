# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «пдв»: ПДВ-1…ПДВ-5 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › пдв»), А7.
Only the documents of this subsystem write the tax liabilities (Дт 643 Кт 641) and the tax credit (Дт 641 Кт 644); the sales
and purchase documents write only 643 / 644 against the income / the settlements, so the balance of 643 and 644 shows the
difference between the first event and the tax documents.

- Tax Invoice: ПДВ-1 shipment / summary of the month (the first event is the base document), ПДВ-2 prepayment (the payment).
- Tax Invoice Adjustment: ПДВ-3 the delta of VAT (a negative one is a storno).
- Incoming Tax Invoice: ПДВ-4 invoice / import registered in ЄРПН, ПДВ-5 the received adjustment. The credit is the VAT
  to be credited: full, a share, or none (`credit_kind`).
- ПДВ-6 (T-2821): the VAT without the right to the credit (`credit_kind` «none», the rest of «pro_rata») leaves 644 for the
  cost of the purchase (stock, capital investments, expenses of the rows of the purchase document) or, without such rows, for
  949 (ПКУ ст. 198.5, 199).
- СМ-5 (T-2821): Asset Disposal — the compensating liability of a liquidated / missing asset by the mark of the document
  (ст. 189.9, 198.5), the free transfer and the sale below the residual value — VAT from the minimum base (ст. 188.1).

The helpers of the compensating liability (Дт 949 Кт 643) and of the minimum base are shared by the stock and the sales rules.
The new entries are never made for a document carried over from 1С (`from_1c`): the parity of its entries stays.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build

INVOICE = "Tax Invoice"
ADJUSTMENT = "Tax Invoice Adjustment"
INCOMING = "Incoming Tax Invoice"
TAX_ACCOUNT = "641"
VAT_TAX = "vat"
OTHER_EXPENSES_ACCOUNT = "949"
PURCHASE_RECEIPT = "Purchase Receipt"
CUSTOMS = "Customs Import Declaration"
DISPOSAL = "Asset Disposal"
CENT = Decimal("0.01")
UTP_MAP = "utp_map"


# ---------------------------------------------------------------- shared helpers (T-2821)


def from_1c(doc) -> bool:
    """The document is carried over from 1С (the migration is posting it, or it is in `utp_map`): its entries are those of
    1С, so the entries added by T-2821 are not made for it (docs/бухоблік/паритет-проводок-1С.md)."""
    if frappe.flags.get("in_migration_utp"):
        return True
    if not doc.get("name"):
        return False
    exists = getattr(frappe.local, "utp_map_exists", None)
    if exists is None:
        exists = bool(frappe.db.sql("select 1 from information_schema.tables where table_name = %s", (UTP_MAP,)))
        frappe.local.utp_map_exists = exists
    if not exists:
        return False
    return bool(frappe.db.sql(f"select 1 from {UTP_MAP} where doctype = %s and docname = %s limit 1", (doc.doctype, doc.name)))


def vat_percent(vat_rate) -> Decimal:
    """The percent of a taxable VAT rate; an exempt rate, «не об'єкт» or no rate give 0."""
    if not vat_rate:
        return Decimal(0)
    values = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"], as_dict=True)
    if not values or values.vat_kind != "taxable":
        return Decimal(0)
    return c.d(values.rate)


def rate_of(doc, item=None, row_rate=None):
    """The VAT rate of the compensating liability / minimum base: the rate chosen on the document, the rate of the row, the
    rate of the item, the default rate of the settings."""
    from beeone_app.company.settings import get_setting

    rate = doc.get("compensating_vat_rate") or row_rate
    if not rate and item:
        rate = frappe.db.get_value("Item", item, "vat_rate")
    return rate or get_setting("default_vat_rate")


def vat_of(base: Decimal, vat_rate) -> Decimal:
    return (c.d(base) * vat_percent(vat_rate) / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)


def _settlement_document(doctype, name):
    """The document as the subconto «Документ розрахунків» when the kind allows its DocType, else none."""
    kind = frappe.get_cached_doc("Subconto Kind", "settlement_document") if frappe.db.exists("Subconto Kind", "settlement_document") else None
    allowed = [part.strip() for part in re.split(r"[,\n]", (kind.allowed_doctypes if kind else "") or "") if part.strip()]
    return (doctype, name) if doctype in allowed else None


def other_expenses_debit(doc, department=None) -> tuple[str, dict]:
    item = c.predefined_item("other_expenses")
    return OTHER_EXPENSES_ACCOUNT, c.lenient(OTHER_EXPENSES_ACCOUNT, income_expense_item=item, department=department)


def liability_on_expenses(doc, vat: Decimal, content: str, *, department=None, counterparty=None, line=None) -> list[dict]:
    """Дт 949 (СДВ = «Інші витрати») Кт 643 (К; ДР = цей документ): the compensating liability (ст. 198.5) or the VAT from
    the minimum base (ст. 188.1). The liability waits on 643 for its tax invoice «на себе» (T-2836), as the VAT of a shipment
    does. `line` (`base`, `vat_rate`, `item` / `asset`, `qty`, `reason`) is not written to the ledger: the row of the tax invoice
    «на себе» is built from it (`self_vat_lines`)."""
    if not vat:
        return []
    dr, dr_subconto = other_expenses_debit(doc, department)
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": c.VAT_LIABILITY,
            "cr_subconto": c.lenient(
                c.VAT_LIABILITY,
                counterparty=counterparty or doc.get("counterparty"),
                settlement_document=_settlement_document(doc.doctype, doc.name),
            ),
            "amount": vat,
            "content": content,
            "vat_line": line,
        }
    ]


def _line(base, vat_rate, *, item=None, asset=None, qty=None, reason=None) -> dict:
    return {"base": c.d(base), "vat_rate": vat_rate, "item": item, "asset": asset, "qty": qty, "reason": reason}


def compensating_applies(doc) -> bool:
    """The mark «Нараховувати компенсуюче ПЗ» of a document of a VAT payer that is not carried over from 1С."""
    return bool(doc.get("compensating_vat")) and c.payer(doc) and not from_1c(doc)


def warn(doc, message: str) -> None:
    """A warning of the posting, once per document and message."""
    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
    shown = flags.get("t2821_warnings") or set()
    if message in shown:
        return
    shown.add(message)
    flags.t2821_warnings = shown
    frappe.msgprint(message, indicator="orange", alert=True)


def _vat_tax() -> str | None:
    return frappe.db.get_value("Tax Kind", {"code": VAT_TAX}) or (VAT_TAX if frappe.db.exists("Tax Kind", VAT_TAX) else None)


def _document(doc, type_field: str, name_field: str) -> tuple[str, str]:
    """The settlement document of the entry: the document the tax invoice refers to, else the invoice itself."""
    if doc.get(type_field) and doc.get(name_field):
        return doc.get(type_field), doc.get(name_field)
    for row in doc.get("bases") or []:
        if c.field(row, "document_type") and c.field(row, "document"):
            return c.field(row, "document_type"), c.field(row, "document")
    return doc.doctype, doc.name


def _liability(doc, amount: Decimal, document, content: str) -> list[dict]:
    if amount == 0:
        return []
    return [
        {
            "dr": c.VAT_LIABILITY,
            "dr_subconto": build(c.VAT_LIABILITY, counterparty=doc.get("counterparty"), settlement_document=document),
            "cr": TAX_ACCOUNT,
            "cr_subconto": build(TAX_ACCOUNT, tax_kind=_vat_tax()),
            "amount": amount,
            "content": content,
        }
    ]


def _payer(doc) -> bool:
    return c.payer(doc)


@rule(
    "ПДВ-1", INVOICE, when=lambda ctx: c.kind(ctx.doc) in ("shipment", "summary_month") and _payer(ctx.doc) and not is_self_invoice(ctx.doc)
)
def rule_pdv_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("total_vat")), _document(doc, "base_document_type", "base_document"), "Податкове зобов'язання з ПДВ")


@rule("ПДВ-2", INVOICE, when=lambda ctx: c.kind(ctx.doc) == "prepayment" and _payer(ctx.doc))
def rule_pdv_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("total_vat")), _document(doc, "base_document_type", "base_document"), "Податкове зобов'язання з авансу")


@rule("ПДВ-3", ADJUSTMENT, when=lambda ctx: _payer(ctx.doc))
def rule_pdv_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("delta_vat")), _document(doc, "base_document_type", "base_document"), "Коригування податкового зобов'язання")


def _credit_amount(doc, vat: Decimal) -> Decimal:
    kind = doc.get("credit_kind")
    if kind == "none":
        return Decimal(0)
    if kind == "pro_rata":
        return (vat * c.d(doc.get("credit_share")) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return vat


def _credit(doc, vat: Decimal, content: str) -> list[dict]:
    amount = _credit_amount(doc, vat)
    if amount == 0 or not doc.get("erpn_reg_number"):
        return []
    document = _document(doc, "purchase_document_type", "purchase_document")
    return [
        {
            "dr": TAX_ACCOUNT,
            "dr_subconto": build(TAX_ACCOUNT, tax_kind=_vat_tax()),
            "cr": c.VAT_CREDIT,
            "cr_subconto": build(c.VAT_CREDIT, counterparty=doc.get("counterparty"), settlement_document=document),
            "amount": amount,
            "content": content,
        }
    ]


@rule("ПДВ-4", INCOMING, when=lambda ctx: c.kind(ctx.doc) in ("invoice", "import") and _payer(ctx.doc))
def rule_pdv_4(ctx: PostingContext) -> list[dict]:
    return _credit(ctx.doc, c.d(ctx.doc.get("total_vat")), "Податковий кредит з ПДВ")


@rule("ПДВ-5", INCOMING, when=lambda ctx: c.kind(ctx.doc) == "adjustment" and _payer(ctx.doc))
def rule_pdv_5(ctx: PostingContext) -> list[dict]:
    return _credit(ctx.doc, c.d(ctx.doc.get("total_vat")), "Коригування податкового кредиту")


# ---------------------------------------------------------------- ПДВ-6: the VAT without the right to the credit (T-2821)


def _purchase_vat_in_cost(doc) -> bool:
    """The purchase receipt already took the VAT into the cost (`vat_in_cost`): nothing is left on 644."""
    if doc.get("purchase_document_type") != PURCHASE_RECEIPT or not doc.get("purchase_document"):
        return False
    return bool(frappe.db.get_value(PURCHASE_RECEIPT, doc.purchase_document, "vat_in_cost"))


def _when_pdv_6(ctx: PostingContext) -> bool:
    doc = ctx.doc
    return (
        c.kind(doc) in ("invoice", "import", "adjustment")
        and doc.get("credit_kind") in ("none", "pro_rata")
        and bool(doc.get("erpn_reg_number"))
        and _payer(doc)
        and not from_1c(doc)
        and not _purchase_vat_in_cost(doc)
    )


def _stock_target(organization, item, warehouse):
    from beeone_app.ledger.resolver import account_for

    account = account_for("stock", organization, obj=item, warehouse=warehouse).account
    return account, build(account, item=item, warehouse=warehouse)


def _non_credit_targets(doc) -> list[tuple[str, dict, Decimal]]:
    """[(account, subconto, weight)]: where the VAT of the purchase document belongs — the rows of a purchase receipt (stock,
    capital investments, expenses) or of a customs declaration, by the VAT of the row."""
    doctype, name = doc.get("purchase_document_type"), doc.get("purchase_document")
    if not (doctype and name) or doctype not in (PURCHASE_RECEIPT, CUSTOMS) or not frappe.db.exists(doctype, name):
        return []
    source = frappe.get_doc(doctype, name)
    targets = []
    if doctype == CUSTOMS:
        for row in source.get("goods") or []:
            if row.get("item"):
                targets.append((*_stock_target(source.organization, row.item, row.get("warehouse")), c.d(row.get("vat_amount"))))
        return targets
    from beeone_app.ledger.postings.purchases import investment_account

    for row in source.get("inventory") or []:
        if row.get("item") and c.is_stock_item(row.item):
            targets.append((*_stock_target(source.organization, row.item, source.get("warehouse")), c.d(row.get("vat_amount"))))
    for row in source.get("expenses") or []:
        item = row.get("income_expense_item")
        account = c.expense_account(source, item, row)
        department = source.get("department")
        targets.append((account, c.lenient(account, income_expense_item=item, department=department), c.d(row.get("vat_amount"))))
    for row in source.get("assets") or []:
        account = investment_account(row.get("asset"))
        targets.append((account, build(account, fixed_asset=row.get("asset")), c.d(row.get("vat_amount"))))
    return targets


def _spread(amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """The amount by the weights, the rounding difference on the biggest one."""
    whole = sum(weights, Decimal(0))
    if whole == 0:
        weights, whole = [Decimal(1)] * len(weights), Decimal(len(weights))
    shares = [(amount * w / whole).quantize(CENT, rounding=ROUND_HALF_UP) for w in weights]
    shares[weights.index(max(weights))] += amount - sum(shares, Decimal(0))
    return shares


@rule("ПДВ-6", INCOMING, when=_when_pdv_6)
def rule_pdv_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("total_vat"))
    amount = vat - _credit_amount(doc, vat)
    if amount == 0:
        return []
    document = _document(doc, "purchase_document_type", "purchase_document")
    credit = {
        "cr": c.VAT_CREDIT,
        "cr_subconto": build(c.VAT_CREDIT, counterparty=doc.get("counterparty"), settlement_document=document),
        "content": "ПДВ без права на податковий кредит",
    }
    targets = _non_credit_targets(doc)
    if not targets:
        dr, dr_subconto = other_expenses_debit(doc)
        return [{"dr": dr, "dr_subconto": dr_subconto, "amount": amount, **credit}]
    out = []
    for (account, subconto, _weight), share in zip(targets, _spread(amount, [t[2] for t in targets])):
        if share:
            out.append({"dr": account, "dr_subconto": subconto, "amount": share, **credit})
    return out


# ---------------------------------------------------------------- СМ-5: VAT of the disposal of a fixed asset (T-2821)


def _sale_row(doc, asset):
    """(net amount, VAT rate) of the asset in the sale document of the disposal."""
    if not doc.get("sale_document"):
        return None
    row = frappe.db.get_value(
        "Sales Shipment Asset",
        {"parent": doc.sale_document, "parenttype": "Sales Shipment", "asset": asset},
        ["amount", "vat_amount", "total", "vat_rate"],
        as_dict=True,
    )
    if not row:
        return None
    total = c.d(row.total) or c.d(row.amount) + c.d(row.vat_amount)
    return total - c.d(row.vat_amount), row.vat_rate


def _when_sm_5(ctx: PostingContext) -> bool:
    doc = ctx.doc
    if not (ctx.row and c.field(ctx.row, "asset")) or not c.payer(doc) or from_1c(doc):
        return False
    if c.kind(doc) in ("write_off", "shortage"):
        return bool(doc.get("compensating_vat"))
    return c.kind(doc) in ("free_transfer", "sale")


@rule("СМ-5", DISPOSAL, source="table:assets", when=_when_sm_5)
def rule_sm_5(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings.assets import _residual

    doc, row = ctx.doc, ctx.row
    asset, residual = c.field(row, "asset"), _residual(row)
    if residual <= 0:
        return []
    department = c.field(row, "department")
    kind = c.kind(doc)
    if kind == "sale":
        sale = _sale_row(doc, asset)
        if sale is None or sale[0] >= residual:
            return []
        net, row_rate = sale
        vat = vat_of(residual - net, rate_of(doc, row_rate=row_rate))
        warn(doc, _("Необоротний актив {0} продано нижче залишкової вартості ({1} < {2}): ПДВ нараховано від мінімальної "
                    "бази (ст. 188.1 ПКУ)").format(asset, net, residual))
        return liability_on_expenses(
            doc, vat, "ПДВ з мінімальної бази (ст. 188.1 ПКУ)", department=department,
            line=_line(residual - net, rate_of(doc, row_rate=row_rate), asset=asset, reason="below_residual_value"),
        )
    rate = rate_of(doc)
    vat = vat_of(residual, rate)
    if kind == "free_transfer":
        warn(doc, _("Безоплатна передача необоротного активу {0}: ПДВ нараховано від залишкової вартості {1} "
                    "(ст. 188.1 ПКУ)").format(asset, residual))
        return liability_on_expenses(
            doc, vat, "ПДВ з безоплатної передачі (ст. 188.1 ПКУ)", department=department,
            line=_line(residual, rate, asset=asset, reason="free_supply"),
        )
    reason = "non_business_use" if kind == "shortage" else "asset_liquidation"
    return liability_on_expenses(
        doc, vat, "Компенсуюче податкове зобов'язання (ст. 189.9, 198.5 ПКУ)", department=department,
        line=_line(residual, rate, asset=asset, reason=reason),
    )


# ---------------------------------------------------------------- the tax invoice «на себе» (T-2836)

# the rules whose Дт 949 Кт 643 waits for the tax invoice «на себе» / the summary one (ПКУ ст. 188.1, 198.5)
SELF_RULES = ("СЗ-4", "ПЗ-3", "СМ-5", "ВН-9")
# `no_invoice_reason` of such an invoice -> the document types it is made on
SELF_REASONS = (
    "own_nonproduction", "asset_liquidation", "free_supply", "non_business_use", "below_purchase_price", "below_residual_value",
    "non_object_operations", "exempt_operations",
)
# T-3030: the invoice of these reasons has no liability 949 / 643 to close (the VAT of the purchase without the right to the credit is
# in the cost on 644, ПДВ-6): it posts nothing, the liability is in the register and in line 4 of the return
NON_CREDIT_REASONS = ("non_object_operations", "exempt_operations")


def is_self_invoice(doc) -> bool:
    """A summary tax invoice made on the compensating liabilities / the minimum base of the documents of «Основи»."""
    return c.kind(doc) == "summary_month" and doc.get("no_invoice_reason") in SELF_REASONS


def self_vat_lines(doc) -> list[dict]:
    """The lines of the liability Дт 949 Кт 643 of a posted document: {base, vat_rate, item, asset, qty, reason, vat, content}.
    They are the entries of the rules СЗ-4, ПЗ-3, СМ-5 and ВН-9 as they are posted now, so the VAT of the tax invoice «на себе»
    is the VAT of the entries to a kopeck."""
    from beeone_app.ledger.postings.engine import ledger_entries

    lines = []
    for entry in ledger_entries(doc):
        line = entry.get("vat_line")
        if line and entry.get("rule_code") in SELF_RULES and entry.get("account_cr") == c.VAT_LIABILITY:
            lines.append({**line, "vat": c.d(entry["amount"]), "content": entry.get("content")})
    return lines


@rule("ПДВ-1а", INVOICE, when=lambda ctx: is_self_invoice(ctx.doc) and ctx.doc.get("no_invoice_reason") not in NON_CREDIT_REASONS and _payer(ctx.doc))
def rule_pdv_1a(ctx: PostingContext) -> list[dict]:
    return _self_liability(ctx.doc)


def _self_liability(doc) -> list[dict]:
    """ПДВ-1а of a tax invoice «на себе»: Дт 643 Кт 641 per document of «Основи» with the counterparty and the document of the
    entry 949 / 643 it settles, so 643 of every document is closed by its own invoice."""
    amounts = {}
    for row in doc.get("items") or []:
        key = (c.field(row, "event_document_type"), c.field(row, "event_document"))
        amounts[key] = amounts.get(key, Decimal(0)) + c.d(c.field(row, "vat_amount"))
    out = []
    for (document_type, document), amount in amounts.items():
        if not amount:
            continue
        counterparty = None
        if document_type and document and frappe.get_meta(document_type).has_field("counterparty"):
            counterparty = frappe.db.get_value(document_type, document, "counterparty")
        out.append(
            {
                "dr": c.VAT_LIABILITY,
                "dr_subconto": c.lenient(
                    c.VAT_LIABILITY, counterparty=counterparty, settlement_document=_settlement_document(document_type, document)
                ),
                "cr": TAX_ACCOUNT,
                "cr_subconto": build(TAX_ACCOUNT, tax_kind=_vat_tax()),
                "amount": amount,
                "content": "Податкове зобов'язання з ПДВ (ПН «на себе»)",
            }
        )
    return out
