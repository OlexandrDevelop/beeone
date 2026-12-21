# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Expense Report: the «Запаси» columns Сума, Ставка ПДВ, ПДВ, Всього, Постачальник, Документ постачальника (GRO-183);
the «Витрати» table: article, description, business line, amount, VAT, total (GRO-184);
the «Авансові платежі» table: issue document, balance, covered amount and the command «Заповнити за авансами» (GRO-186);
the «Оплати постачальникам» table: counterparty, contract, settlement document and type, amounts, VAT (GRO-185).

Source: docs/гроші/авансовий-звіт.md (Алгоритми › А2, А3; Поведінка полів › ТЧ Запаси, ТЧ Витрати, ТЧ Оплати постачальникам, ТЧ Авансові платежі).
"""

import frappe

from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.money.algorithms_expense_report import calc_line, price_from_amount, round_price

DOCTYPE = "Expense Report"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _vat_payer(doc) -> bool:
    organization = doc.get("organization")
    if not organization:
        return False
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    return bool(
        frappe.db.get_value(
            "Accounting Policy",
            {"organization": organization, "valid_from": ["<=", date]},
            "vat_payer",
            order_by="valid_from desc",
        )
    )


def _rate_percent(row) -> float:
    rate = _get(row, "vat_rate")
    return frappe.db.get_value("VAT Rate", rate, "rate") or 0 if rate else 0


def _rows_total(doc) -> float:
    total = sum(_money(_get(r, "total")) for r in doc.get("inventory") or [])
    total += sum(_money(_get(r, "total")) for r in doc.get("expenses") or [])
    total += sum(_money(_get(r, "payment_amount")) for r in doc.get("supplier_payments") or [])
    return round(total, 2)


def recalc_spent_total(doc):
    """`spent_total` = Σ of the spending tables; the advance balance follows."""
    doc.spent_total = _rows_total(doc)
    doc.balance_total = round(_money(doc.get("advance_total")) - doc.spent_total, 2)


def _store(row, amount, vat, total):
    _set(row, "amount", float(amount))
    _set(row, "vat_amount", float(vat))
    _set(row, "total", float(total))


def recalc_row(doc, row, vat_payer=None):
    """А2 from qty × price; the price is kept with two places."""
    if row is None:
        return
    price = round_price(_get(row, "price"))
    _set(row, "price", float(price))
    payer = _vat_payer(doc) if vat_payer is None else vat_payer
    _store(row, *calc_line((_get(row, "qty"), price), _rate_percent(row), doc.get("amount_includes_vat"), True, payer))
    recalc_spent_total(doc)


def recalc_vat(doc, row):
    """Recalculates `vat_amount` and `total` from the current `amount` (it is the base, as typed)."""
    if row is None:
        return
    payer = _vat_payer(doc)
    _store(
        row,
        *calc_line(_get(row, "amount"), _rate_percent(row), doc.get("amount_includes_vat"), False, payer),
    )
    recalc_spent_total(doc)


def _factor(item, uom) -> float:
    """Coefficient of the unit to the main unit of the item (1 for the main unit)."""
    if not item or not uom or uom == frappe.db.get_value("Item", item, "stock_uom"):
        return 1.0
    factor = frappe.db.get_value("Item UOM", {"item": item, "uom": uom, "disabled": 0}, "conversion_factor")
    return float(factor or 1)


def _purchase_price(doc, row) -> float:
    """Purchase price of the row by `default_purchase_price_type` in the unit of the row; 0 when the register has none."""
    from beeone_app.company.settings import get_setting
    from beeone_app.sales.doctype.customer_order.pricing import _register_price

    price_type = get_setting("default_purchase_price_type")
    item = _get(row, "item")
    if not (price_type and item):
        return 0.0
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    price = _register_price(price_type, item, _get(row, "item_variant"), date)
    if price is None:
        return 0.0
    return float(round_price(float(price) * _factor(item, _get(row, "uom"))))


@on_change(DOCTYPE, "inventory.idx")
def on_idx_change(doc, row=None):
    """Read-only: the number is the position of the row."""
    for number, line in enumerate(doc.get("inventory") or [], 1):
        _set(line, "idx", number)


@on_change(DOCTYPE, "inventory.qty")
def on_qty_change(doc, row=None):
    if row is not None and _get(row, "qty") in (None, ""):
        _set(row, "qty", 1)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.price")
def on_price_change(doc, row=None):
    if row is not None and _get(row, "price") in (None, ""):
        _set(row, "price", 0)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_item_variant_change(doc, row=None):
    """The price of the characteristic, when the register has it."""
    if row is None:
        return
    _set(row, "price", _purchase_price(doc, row))
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_uom_change(doc, row=None):
    """The price is converted to the new unit: price × factor(new) / factor(old); then the amount."""
    if row is None:
        return
    item = _get(row, "item")
    old = _get(row, "_previous_uom")
    new = _get(row, "uom")
    if item and new:
        before = _factor(item, old) if old else None
        if before is None:
            # the previous unit is unknown: the register price is taken in the new unit
            _set(row, "price", _purchase_price(doc, row))
        else:
            _set(row, "price", float(round_price(float(_get(row, "price") or 0) * _factor(item, new) / before)))
    _set(row, "_previous_uom", new)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_amount_change(doc, row=None):
    """A manual amount sets the price (amount / qty, 0.01) and recalculates VAT and the total."""
    if row is None:
        return
    amount = _get(row, "amount") or 0
    if amount < 0:
        amount = 0
    price = price_from_amount(amount, _get(row, "qty"))
    if price is not None:
        _set(row, "price", float(price))
    _set(row, "amount", float(amount))
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_vat_rate_change(doc, row=None):
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.total")
def on_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_item_change(doc, row=None):
    """uom = main unit, VAT rate of the item (for a VAT payer), purchase price, empty variant; the row is recalculated."""
    if row is None:
        return
    item = _get(row, "item")
    values = frappe.db.get_value("Item", item, ["vat_rate", "stock_uom"], as_dict=True) if item else None
    rate = values.vat_rate if values else None
    _set(row, "vat_rate", rate if rate and _vat_payer(doc) else None)
    _set(row, "item_variant", None)
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        _set(row, "uom", doc_uom["uom"])
    else:
        _set(row, "uom", None)
    _set(row, "_previous_uom", _get(row, "uom"))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _set(row, "price", _purchase_price(doc, row) if item else 0)
    recalc_row(doc, row)


@on_change(DOCTYPE, "amount_includes_vat")
def on_includes_vat_change(doc, row=None):
    payer = _vat_payer(doc)
    for line in doc.get("inventory") or []:
        recalc_row(doc, line, payer)


# ---------------------------------------------------------------- expenses (GRO-184, А2)

EXPENSES = "expenses"


def _setting(name):
    from beeone_app.company.settings import DOCTYPE as SETTINGS, get_setting

    if not frappe.get_meta(SETTINGS).has_field(name):
        return None
    return get_setting(name)


def _item_title(item):
    return frappe.db.get_value("Income Expense Item", item, "title") if item else None


def fill_new_expense_rows(doc):
    """A new row (without an article) gets the predefined article «Інші витрати», the main business line,
    the default VAT rate (for a payer) and `amount = 0`; `idx` is renumbered 1…N."""
    payer = None
    for number, row in enumerate(doc.get(EXPENSES) or [], 1):
        _set(row, "idx", number)
        if _get(row, "income_expense_item"):
            continue
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name")
        if not item:
            continue
        _set(row, "income_expense_item", item)
        if not _get(row, "business_line"):
            _set(row, "business_line", _setting("default_business_line"))
        if not _get(row, "vat_rate"):
            payer = _vat_payer(doc) if payer is None else payer
            _set(row, "vat_rate", _setting("default_vat_rate") if payer else None)
        if _get(row, "amount") is None:
            _set(row, "amount", 0)


@forms.totals(DOCTYPE)
def calc_expense_defaults(doc):
    fill_new_expense_rows(doc)


@on_change(DOCTYPE, "expenses.idx")
def on_expense_idx_change(doc, row=None):
    """Read-only: the numbering is put back to 1…N."""
    for number, line in enumerate(doc.get(EXPENSES) or [], 1):
        _set(line, "idx", number)


@on_change(DOCTYPE, "expenses.income_expense_item")
def on_expense_item_change(doc, row=None):
    """The title of the article goes to an empty description; a filled one stays."""
    if row is None:
        return
    item = _get(row, "income_expense_item")
    if item and not _get(row, "description"):
        _set(row, "description", _item_title(item))


@on_change(DOCTYPE, "expenses.description")
def on_expense_description_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.business_line")
def on_expense_business_line_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.amount")
def on_expense_amount_change(doc, row=None):
    """The typed amount is the base of А2 (with «Сума включає ПДВ» it is «Всього»); VAT, total and `spent_total` follow."""
    if row is None:
        return
    amount = _get(row, "amount") or 0
    _set(row, "amount", float(max(amount, 0)))
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.vat_rate")
def on_expense_vat_rate_change(doc, row=None):
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.vat_amount")
def on_expense_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.total")
def on_expense_total_change(doc, row=None):
    """Read-only: a typed value is put back; `spent_total` follows."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.supplier")
