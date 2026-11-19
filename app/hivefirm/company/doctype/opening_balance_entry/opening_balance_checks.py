# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: server checks of the «Запаси» table on save (KOM-195); header checks (KOM-207).

«Підзвітні особи» and «Розрахунки з персоналом» (KOM-204); «Майно» (KOM-205);
«Розрахунки з покупцями/постачальниками» (KOM-202).

Source: docs/компанія/введення-початкових-залишків.md (ТЧ «Запаси» › Перевірки при записі;
Поведінка полів › Шапка; Перевірки при записі і проведенні).
"""

import frappe
from frappe.utils import cint, flt

from hivefirm.company.doctype.opening_balance_entry.opening_balance_calc import (
    TOTAL_COLUMNS,
    _format_date,
    _round2,
    accounting_amount,
    rate_on,
    recalc_document_amount,
)

AMOUNT_TOLERANCE = 0.01


def _title(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def _item_name(item):
    return _title("Item", item, "item_name")


def check_inventory_on_save(doc):
    """Rows of «Запаси» agree with the catalogs; the first error in the order of the rows stops the save."""
    if doc.get("operation_kind") != "inventory":
        return
    for row in doc.get("inventory") or []:
        n = row.idx
        item = row.item
        if not item:
            continue  # the empty column is a check of posting (KOM-196)
        _check_item(row, n)
        _check_variant(row, n)
        _check_batch(row, n)
        _check_bin(doc, row, n)
        _check_uom_and_factor(row, n)
        _check_amounts(row, n)


def check_inventory_on_submit(doc):
    """Posting of «Запаси»: required columns and no repeated rows stop at the first error (KOM-196).

    A zero price only warns; the warnings are shown after all the rows have passed.
    """
    if doc.get("operation_kind") != "inventory":
        return
    from hivefirm.company.settings import get_setting

    use_variants = cint(get_setting("use_item_variants"))
    use_batches = cint(get_setting("use_batches"))
    use_bins = cint(get_setting("use_storage_bins"))
    seen = {}
    warnings = []
    for row in doc.get("inventory") or []:
        n = row.idx
        if not row.item:
            _required_column("Номенклатура", n)
        if flt(row.qty) <= 0:
            _required_column("Кількість", n)
        flags = frappe.db.get_value("Item", row.item, ["use_variants", "use_batches"], as_dict=True) or {}
        if use_variants and flags.get("use_variants") and not row.item_variant:
            _required_column("Характеристика", n)
        if use_batches and flags.get("use_batches") and not row.batch:
            _required_column("Партія", n)
        if use_bins and not row.bin:
            _required_column("Комірка", n)
        key = (row.item, row.item_variant or None, row.batch or None, row.bin or None)
        if key in seen:
            frappe.throw(f"У рядках {seen[key]} і {n} повторюються дані")
        seen[key] = n
        if not flt(row.price):
            warnings.append(n)
    for n in warnings:
        frappe.msgprint(f"У рядку {n} не вказано вартість запасів", indicator="orange")


def _required_column(title, n):
    frappe.throw(f"Не заповнено колонку «{title}» у рядку {n} списку «Запаси»")


def _check_item(row, n):
    if frappe.db.get_value("Item", row.item, "item_type") != "stock":
        frappe.throw(f"Номенклатура «{_item_name(row.item)}» (рядок {n}) не є запасом")


def _check_variant(row, n):
    if row.item_variant and frappe.db.get_value("Item Variant", row.item_variant, "item") != row.item:
        variant = _title("Item Variant", row.item_variant, "variant_name")
        frappe.throw(f"Характеристика «{variant}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")


def _check_batch(row, n):
    if row.batch and frappe.db.get_value("Item Batch", row.batch, "item") != row.item:
        batch = _title("Item Batch", row.batch, "batch_no")
        frappe.throw(f"Партія «{batch}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")


def _check_bin(doc, row, n):
    if row.bin and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.business_unit:
        cell = _title("Storage Bin", row.bin, "title")
        warehouse = _title("Business Unit", doc.business_unit, "title")
        frappe.throw(f"Комірка «{cell}» не належить складу «{warehouse}» (рядок {n})")


def _catalog_unit(row):
    """(found, uom, factor, display name) of the unit of the row among the units of the item."""
    stock_uom = frappe.db.get_value("Item", row.item, "stock_uom")
    if row.uom_doctype == "Item UOM":
        packing = frappe.db.get_value(
            "Item UOM", row.uom, ["item", "uom", "conversion_factor", "disabled"], as_dict=True
        )
        if packing and packing.item == row.item and not packing.disabled:
            return True, packing.uom, flt(packing.conversion_factor) or 1
        return False, None, None
    if row.uom == stock_uom:
        return True, stock_uom, 1
    return False, None, None


def _check_uom_and_factor(row, n):
    if not row.uom:
        return
    found, uom, factor = _catalog_unit(row)
    if not found:
        name = _title(row.uom_doctype or "UOM", row.uom, "uom_name")
        frappe.throw(f"Одиниця «{name}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")
    row.conversion_factor = factor  # silently overwritten from the catalog
    if frappe.db.get_value("UOM", uom, "is_integer") and flt(row.qty) != int(flt(row.qty)):
        frappe.throw(f"Кількість у рядку {n} має бути цілою")


def _check_amounts(row, n):
    qty, price, amount = flt(row.qty), flt(row.price), flt(row.amount)
    if price < 0:
        frappe.throw(f"Ціна у рядку {n} не може бути від'ємною")
    if amount < 0:
        frappe.throw(f"Сума у рядку {n} не може бути від'ємною")
    if abs(amount - _round2(qty * price)) <= AMOUNT_TOLERANCE + 1e-9:
        return
    if qty and price == _round2(amount / qty):
        return  # the amount was changed by hand: the price follows from it (А1)
    frappe.throw(f"Сума в рядку {n} не відповідає кількості й ціні")


# operation kind -> title of the table that must not be empty on posting
TABLE_TITLES = {
    "inventory": "Запаси",
    "cash": "Гроші",
    "customer_settlements": "Розрахунки з покупцями",
    "supplier_settlements": "Розрахунки з постачальниками",
    "advance_holders": "Підзвітні особи",
    "payroll_settlements": "Розрахунки з персоналом",
    "fixed_assets": "Майно",
    "commission_out": "Запаси на комісії",
    "commission_in": "Запаси на комісії",
}


def check_required_fields(doc):
    """Save and posting: organization and kind; posting: the warehouse for «Запаси» (KOM-207)."""
    if not doc.get("organization"):
        frappe.throw("Не заповнено поле «Організація»")
    if not doc.get("operation_kind"):
        frappe.throw("Не заповнено поле «Вид операції»")
    if doc.docstatus == 1 or doc.get("_action") == "submit":
        if doc.operation_kind == "inventory" and not doc.get("business_unit"):
            frappe.throw("Не заповнено поле «Склад»")


def check_date_before_start(doc):
    """Save: the date is earlier than accounting_start_date; the check is off when the start date is not set."""
    from hivefirm.company.settings import get_setting

    start = get_setting("accounting_start_date")
    if not start or not doc.get("posting_date"):
        return
    if frappe.utils.getdate(doc.posting_date) >= frappe.utils.getdate(start):
        frappe.throw(f"Дата введення залишків має бути раніше за дату початку обліку ({_format_date(start)})")


def check_period_open(doc):
    """Posting and unposting: the date is not in a closed period; before any register is written."""
    from frappe.beeone.registers.posting import period_locked

    from hivefirm.company.policy import lock_date

    if not period_locked(doc):
        return
    until = lock_date(doc.organization, doc.posting_date or frappe.utils.today())
    if until:
        frappe.throw(f"Дата документа в закритому періоді (до {_format_date(until)})")
    frappe.throw("Дата документа в закритому періоді")


def check_table_not_empty(doc):
    """Posting: the table of the chosen kind has rows."""
    spec = TOTAL_COLUMNS.get(doc.operation_kind)
    if spec and not doc.get(spec[0]):
        frappe.throw(f"Не заповнено список «{TABLE_TITLES[doc.operation_kind]}»")


def warn_repeated_inventory(doc):
    """Posting of «Запаси»: another posted entry of the organization for the warehouse only warns."""
    if doc.operation_kind != "inventory" or not doc.get("business_unit"):
        return
    other = frappe.get_all(
        doc.doctype,
        filters={
            "docstatus": 1,
            "operation_kind": "inventory",
            "organization": doc.organization,
            "business_unit": doc.business_unit,
            "name": ["!=", doc.name],
        },
        fields=["posting_date"],
        order_by="posting_date desc, creation desc",
        limit=1,
        ignore_permissions=True,
    )
    if other:
        warehouse = _title("Business Unit", doc.business_unit, "title")
        frappe.msgprint(
            f"Для складу «{warehouse}» уже є введення залишків від {_format_date(other[0].posting_date)}",
            indicator="orange",
        )


def _row_source(row):
    """(doctype, name) of the cash box or the bank account the row is about; None while it is not chosen."""
    if row.cash_type == "bank":
        return ("Bank Account", row.bank_account) if row.bank_account else None
    return ("Cash Box", row.cash_box) if row.cash_box else None


def check_cash_on_save(doc):
    """Save: cash box and bank account of the organization, currency of the source, rate and amount (KOM-199)."""
    if doc.get("operation_kind") != "cash":
        return
    organization = doc.get("organization")
    organization_title = _title("Organization", organization, "title")
    date = _doc_date(doc)
    for row in doc.get("cash") or []:
        n = row.idx
        if row.cash_box and frappe.db.get_value("Cash Box", row.cash_box, "organization") != organization:
            frappe.throw(
                f"Каса «{_title('Cash Box', row.cash_box, 'title')}» не належить організації «{organization_title}» (рядок {n})"
            )
        if row.bank_account:
            owner = frappe.db.get_value("Bank Account", row.bank_account, ["owner_type", "owner"], as_dict=True)
            if not owner or owner.owner_type != "organization" or owner.owner != organization:
                name = _title("Bank Account", row.bank_account, "title")
                frappe.throw(f"Рахунок «{name}» не належить організації «{organization_title}» (рядок {n})")
        source = _row_source(row)
        if source:
            currency = frappe.db.get_value(source[0], source[1], "currency")
            if currency and row.currency != currency:
                row.currency = currency
                frappe.msgprint(f"Валюта рядка {n} не збігається з валютою каси (рахунку)", indicator="orange")
        if row.exchange_rate in (None, "") and rate_on(row.currency, date) is None:
            continue  # a rate not found yet is reported on posting
        if flt(row.exchange_rate) <= 0:
            frappe.throw(f"Курс у рядку {n} має бути більше нуля")
        if flt(row.exchange_multiplicity) <= 0:
            frappe.throw(f"Кратність у рядку {n} має бути більше нуля")
        expected = accounting_amount(row.amount, row.exchange_rate, row.exchange_multiplicity)
        if abs(flt(row.amount_accounting) - expected) > AMOUNT_TOLERANCE + 1e-9:
            frappe.throw(f"Сума у валюті обліку в рядку {n} не відповідає курсу")


def check_cash_on_submit(doc):
    """Posting: type, cash box or account and amount filled, rate known, no repeated rows (KOM-199)."""
    if doc.get("operation_kind") != "cash":
        return
    date = _doc_date(doc)
    seen = {}
    for row in doc.get("cash") or []:
        n = row.idx
        if not row.cash_type:
            frappe.throw(f"Не заповнено колонку «Тип грошових коштів» у рядку {n} списку «Гроші»")
        if row.cash_type == "cash" and not row.cash_box:
            frappe.throw(f"Не заповнено колонку «Каса» у рядку {n} списку «Гроші»")
        if row.cash_type == "bank" and not row.bank_account:
            frappe.throw(f"Не заповнено колонку «Банківський рахунок» у рядку {n} списку «Гроші»")
        if flt(row.amount) <= 0:
            frappe.throw(f"Не заповнено колонку «Сума» у рядку {n} списку «Гроші»")
        if not flt(row.exchange_rate) or rate_on(row.currency, date) is None:
            frappe.throw(f"Не встановлено курс валюти «{row.currency}» на {_format_date(date)}")
        key = (row.cash_type, row.cash_box if row.cash_type == "cash" else row.bank_account, row.currency)
        if key in seen:
            frappe.throw(f"У рядках {seen[key]} і {n} повторюються дані")
        seen[key] = n


def check_on_validate(doc):
    """Save: required fields, date against the start of accounting, totals from the rows."""
    check_required_fields(doc)
    check_date_before_start(doc)
    check_cash_on_save(doc)
    check_settlements_on_save(doc)
    check_advance_on_save(doc)
    check_assets_on_save(doc)
    check_serials_on_save(doc)
    check_commission_on_save(doc)
    recalc_document_amount(doc)


def check_before_submit(doc):
    """Posting: header, closed period, tables, then the repeat warning (the table checks of KOM-196… run between)."""
    if doc.get("deletion_mark"):
        frappe.throw("Документ позначено на видалення")
    check_required_fields(doc)
    check_period_open(doc)
    check_table_not_empty(doc)
    check_inventory_on_submit(doc)
    check_cash_on_submit(doc)
    check_advance_on_submit(doc)
    check_settlements_on_submit(doc)
    check_payroll_on_submit(doc)
    check_assets_on_submit(doc)
    check_serials_on_submit(doc)
    check_commission_on_submit(doc)
    recalc_document_amount(doc)
    warn_repeated_inventory(doc)


def check_before_cancel(doc):
    """Unposting: the date is not in a closed period."""
    check_period_open(doc)


# ---------------------------------------------------------------- «Підзвітні особи», «Розрахунки з персоналом» (KOM-204)

MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


def _month_label(date):
    date = frappe.utils.getdate(date)
    return f"{MONTHS[date.month - 1]} {date.year}"


def _employee_name(employee):
    return _title("Employee", employee, "title")


def _doc_date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def check_advance_on_save(doc):
    """Save: rate and multiplicity are positive, amount agrees with А2 (a rate not found yet is reported on posting)."""
    if doc.get("operation_kind") != "advance_holders":
        return
    date = _doc_date(doc)
    for row in doc.get("advance_holders") or []:
        n = row.idx
        if row.exchange_rate in (None, "") and rate_on(row.currency, date) is None:
            continue
        if flt(row.exchange_rate) <= 0:
            frappe.throw(f"Курс у рядку {n} має бути більше нуля")
        if flt(row.exchange_multiplicity) <= 0:
            frappe.throw(f"Кратність у рядку {n} має бути більше нуля")
        expected = accounting_amount(row.amount_currency, row.exchange_rate, row.exchange_multiplicity)
        if abs(flt(row.amount) - expected) > AMOUNT_TOLERANCE + 1e-9:
            frappe.throw(f"Сума у валюті обліку в рядку {n} не відповідає курсу")


def check_advance_on_submit(doc):
    """Posting: employee and amount filled, rate known, one employee once per currency."""
    if doc.get("operation_kind") != "advance_holders":
        return
    date = _doc_date(doc)
    seen = {}
    for row in doc.get("advance_holders") or []:
        n = row.idx
        if not row.employee:
            frappe.throw(f"Не заповнено колонку «Підзвітна особа» у рядку {n}")
        if not flt(row.amount_currency):
            frappe.throw(f"Не заповнено колонку «Сума» у рядку {n}")
        if not flt(row.exchange_rate) or rate_on(row.currency, date) is None:
            frappe.throw(f"Не встановлено курс валюти «{row.currency}» на {_format_date(date)}")
        key = (row.employee, row.currency)
        if key in seen:
            frappe.throw(f"У рядках {seen[key]} і {n} повторюються дані")
        seen[key] = n


def check_payroll_on_submit(doc):
    """Posting: employee, month and amount filled; the month is not later than the document month; pairs are unique."""
    if doc.get("operation_kind") != "payroll_settlements":
        return
    limit = frappe.utils.getdate(_doc_date(doc)).replace(day=1)
    seen = {}
    for row in doc.get("payroll_settlements") or []:
        n = row.idx
        if not row.employee:
            frappe.throw(f"Не заповнено колонку «Співробітник» у рядку {n}")
        if not row.pay_period:
            frappe.throw(f"Не заповнено колонку «Місяць розрахунку» у рядку {n}")
        period = frappe.utils.getdate(row.pay_period).replace(day=1)
        if period > limit:
            frappe.throw(f"Місяць розрахунку в рядку {n} пізніший за дату документа")
        if not flt(row.amount):
            frappe.throw(f"Не заповнено колонку «Сума» у рядку {n}")
        key = (row.employee, period)
        if key in seen:
            frappe.throw(
                f"Співробітник «{_employee_name(row.employee)}» за {_month_label(period)} "
                f"вказано в рядках {seen[key]} і {n}"
            )
        seen[key] = n


# ---------------------------------------------------------------- «Майно» (KOM-205)


def accepted_assets(organization):
    """Assets with a balance in the register «Майно» for the organization (already accepted)."""
    return frappe.db.sql_list(
        "select asset from `tabAsset Balance` where organization = %s "
        "group by asset having sum(case when direction = 'receipt' then qty else -qty end) > 0",
        (organization,),
    )


def check_assets_on_save(doc):
    """Save: dates, amounts, department and life of the rows; residual_value is rewritten from the cost and the wear."""
    if doc.get("operation_kind") != "fixed_assets":
        return
    posting = frappe.utils.getdate(doc.posting_date) if doc.get("posting_date") else None
    for row in doc.get("fixed_assets") or []:
        n = row.idx
        if posting and row.acceptance_date and frappe.utils.getdate(row.acceptance_date) > posting:
            frappe.throw("Дата прийняття до обліку не може бути пізнішою за дату введення залишків")
        cost, wear = flt(row.initial_cost), flt(row.accumulated_depreciation)
        if cost < 0 or wear < 0:
            frappe.throw(f"Вартість у рядку {n} не може бути від'ємною")
        if wear > cost:
            frappe.throw(f"Знос у рядку {n} більший за первісну вартість")
        if not row.department:
            frappe.throw(f"Не заповнено колонку «Підрозділ» у рядку {n}")
        if cint(row.remaining_life_months) > cint(row.useful_life_months):
            frappe.throw(f"Залишок строку в рядку {n} більший за строк корисного використання")
        row.residual_value = _round2(cost - wear)


def check_assets_on_submit(doc):
    """Posting: asset, cost, method and life are filled; an asset is used once and is not accepted yet."""
    if doc.get("operation_kind") != "fixed_assets":
        return
    accepted = set(accepted_assets(doc.organization)) if doc.get("organization") else set()
    seen = {}
    for row in doc.get("fixed_assets") or []:
        n = row.idx
        if not row.asset:
            frappe.throw(f"Не заповнено колонку «Майно» у рядку {n}")
        name = _title("Fixed Asset", row.asset, "title")
        if row.asset in seen:
            frappe.throw(f"Майно «{name}» вказано в рядках {seen[row.asset]} і {n}")
        seen[row.asset] = n
        if row.asset in accepted:
            frappe.throw(f"Майно «{name}» вже прийнято до обліку")
        if flt(row.initial_cost) <= 0:
            frappe.throw(f"Не заповнено колонку «Первісна вартість» у рядку {n}")
        if not row.depreciation_method:
            frappe.throw(f"Не заповнено колонку «Метод амортизації» у рядку {n}")
        if cint(row.useful_life_months) <= 0:
            frappe.throw(f"Не заповнено колонку «Строк корисного використання, міс.» у рядку {n}")


# ---------------------------------------------------------------- «Розрахунки з покупцями/постачальниками» (KOM-202)

# operation kind -> (table, documents that may be a settlement document)
SETTLEMENT_KINDS = {
    "customer_settlements": ("customer_settlements", ("Sales Shipment", "Service Act")),
    "supplier_settlements": ("supplier_settlements", ("Purchase Receipt",)),
}


def _document_belongs(row):
    """The settlement document is of the allowed type, posted for the counterparty and the contract of the row."""
    doctype = row.settlement_document_type
    allowed = SETTLEMENT_KINDS["customer_settlements" if row.parentfield == "customer_settlements" else "supplier_settlements"][1]
    if doctype not in allowed or not frappe.db.exists(doctype, row.settlement_document):
        return False
    found = frappe.db.get_value(
        doctype, row.settlement_document, ["counterparty", "contract"], as_dict=True
    )
    return bool(found) and found.counterparty == row.counterparty and found.contract == row.contract


def _order_belongs(doc, row):
    order_doctype = "Customer Order" if row.parentfield == "customer_settlements" else "Supplier Order"
    found = frappe.db.get_value(
        order_doctype, row.order, ["counterparty", "contract", "organization"], as_dict=True
    )
    return (
        bool(found)
        and found.counterparty == row.counterparty
        and found.contract == row.contract
        and found.organization == doc.get("organization")
    )


def check_settlements_on_save(doc):
    """Save: contract, settlement document and order of the row belong together; currency follows the contract;
    rate, multiplicity, accounting amount and due date (KOM-202). The first error in the row order stops the save."""
    spec = SETTLEMENT_KINDS.get(doc.get("operation_kind"))
    if not spec:
        return
    organization = doc.get("organization")
    date = _doc_date(doc)
    for row in doc.get(spec[0]) or []:
        n = row.idx
        if row.contract:
            contract = frappe.db.get_value(
                "Counterparty Contract", row.contract, ["counterparty", "organization"], as_dict=True
            )
            if not contract or contract.counterparty != row.counterparty or contract.organization != organization:
                frappe.throw(
                    f"Договір «{_title('Counterparty Contract', row.contract, 'title')}» не належить "
                    f"контрагенту «{_title('Counterparty', row.counterparty, 'title')}» (рядок {n})"
                )
        if row.settlement_document and not cint(row.settlement_self) and not _document_belongs(row):
            frappe.throw(f"Документ розрахунків у рядку {n} не належить контрагенту й договору")
        if row.order and not _order_belongs(doc, row):
            frappe.throw(
                f"Замовлення «{_title('Customer Order' if spec[0] == 'customer_settlements' else 'Supplier Order', row.order, 'name')}» "
                f"не належить договору «{_title('Counterparty Contract', row.contract, 'title')}» (рядок {n})"
            )
        if row.contract:
            currency = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_currency")
            if currency and row.currency != currency:
                row.currency = currency
                frappe.msgprint(f"Валюта рядка {n} не збігається з валютою договору", indicator="orange")
        if row.exchange_rate not in (None, "") or rate_on(row.currency, date) is not None:
            if flt(row.exchange_rate) <= 0:
                frappe.throw(f"Курс у рядку {n} має бути більше нуля")
            if flt(row.exchange_multiplicity) <= 0:
                frappe.throw(f"Кратність у рядку {n} має бути більше нуля")
            expected = accounting_amount(row.amount_currency, row.exchange_rate, row.exchange_multiplicity)
            if abs(flt(row.amount) - expected) > AMOUNT_TOLERANCE + 1e-9:
                frappe.throw(f"Сума у валюті обліку в рядку {n} не відповідає курсу")
        if (
            row.settlement_type == "debt"
            and not cint(row.overdue)
            and row.payment_due_date
            and doc.get("posting_date")
            and frappe.utils.getdate(row.payment_due_date) < frappe.utils.getdate(doc.posting_date)
        ):
            frappe.throw(f"Строк оплати у рядку {n} не може бути раніше дати документа")


def check_settlements_on_submit(doc):
    """Posting: counterparty, contract, settlement type, settlement document (contract by documents, debt, not
    «self»), amount and the rate of a foreign currency are filled; the first error in the row order stops it (KOM-203)."""
    spec = SETTLEMENT_KINDS.get(doc.get("operation_kind"))
    if not spec:
        return
    from hivefirm.company.settings import get_setting

    use_contracts = cint(get_setting("use_contracts"))
    date = _doc_date(doc)
    for row in doc.get(spec[0]) or []:
        n = row.idx
        if not row.counterparty:
            _required_settlement_column("Контрагент", n)
        if use_contracts and not row.contract:
            _required_settlement_column("Договір", n)
        if not row.settlement_type:
            _required_settlement_column("Тип розрахунків", n)
        if (
            row.settlement_type == "debt"
            and row.contract
            and not cint(row.settlement_self)
            and not row.settlement_document
            and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
        ):
            _required_settlement_column("Документ розрахунків", n)
        if flt(row.amount_currency) <= 0:
            _required_settlement_column("Сума", n)
        if not flt(row.exchange_rate) or rate_on(row.currency, date) is None:
            frappe.throw(f"Не встановлено курс валюти «{row.currency}» на {_format_date(date)}")


def _required_settlement_column(title, n):
    frappe.throw(f"Не заповнено колонку «{title}» у рядку {n}")


# ---------------------------------------------------------------- «Серійні номери запасів» (KOM-197)


def check_serials_on_save(doc):
    """Save: rows of the table agree with the rows of «Запаси» and the catalogs; the first error stops the save."""
    if doc.get("operation_kind") != "inventory":
        return
    from hivefirm.company.doctype.opening_balance_entry.opening_balance_serials import (
        inventory_row,
        serial_belongs,
    )

    seen = set()
    for row in doc.get("inventory_serials") or []:
        number = row.inventory_idx
        stock = inventory_row(doc, number)
        if stock is None:
            frappe.throw(f"Рядок запасів {cint(number)} не знайдено")
        if not cint(frappe.db.get_value("Item", stock.item, "use_serial_numbers")):
            frappe.throw(f"Номенклатура в рядку {cint(number)} не веде облік за серійними номерами")
        if row.serial_number:
            if not serial_belongs(row.serial_number, stock):
                code = _title("Serial Number", row.serial_number, "serial_number")
                frappe.throw(
                    f"Серійний номер „{code}“ не належить номенклатурі „{_item_name(stock.item)}“ (рядок {cint(number)})"
                )
            if row.serial_number in seen:
                frappe.throw(f"Серійний номер „{_title('Serial Number', row.serial_number, 'serial_number')}“ вказано двічі")
            seen.add(row.serial_number)
        if row.bin and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.business_unit:
            cell = _title("Storage Bin", row.bin, "title")
            warehouse = _title("Business Unit", doc.business_unit, "title")
            frappe.throw(f"Комірка „{cell}“ не належить складу „{warehouse}“")


def check_serials_on_submit(doc):
    """Posting: the count of numbers of a row equals qty × factor; the numbers have no balance yet."""
    if doc.get("operation_kind") != "inventory":
        return
    from hivefirm.company.doctype.opening_balance_entry.opening_balance_serials import serial_balance

    counts = {}
    for row in doc.get("inventory_serials") or []:
        counts[cint(row.inventory_idx)] = counts.get(cint(row.inventory_idx), 0) + 1
    for stock in doc.get("inventory") or []:
        if stock.item and cint(frappe.db.get_value("Item", stock.item, "use_serial_numbers")):
            required = flt(stock.qty) * (flt(stock.conversion_factor) or 1)
            if abs(counts.get(stock.idx, 0) - required) > 1e-9:
                frappe.throw(f"Кількість серійних номерів не дорівнює кількості в рядку {stock.idx}")
    for row in doc.get("inventory_serials") or []:
        if row.serial_number and serial_balance(row.serial_number) > 0:
            frappe.throw(f"Серійний номер „{_title('Serial Number', row.serial_number, 'serial_number')}“ уже на складі")


# ---------------------------------------------------------------- «Запаси на комісії» (KOM-206)

COMMISSION_CONTRACT_KINDS = {"commission_out": "with_commission_agent", "commission_in": "with_consignor"}


def check_commission_on_save(doc):
    """Save: contract, variant, batch and unit agree with the catalogs, amounts agree with А1; the first error stops."""
    kind = doc.get("operation_kind")
    if kind not in COMMISSION_CONTRACT_KINDS:
        return
    organization = doc.get("organization")
    for row in doc.get("commission_stock") or []:
        n = row.idx
        if row.contract:
            contract = frappe.db.get_value(
                "Counterparty Contract",
                row.contract,
                ["counterparty", "organization", "contract_kind"],
                as_dict=True,
            )
            if (
                not contract
                or contract.counterparty != row.counterparty
                or contract.organization != organization
                or contract.contract_kind != COMMISSION_CONTRACT_KINDS[kind]
            ):
                title = _title("Counterparty Contract", row.contract, "title")
                frappe.throw(f"Договір «{title}» не є комісійним договором потрібного виду (рядок {n})")
        if not row.counterparty:
            frappe.throw(f"Не заповнено колонку «Контрагент» у рядку {n}")
        if not row.item:
            continue  # the empty column is a check of posting
        _check_variant(row, n)
        _check_batch(row, n)
        _check_uom_and_factor(row, n)
        _check_amounts(row, n)


def check_commission_on_submit(doc):
    """Posting: item and qty are filled; variant and contract when they are kept; the batch is optional."""
    if doc.get("operation_kind") not in COMMISSION_CONTRACT_KINDS:
        return
    from hivefirm.company.settings import get_setting

    use_variants = cint(get_setting("use_item_variants"))
    use_contracts = cint(get_setting("use_contracts"))
    for row in doc.get("commission_stock") or []:
        n = row.idx
        if not row.item:
            frappe.throw(f"Не заповнено колонку «Номенклатура» у рядку {n} списку «Запаси на комісії»")
        if flt(row.qty) <= 0:
            _required_commission_column("Кількість", n)
        if use_variants and frappe.db.get_value("Item", row.item, "use_variants") and not row.item_variant:
            _required_commission_column("Характеристика", n)
        if use_contracts and not row.contract:
            _required_commission_column("Договір", n)


def _required_commission_column(title, n):
    frappe.throw(f"Не заповнено колонку «{title}» у рядку {n}")