def on_expense_supplier_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.supplier_document")
def on_expense_supplier_document_change(doc, row=None):
    """No effect on the other columns."""


def expense_visible_fields(doc):
    """The hidden columns of a row: the VAT rate and amount for a non-payer."""
    return set() if _vat_payer(doc) else {"vat_rate", "vat_amount"}


# ---------------------------------------------------------------- advance payments (GRO-186, А3)

ADVANCES = "advance_payments"
ISSUE_TYPES = ("Cash Payment", "Bank Payment", "Opening Balance Entry")
REFILL_QUESTION = "Перезаповнити авансові платежі?"


def _money(value) -> float:
    return round(float(value or 0), 2)


def _spent_total(doc) -> float:
    """`spent_total` of the document; when it is not counted yet, the sum of the rows of the spending tables."""
    stored = _money(doc.get("spent_total"))
    if stored:
        return stored
    return _rows_total(doc)


def _covered(doc, skip=None) -> float:
    return round(sum(_money(_get(r, "covered_amount")) for r in doc.get(ADVANCES) or [] if r is not skip), 2)


def _need(doc, skip=None) -> float:
    """«Потрібно покрити»: what is spent minus what the other rows already close (not below zero)."""
    return max(round(_spent_total(doc) - _covered(doc, skip), 2), 0.0)


def issue_balances(doc) -> list[dict]:
    """Open advances of the advance holder: balance > 0 by the settlement document on the date of `doc`, oldest first.

    The key is (organization, holder, currency) of the register «Розрахунки з підзвітними особами»;
    the movements of the report itself are left out.
    """
    if not (doc.get("organization") and doc.get("advance_holder") and doc.get("currency")):
        return []
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    rows = frappe.db.sql(
        """select settlement_document_type, settlement_document,
            sum(amount_currency) as balance, min(posting_date) as issued_on, min(posting_time) as issued_at
        from `tabAdvance Holder Settlements`
        where organization = %(organization)s and employee = %(holder)s and currency = %(currency)s
            and posting_date <= %(date)s
            and not (registrar_type = 'Expense Report' and registrar = %(own)s)
        group by settlement_document_type, settlement_document
        having sum(amount_currency) > 0
        order by issued_on, issued_at, settlement_document""",
        {
            "organization": doc.get("organization"),
            "holder": doc.get("advance_holder"),
            "currency": doc.get("currency"),
            "date": date,
            "own": doc.get("name") or "",
        },
        as_dict=True,
    )
    return [r for r in rows if r.settlement_document]


def _balance_of(doc, issue_document, issue_type=None):
    for row in issue_balances(doc):
        if row.settlement_document == issue_document and (not issue_type or row.settlement_document_type == issue_type):
            return _money(row.balance), row.settlement_document_type
    return 0.0, issue_type


def recalc_advance_totals(doc):
    """`advance_total = Σ covered_amount`, `balance_total = advance_total − spent_total`."""
    advance_total = _covered(doc)
    doc.advance_total = advance_total
    doc.balance_total = round(advance_total - _spent_total(doc), 2)


def fill_advances(doc, confirmed=None):
    """Command «Заповнити за авансами» (А3): the open advances, oldest first, each closed by min(balance; still needed).

    Without spending the whole balance is closed; rows with zero cover are not added. A non-empty table asks
    «Перезаповнити авансові платежі?» before it is rebuilt.
    """
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if doc.get(ADVANCES):
            forms.confirm(REFILL_QUESTION, key="refill_advance_payments")
    finally:
        forms._CONFIRMED_CONTEXT = previous

    balances = issue_balances(doc)
    spent = _spent_total(doc)
    doc.set(ADVANCES, [])
    closed = 0.0
    for entry in balances:
        balance = _money(entry.balance)
        covered = balance if not spent else min(balance, round(spent - closed, 2))
        if covered <= 0:
            continue
        doc.append(
            ADVANCES,
            {
                "issue_document_type": entry.settlement_document_type,
                "issue_document": entry.settlement_document,
                "balance_before": balance,
                "covered_amount": covered,
            },
        )
        closed = round(closed + covered, 2)
    for number, row in enumerate(doc.get(ADVANCES), 1):
        row.idx = number
    recalc_advance_totals(doc)
    return doc


fill_advances = frappe.whitelist()(fill_advances)


@on_change(DOCTYPE, "advance_payments.issue_document")
def on_issue_document_change(doc, row=None):
    """The balance of the issue document on the date of the report; `covered_amount = min(balance; still needed)`."""
    if row is None:
        return
    balance, issue_type = _balance_of(doc, _get(row, "issue_document"), _get(row, "issue_document_type"))
    if issue_type:
        _set(row, "issue_document_type", issue_type)
    _set(row, "balance_before", balance)
    _set(row, "covered_amount", min(balance, _need(doc, skip=row)))
    recalc_advance_totals(doc)


@on_change(DOCTYPE, "advance_payments.balance_before")
def on_balance_before_change(doc, row=None):
    """Read-only: a typed value is put back to the balance of the issue document."""
    if row is None or not _get(row, "issue_document"):
        return
    balance, _type = _balance_of(doc, _get(row, "issue_document"), _get(row, "issue_document_type"))
    _set(row, "balance_before", balance)


@on_change(DOCTYPE, "advance_payments.covered_amount")
def on_covered_amount_change(doc, row=None):
    recalc_advance_totals(doc)


# ---------------------------------------------------------------- supplier payments (GRO-185, А2/А5 ПКО)

PAYMENTS = "supplier_payments"
SUPPLIER_CONTRACT_KIND = "with_supplier"
DEBT, ADVANCE = "debt", "advance"


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _contract_value(row, field):
    contract = _get(row, "contract")
    return frappe.db.get_value("Counterparty Contract", contract, field) if contract else None


def _by_documents(row) -> bool:
    return _contract_value(row, "settlement_mode") == "by_documents"


def _same_currency(doc, row) -> bool:
    currency = _contract_value(row, "settlement_currency")
    return not currency or currency == doc.get("currency")


def _supplier_contract(doc, row):
    """The only contract «З постачальником» of the counterparty and the organization; else the main one; else None."""
    counterparty = _get(row, "counterparty")
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": SUPPLIER_CONTRACT_KIND, "deletion_mark": 0}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    if len(found) == 1:
        return found[0]
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
    return None


def _contract_debt(contract) -> float:
    """Debt to the supplier by the contract: the balance of «Розрахунки з постачальниками» by «Борг»."""
    return _money(
        frappe.db.sql(
            """select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements`
            where contract = %s and settlement_type = 'debt'""",
            (contract,),
        )[0][0]
    )


def _document_debt(row) -> float:
    return _money(
        frappe.db.sql(
            """select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements`
            where settlement_document = %s and settlement_type = 'debt'""",
            (_get(row, "settlement_document"),),
        )[0][0]
    )


def _payment_vat(doc, row):
    """А5 ПКО: VAT inside the payment; zero for a non-payer and for non-taxable kinds."""
    from beeone_app.money import amounts

    percent = 0
    rate = _get(row, "vat_rate")
    if rate and _vat_payer(doc):
        kind, value = frappe.db.get_value("VAT Rate", rate, ["vat_kind", "rate"]) or (None, 0)
        percent = value if kind == "taxable" else 0
    _set(row, "vat_amount", float(amounts.vat_amount(_get(row, "payment_amount"), percent)))


def _payment_settlement(doc, row):
    """А2 ПКО: the settlement amount in the currency of the contract by the rates of the document."""
    from beeone_app.money import amounts
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    payment = _money(_get(row, "payment_amount"))
    if _same_currency(doc, row):
        _set(row, "settlement_amount", payment)
        return
    found = get_rate(_contract_value(row, "settlement_currency"), _date(doc))
    if found:
        _set(
            row,
            "settlement_amount",
            float(
                amounts.settlement_amount(
                    payment, doc.get("exchange_rate") or 1, doc.get("exchange_multiplicity") or 1, *found
                )
            ),
        )


def _recalc_payment(doc, row):
    _payment_settlement(doc, row)
    _payment_vat(doc, row)
    recalc_spent_total(doc)


def _payment_type_by_contract(row):
    """«Борг», when the contract has a debt, else «Аванс»; in the mode «за договором» the server splits it at posting."""
    contract = _get(row, "contract")
    if not contract:
        return
    if not _by_documents(row):
        _set(row, "settlement_type", DEBT)
        return
    _set(row, "settlement_type", DEBT if _contract_debt(contract) > 0 else ADVANCE)
    if _get(row, "settlement_type") == ADVANCE:
        _set(row, "settlement_document", None)


@on_change(DOCTYPE, "supplier_payments.idx")
def on_payment_idx_change(doc, row=None):
    """Read-only: the numbering is put back to 1…N."""
    for number, line in enumerate(doc.get(PAYMENTS) or [], 1):
        _set(line, "idx", number)


@on_change(DOCTYPE, "supplier_payments.counterparty")
def on_payment_counterparty_change(doc, row=None):
    if row is None:
        return
    _set(row, "contract", None)
    _set(row, "settlement_document", None)
    contract = _supplier_contract(doc, row)
    if contract:
        _set(row, "contract", contract)
        on_payment_contract_change(doc, row)


@on_change(DOCTYPE, "supplier_payments.contract")
def on_payment_contract_change(doc, row=None):
    if row is None:
        return
    _set(row, "settlement_document", None)
    _payment_type_by_contract(row)
    if _get(row, "contract"):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_vat_rate

        rate = default_vat_rate({"contract": _get(row, "contract")})
        if rate and _vat_payer(doc):
            _set(row, "vat_rate", rate)
    _recalc_payment(doc, row)


@on_change(DOCTYPE, "supplier_payments.settlement_document")
def on_payment_document_change(doc, row=None):
    if row is None or not _get(row, "settlement_document"):
        return
    debt = _document_debt(row)
    if debt > 0:
        _set(row, "payment_amount", debt)
    _set(row, "settlement_type", DEBT)
    _recalc_payment(doc, row)


@on_change(DOCTYPE, "supplier_payments.settlement_type")
def on_payment_type_change(doc, row=None):
    """Editable only in the mode «за документами»; in the mode «за договором» it is put back; «Аванс» clears the document."""
    if row is None:
        return
    if _get(row, "contract") and not _by_documents(row):
        _set(row, "settlement_type", DEBT)
    if _get(row, "settlement_type") == ADVANCE:
        _set(row, "settlement_document", None)


@on_change(DOCTYPE, "supplier_payments.payment_amount")
def on_payment_amount_change(doc, row=None):
    if row is not None:
        _recalc_payment(doc, row)


@on_change(DOCTYPE, "supplier_payments.settlement_amount")
def on_payment_settlement_amount_change(doc, row=None):
    """Same currencies: put back to the payment amount; otherwise a manual value is kept and `payment_amount` is not changed."""
    if row is not None and _same_currency(doc, row):
        _set(row, "settlement_amount", _money(_get(row, "payment_amount")))


@on_change(DOCTYPE, "supplier_payments.vat_rate")
def on_payment_vat_rate_change(doc, row=None):
    if row is not None:
        _payment_vat(doc, row)


@on_change(DOCTYPE, "supplier_payments.vat_amount")
def on_payment_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    if row is not None:
        _payment_vat(doc, row)


def supplier_payment_state(doc, row) -> dict:
    """Availability of the columns of a row: hidden / read-only / required sets."""
    from beeone_app.company.settings import is_enabled

    by_documents = _by_documents(row)
    hidden = set()
    if not is_enabled("use_contracts"):
        hidden.add("contract")
    if not by_documents:
        hidden.add("settlement_document")
    if _same_currency(doc, row):
        hidden.add("settlement_amount")
    if not _vat_payer(doc):
        hidden |= {"vat_rate", "vat_amount"}
    read_only = {"idx", "vat_amount"}
    if not by_documents:
        read_only.add("settlement_type")
    required = {"settlement_document"} if by_documents and _get(row, "settlement_type") == DEBT else set()
    return {"hidden": hidden, "read_only": read_only, "required": required}


# ---------------------------------------------------------------- GRO-180: header — number, date, organization, advance holder, department, warehouse

CONFIRM_ORGANIZATION = "Підзвітну особу, склад і договори буде очищено"


def _user_default(field):
    from beeone_app.company.user_defaults import get_user_default

    return get_user_default(field)


def _main_department():
    return _user_default("department") or _setting("default_department")


def _employee_department(employee):
    if not employee:
        return None
    return frappe.db.get_value("Employee", employee, "department")


@on_create(DOCTYPE)
def on_create_expense_report(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_default("organization") or _setting("default_organization")
    doc.warehouse = _user_default("warehouse")
    doc.department = _main_department()
    doc.advance_holder = None
    doc.amount_includes_vat = 1
    doc.currency = _setting("accounting_currency")
    doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    doc.attachments_count = 0


@on_copy(DOCTYPE)
def on_copy_expense_report(doc, source):
    """New date, time and number; the advances are checked again; `amount_includes_vat` stays as in the original."""
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.name = None
    doc.set(ADVANCES, [])
    recalc_advance_totals(doc)


def _apply_rate(doc):
    """А1 (GRO-102): the rate of the document currency on the document date; a missing rate is reported at save."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


@on_change(DOCTYPE, "posting_date")
def on_posting_date_change(doc, row=None):
    """New rate and amounts of the currency fields; `balance_before` of the advances on the new moment (GRO-186)."""
    _apply_rate(doc)
    for payment in doc.get("supplier_payments") or []:
        _payment_settlement(doc, payment)
    for advance in doc.get(ADVANCES) or []:
        balance, _type = _balance_of(doc, _get(advance, "issue_document"), _get(advance, "issue_document_type"))
        _set(advance, "balance_before", balance)
        _set(advance, "covered_amount", min(_money(_get(advance, "covered_amount")), balance))
    recalc_spent_total(doc)
    recalc_advance_totals(doc)


@on_change(DOCTYPE, "organization")
def on_organization_change(doc, row=None):
    confirm(CONFIRM_ORGANIZATION, key="clear_organization_dependents")
    doc.advance_holder = None
    doc.warehouse = None
    for payment in doc.get("supplier_payments") or []:
        _set(payment, "contract", None)
        _set(payment, "settlement_document", None)


@on_change(DOCTYPE, "advance_holder")
def on_advance_holder_change(doc, row=None):
    """The department of the employee (else the main one); the first choice fills the advances (GRO-186)."""
    doc.department = _employee_department(doc.get("advance_holder")) or _main_department()
    if doc.get("advance_holder") and not doc.get(ADVANCES):
        fill_advances(doc)


# ---------------------------------------------------------------- GRO-181: header — currency, rate, purpose, attachments, totals, comment

ATTACHMENTS_NEGATIVE = "Кількість додатків не може бути від'ємною"


def _recalc_currency_amounts(doc):
    """The amounts of the register fields follow the rate; the amounts of the rows stay."""
    for payment in doc.get("supplier_payments") or []:
        _payment_settlement(doc, payment)


@on_change(DOCTYPE, "currency")
def on_currency_change(doc, row=None):
    """Rate and multiplicity on the document date (А1 ПКО); the accounting currency is 1 / 1."""
    _apply_rate(doc)
    _recalc_currency_amounts(doc)
    recalc_spent_total(doc)


def _on_rate_change(doc, row=None):
    """The amounts of the register fields are recalculated; the table rows are not changed."""
    if _money(doc.get("exchange_rate")) <= 0:
        doc.exchange_rate = 1.0
    if int(doc.get("exchange_multiplicity") or 0) < 1:
        doc.exchange_multiplicity = 1
    _recalc_currency_amounts(doc)


on_change(DOCTYPE, "exchange_rate")(_on_rate_change)
on_change(DOCTYPE, "exchange_multiplicity")(_on_rate_change)


@on_change(DOCTYPE, "expense_purpose")
def on_expense_purpose_change(doc, row=None):
    """No effect on the other fields."""


@on_change(DOCTYPE, "attachments_count")
def on_attachments_count_change(doc, row=None):
    """≥ 0; no effect on the other fields."""
    if int(doc.get("attachments_count") or 0) < 0:
        frappe.throw(ATTACHMENTS_NEGATIVE)


@on_change(DOCTYPE, "comment")
def on_comment_change(doc, row=None):
    """No effect on the other fields."""


@on_change(DOCTYPE, "advance_total")
def on_advance_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    calc_expense_report_totals(doc)


@on_change(DOCTYPE, "spent_total")
def on_spent_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    calc_expense_report_totals(doc)


@on_change(DOCTYPE, "balance_total")
def on_balance_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    calc_expense_report_totals(doc)


@forms.totals(DOCTYPE)
def calc_expense_report_totals(doc):
    """Always from the rows: `spent_total` = Σ inventory.total + Σ expenses.total + Σ supplier_payments.payment_amount,
    `advance_total` = Σ covered_amount, `balance_total` = advance_total − spent_total (< 0 is an overspend)."""
    if int(doc.get("attachments_count") or 0) < 0:
        frappe.throw(ATTACHMENTS_NEGATIVE)
    doc.spent_total = _rows_total(doc)
    doc.advance_total = _covered(doc)
    doc.balance_total = round(doc.advance_total - doc.spent_total, 2)


# ---------------------------------------------------------------- GRO-187: choices (form filter + server check by `validate_choices`)

MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_HOLDER = "Співробітник не працює в організації на дату документа"
MESSAGE_DEPARTMENT = "Вибрана структурна одиниця не є підрозділом"
MESSAGE_WAREHOUSE = "Структурна одиниця „{значення}“ не є складом"
MESSAGE_CURRENCY = "Облік у валютах не ввімкнено"
MESSAGE_ITEM = "„{значення}“ — група / не запас"
MESSAGE_VARIANT = "Характеристика не належить номенклатурі"
MESSAGE_EXPENSE_ITEM = "Стаття не є статтею витрат"
MESSAGE_VAT_RATE = "Ставку ПДВ вимкнено"
MESSAGE_SUPPLIER = "Контрагент „{значення}“ не є постачальником або є групою"
MESSAGE_ISSUE = "Документ видачі {значення} не належить особі / не має залишку"
WAREHOUSE_TYPES = ("warehouse", "retail_store")
STOCK_ITEM_TYPE = "stock"


@choice(DOCTYPE, "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    """The organizations of the access kind «Організації» (User Permission) of the session user."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values

    allowed = allowed_values("Organization")
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@choice(DOCTYPE, "advance_holder", message=MESSAGE_HOLDER)
def advance_holder_choice(doc, row=None):
    """The employees of the organization not dismissed before the date of the document."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import _employees_of_organization

    return {"name": ["in", _employees_of_organization(doc, _date(doc)) or [""]]}


@choice(DOCTYPE, "department", message=MESSAGE_DEPARTMENT)
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "warehouse", message=MESSAGE_WAREHOUSE)
def warehouse_choice(doc, row=None):
    """Warehouses and retail stores available by the access rights (User Permission) of the user."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values

    filters = {"unit_type": ["in", list(WAREHOUSE_TYPES)], "is_group": 0, "deletion_mark": 0}
    allowed = allowed_values("Business Unit")
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


@choice(DOCTYPE, "currency", message=MESSAGE_CURRENCY)
def currency_choice(doc, row=None):
    """Any active currency with `use_multi_currency`, otherwise the accounting currency only."""
    from beeone_app.company.settings import is_enabled

    if is_enabled("use_multi_currency"):
        return {"enabled": 1}
    return {"name": _setting("accounting_currency") or ""}


@choice(DOCTYPE, "inventory.item", message=MESSAGE_ITEM)
def item_choice(doc, row=None):
    """Elements (not groups) of the type «Запас», not disabled."""
    return {"is_group": 0, "disabled": 0, "item_type": STOCK_ITEM_TYPE}


@choice(DOCTYPE, "inventory.item_variant", message=MESSAGE_VARIANT)
def item_variant_choice(doc, row=None):
    return {"item": _get(row, "item") or "" if row is not None else "", "disabled": 0}


def item_uoms(item) -> list[str]:
    """The main unit of the item and the units of its records «Одиниця номенклатури»."""
    if not item:
        return []
    units = frappe.get_all("Item UOM", filters={"item": item, "disabled": 0}, pluck="uom")
    main = frappe.db.get_value("Item", item, "stock_uom")
    return list(dict.fromkeys(([main] if main else []) + units))


@choice(DOCTYPE, "inventory.uom", message="Одиниця „{значення}“ не належить номенклатурі")
def item_uom_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    return {"name": ["in", item_uoms(item) or [""]]}


@choice(DOCTYPE, "inventory.vat_rate", message=MESSAGE_VAT_RATE)
def inventory_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


@choice(DOCTYPE, "expenses.vat_rate", message=MESSAGE_VAT_RATE)
def expenses_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


@choice(DOCTYPE, "supplier_payments.vat_rate", message=MESSAGE_VAT_RATE)
def payments_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


@choice(DOCTYPE, "inventory.supplier", message=MESSAGE_SUPPLIER)
def inventory_supplier_choice(doc, row=None):
    return {"is_group": 0}


@choice(DOCTYPE, "expenses.supplier", message=MESSAGE_SUPPLIER)
def expenses_supplier_choice(doc, row=None):
    return {"is_group": 0}


@choice(DOCTYPE, "expenses.income_expense_item", message=MESSAGE_EXPENSE_ITEM)
def expense_item_choice(doc, row=None):
    return {"item_kind": "expense", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "expenses.business_line", message="Напрям „{значення}“ позначено на видалення")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "supplier_payments.counterparty", message="Контрагент „{значення}“ не є постачальником")
def payment_counterparty_choice(doc, row=None):
    """Suppliers (elements) of the allowed access groups."""
    from beeone_app.counterparties.access import allowed_access_groups

    filters = {"is_group": 0, "is_supplier": 1}
    groups = allowed_access_groups()
    if groups is not None:
        filters["access_group"] = ["in", list(groups) + [""]]
    return filters


@choice(DOCTYPE, "supplier_payments.contract", message="Договір не належить контрагенту й організації або не є договором з постачальником")
def payment_contract_choice(doc, row=None):
    return {
        "counterparty": (_get(row, "counterparty") if row is not None else None) or "",
        "organization": doc.get("organization") or "",
        "contract_kind": SUPPLIER_CONTRACT_KIND,
    }


def open_settlement_documents(contract) -> list[tuple[str, str]]:
    """(type, name) of the documents of the contract with a debt left in «Розрахунки з постачальниками»."""
    if not contract:
        return []
    rows = frappe.db.sql(
        """select settlement_document_type, settlement_document from `tabSupplier Settlements`
        where contract = %s and settlement_type = 'debt' and settlement_document is not null
        group by settlement_document_type, settlement_document
        having sum(amount_currency) > 0""",
        (contract,),
    )
    return [(r[0], r[1]) for r in rows]


@choice(DOCTYPE, "supplier_payments.settlement_document", message="Документ розрахунків не належить договору або не має боргу")
def payment_settlement_document_choice(doc, row=None):
    contract = _get(row, "contract") if row is not None else None
    names = [name for _type, name in open_settlement_documents(contract)]
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "advance_payments.issue_document", message=MESSAGE_ISSUE)
def issue_document_choice(doc, row=None):
    """Posted issues to the advance holder of the organization with a balance > 0 by the register."""
    names = [r.settlement_document for r in issue_balances(doc)]
    return {"name": ["in", names or [""]], "docstatus": 1}


# ---------------------------------------------------------------- GRO-187: checks of the saving and the posting

HEADER_LABELS = (("organization", "Організація"), ("advance_holder", "Підзвітна особа"), ("currency", "Валюта"))


def _title(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def _date_text(value) -> str:
    return frappe.utils.getdate(value).strftime("%d.%m.%Y")


def check_period_open(doc):
    from frappe.beeone.registers import posting

    if posting.period_locked(doc):
        frappe.throw("Дата документа в закритому періоді")


def _check_header(doc):
    for fieldname, label in HEADER_LABELS:
        if not doc.get(fieldname):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    if doc.get("warehouse") and frappe.db.get_value("Business Unit", doc.warehouse, "unit_type") not in WAREHOUSE_TYPES:
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', doc.warehouse, 'title')}“ не є складом")
    if doc.get("department") and frappe.db.get_value("Business Unit", doc.department, "unit_type") != "department":
        frappe.throw(MESSAGE_DEPARTMENT)
    from beeone_app.company.settings import is_enabled

    if doc.get("currency") and not is_enabled("use_multi_currency") and doc.currency != _setting("accounting_currency"):
        frappe.throw(MESSAGE_CURRENCY)
    check_period_open(doc)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if not (doc.get("name") and doc.is_new()):
        return
    year = str(doc.get("posting_date") or frappe.utils.today())[:4]
    for other in frappe.get_all(
        doc.doctype, filters={"name": doc.name, "organization": doc.organization}, fields=["name", "posting_date"]
    ):
        if str(other.posting_date)[:4] == year:
            frappe.throw(f"Документ з номером {doc.name} вже існує")


def _positive(value) -> bool:
    return _money(value) > 0


def _check_inventory_rows(doc, payer):
    for row in doc.get("inventory") or []:
        no = _get(row, "idx")
        item = _get(row, "item")
        if not item:
            frappe.throw(f"У рядку {no} не вибрано номенклатуру")
        name = _title("Item", item, "item_name")
        values = frappe.db.get_value("Item", item, ["is_group", "item_type", "use_variants"], as_dict=True)
        if values.is_group:
            frappe.throw(f"„{name}“ — група")
        if values.item_type != STOCK_ITEM_TYPE:
            frappe.throw(f"„{name}“ не запас")
        variant = _get(row, "item_variant")
        if variant and frappe.db.get_value("Item Variant", variant, "item") != item:
            frappe.throw(MESSAGE_VARIANT)
        if not variant and values.use_variants:
            frappe.throw(f"У рядку {no} не вибрано характеристику")
        uom = _get(row, "uom")
        if not uom:
            frappe.throw(f"У рядку {no} не вибрано одиницю виміру")
        if uom not in item_uoms(item):
            frappe.throw(f"Одиниця „{uom}“ не належить номенклатурі „{name}“")
        if not _positive(_get(row, "qty")):
            frappe.throw(f"Кількість у рядку {no} має бути більшою за нуль")
        if _money(_get(row, "price")) < 0:
            frappe.throw(f"Ціна в рядку {no} не може бути відʼємною")
        _check_vat(row, no, payer, _get(row, "amount"))


def _check_vat(row, no, payer, base):
    if payer and not _get(row, "vat_rate"):
        frappe.throw(f"У рядку {no} не вибрано ставку ПДВ")
    vat = _money(_get(row, "vat_amount"))
    if vat < 0 or vat > _money(base):
        frappe.throw(f"ПДВ у рядку {no} має бути від нуля до суми рядка")


def _check_expense_rows(doc, payer):
    for row in doc.get(EXPENSES) or []:
        no = _get(row, "idx")
        if not (_get(row, "description") or "").strip():
            frappe.throw(f"У рядку {no} не заповнено опис витрат")
        article = _get(row, "income_expense_item")
        if not article:
            frappe.throw(f"У рядку {no} не вибрано статтю витрат")
        values = frappe.db.get_value("Income Expense Item", article, ["item_kind", "is_group"], as_dict=True)
        if values.item_kind != "expense" or values.is_group:
            frappe.throw(MESSAGE_EXPENSE_ITEM)
        if not _get(row, "business_line"):
            frappe.throw(f"У рядку {no} не вибрано напрям діяльності")
        if not _positive(_get(row, "amount")):
            frappe.throw(f"Сума витрат у рядку {no} має бути більшою за нуль")
        _check_vat(row, no, payer, _get(row, "amount"))


def _check_payment_rows(doc, payer):
    for row in doc.get(PAYMENTS) or []:
        no = _get(row, "idx")
        if not _get(row, "counterparty"):
            frappe.throw(f"У рядку {no} не вибрано контрагента")
        if not _get(row, "contract"):
            frappe.throw(f"У рядку {no} не вибрано договір")
        if (
            _by_documents(row)
            and _get(row, "settlement_type") == DEBT
            and not _get(row, "settlement_document")
        ):
            frappe.throw(f"У рядку {no} не вибрано документ розрахунків")
        if (
            doc.docstatus == 0
            and _get(row, "settlement_document")
            and (_get(row, "settlement_document_type"), _get(row, "settlement_document"))
            not in open_settlement_documents(_get(row, "contract"))
        ):
            frappe.throw("Документ розрахунків не належить договору або не має боргу")
        if not _positive(_get(row, "settlement_amount")):
            frappe.throw(f"Сума розрахунків у рядку {no} має бути більшою за нуль")
        if not _positive(_get(row, "payment_amount")):
            frappe.throw(f"Сума платежу в рядку {no} має бути більшою за нуль")
        _check_vat(row, no, payer, _get(row, "payment_amount"))


def _check_advance_rows(doc):
    """Issue documents: unique, posted, of the holder and the organization with a balance > 0; the report is not earlier."""
    seen = set()
    open_documents = {r.settlement_document: r for r in issue_balances(doc)}
    for row in doc.get(ADVANCES) or []:
        issue = _get(row, "issue_document")
        if not issue:
            frappe.throw(f"У рядку {_get(row, 'idx')} не вибрано документ видачі")
        key = (_get(row, "issue_document_type"), issue)
        if key in seen:
            frappe.throw(f"Документ видачі {issue} вказано більше одного разу")
        seen.add(key)
        issue_type = _get(row, "issue_document_type")
        entry = open_documents.get(issue)
        if entry is None and issue_type and frappe.db.exists(issue_type, issue):
            # an issue dated after the report is not in the balance on the date of the report
            issued = frappe.db.get_value(issue_type, issue, "posting_date")
            if frappe.db.get_value(issue_type, issue, "docstatus") == 1 and issued and (
                frappe.utils.getdate(issued) > frappe.utils.getdate(_date(doc))
            ):
                frappe.throw(f"Звіт не може бути раніше видачі авансу {_date_text(issued)}")
        if entry is None or (issue_type and entry.settlement_document_type != issue_type):
            frappe.throw(MESSAGE_ISSUE.format(значення=issue))
        if frappe.db.get_value(entry.settlement_document_type, issue, "docstatus") != 1:
            frappe.throw(MESSAGE_ISSUE.format(значення=issue))


def check_on_save(doc):
    """Checks of the saving: the header, the rows of the four tables, the advances, the number."""
    _check_header(doc)
    payer = _vat_payer(doc)
    _check_inventory_rows(doc, payer)
    _check_expense_rows(doc, payer)
    _check_payment_rows(doc, payer)
    _check_advance_rows(doc)
    _check_number(doc)


def check_on_submit(doc):
    """Checks of the posting: the period, something is spent, the warehouse for the stock, the cover ≤ the balance."""
    check_period_open(doc)
    if not (doc.get("inventory") or doc.get(EXPENSES) or doc.get(PAYMENTS)):
        frappe.throw("Не заповнено жодної витрати")
    if doc.get("inventory") and not doc.get("warehouse"):
        frappe.throw("Не вказано склад для оприбуткування запасів")
    for row in doc.get(ADVANCES) or []:
        issue = _get(row, "issue_document")
        balance, _type = _balance_of(doc, issue, _get(row, "issue_document_type"))
        covered = _money(_get(row, "covered_amount"))
        if covered <= 0 or covered > balance:
            frappe.throw(f"Закрито за авансом {issue} більше за залишок")
