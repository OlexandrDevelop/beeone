# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: entries of the management ledger (KOM-213).

Every kind writes balance entries with the auxiliary account 00 as the correspondence, so that the management balance
and the turnover sheet show the opening balances (the own capital is the difference). The entries are written only
when the amount is not zero; rows are collapsed by account and subconto; a negative amount is a reversal on the same
correspondence (advances, negative balances). The accounting entries (ВЗ-1…ВЗ-13) belong to the subsystem «бухоблік».
Source of truth: docs/компанія/введення-початкових-залишків.md (Види операцій; Рухи по регістрах › Управлінський
регістр; Запаси на комісії); accounts: docs/фінанси/управлінський-план-рахунків.md.
"""

import frappe

DOCTYPE = "Opening Balance Entry"
MANAGEMENT_ENTRY = "Management Entry"
MANAGEMENT_ACCOUNT = "Management Account"

AUXILIARY = "00"
INVENTORY_ACCOUNT = "20.1"
CASH_ACCOUNT = "10.1"
BANK_ACCOUNT = "10.2"
CUSTOMER_ACCOUNT = "30.1"
SUPPLIER_ACCOUNT = "31.1"
ADVANCE_HOLDER_ACCOUNT = "32"
PAYROLL_ACCOUNT = "33"
ASSET_COST_ACCOUNT = "40"
ASSET_DEPRECIATION_ACCOUNT = "41"
COMMISSION_IN_ACCOUNT = "90.1"

RESOURCES = ("amount", "quantity_debit", "quantity_credit", "currency_amount_debit", "currency_amount_credit")


def _money(value) -> float:
    return round(float(value or 0), 2)


def _base_qty(row) -> float:
    return float(row.get("qty") or 0) * float(row.get("conversion_factor") or 1)


def ensure_management_register():
    """Declare «Management Entry» among the registers of the document (idempotent; keeps the other registers)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", MANAGEMENT_ENTRY):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    if MANAGEMENT_ENTRY in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, list(current) + [MANAGEMENT_ENTRY])


def _subconto(chart, account, values) -> dict:
    """{kind: value} for the account: the values are given in the order of its subconto table, a dynamic one as a pair."""
    definitions = frappe.get_all(
        f"{MANAGEMENT_ACCOUNT} Subconto",
        filters={"parent": account, "parenttype": MANAGEMENT_ACCOUNT},
        fields=["reference_doctype"],
        order_by="idx asc",
        ignore_permissions=True,
    )
    result = {}
    for definition, value in zip(definitions, values):
        if value:
            result[definition.reference_doctype] = value
    return result


def _entry(doc, chart, debit, credit, amount, content, debit_values=(), credit_values=(), **resources) -> dict:
    """One normalized entry (rules of `normalize_accounting_entry`); an error cancels the posting."""
    from frappe.beeone.accounting_meta import normalize_accounting_entry

    try:
        normalized = normalize_accounting_entry(
            chart,
            debit,
            credit,
            amount,
            subconto_debit=_subconto(chart, debit, debit_values) if debit else None,
            subconto_credit=_subconto(chart, credit, credit_values) if credit else None,
            **resources,
        )
    except frappe.ValidationError as error:
        frappe.clear_messages()
        reason = str(error.args[0]) if error.args else str(error)
        frappe.throw(f"Не вдалося сформувати управлінську проводку {debit or '—'} — {credit or '—'}: {reason}")
    entry = {
        "organization": doc.organization,
        "debit_account": normalized["debit"].get("account") if debit else None,
        "credit_account": normalized["credit"].get("account") if credit else None,
        "amount": normalized["amount"],
        "content": content,
    }
    for side in ("debit", "credit"):
        side_data = normalized[side]
        if side_data:
            entry["quantity_" + side] = side_data.get("quantity") or 0
            entry["currency_amount_" + side] = side_data.get("currency_amount") or 0
            if side_data.get("currency"):
                entry["currency"] = side_data["currency"]
        for number, sub in enumerate(side_data.get("subconto") or [], 1):
            entry[f"subconto_{side}_type_{number}"] = sub["doctype"] or None
            entry[f"subconto_{side}_{number}"] = str(sub["value"]) if sub["value"] != "" else None
    return entry


def _collapse(items: list[dict]) -> list[dict]:
    """Entries with the same accounts, subconto, currency and content are summed (first occurrence order is kept)."""
    collapsed = {}
    for item in items:
        key = tuple(
            (name, value) for name, value in sorted(item.items(), key=lambda pair: pair[0]) if name not in RESOURCES
        )
        if key in collapsed:
            for name in RESOURCES:
                if name in item:
                    collapsed[key][name] = collapsed[key].get(name, 0) + item[name]
        else:
            collapsed[key] = dict(item)
    result = list(collapsed.values())
    for entry in result:
        for name in RESOURCES:
            if name in entry:
                entry[name] = round(entry[name], 3 if name.startswith("quantity") else 2)
    return result


def _chart():
    return frappe.get_doc("Chart of Accounts", {"account_doctype": MANAGEMENT_ACCOUNT})


def _inventory(doc, chart, table, content) -> list[dict]:
    items = []
    for row in doc.get(table) or []:
        amount = _money(row.get("amount"))
        if not row.get("item") or not amount:
            continue
        items.append(
            _entry(
                doc,
                chart,
                INVENTORY_ACCOUNT,
                AUXILIARY,
                amount,
                content,
                debit_values=(doc.get("business_unit"), row.item, row.get("batch")),
                quantity_debit=_base_qty(row),
            )
        )
    return items


def _commission_in(doc, chart) -> list[dict]:
    items = []
    for row in doc.get("commission_stock") or []:
        amount = _money(row.get("amount"))
        if not row.get("item") or not amount:
            continue
        items.append(
            _entry(
                doc,
                chart,
                COMMISSION_IN_ACCOUNT,
                None,
                amount,
                "Початковий залишок товарів, прийнятих на комісію",
                debit_values=(row.get("counterparty"), row.item),
                quantity_debit=_base_qty(row),
            )
        )
    return items


def _cash(doc, chart) -> list[dict]:
    items = []
    for row in doc.get("cash") or []:
        amount = _money(row.get("amount_accounting"))
        if not amount:
            continue
        bank = row.get("cash_type") == "bank"
        items.append(
            _entry(
                doc,
                chart,
                BANK_ACCOUNT if bank else CASH_ACCOUNT,
                AUXILIARY,
                amount,
                "Початковий залишок на рахунку" if bank else "Початковий залишок готівки",
                debit_values=(row.get("bank_account") if bank else row.get("cash_box"),),
                currency_debit=row.get("currency"),
                currency_amount_debit=_money(row.get("amount")),
            )
        )
    return items


def _settlements(doc, chart) -> list[dict]:
    """Customers: Дт 30.1 / Кт 00; suppliers: Дт 00 / Кт 31.1; an advance is a reversal (minus) on the same accounts."""
    customers = doc.get("operation_kind") == "customer_settlements"
    items = []
    for row in doc.get("customer_settlements" if customers else "supplier_settlements") or []:
        amount = _money(row.get("amount"))
        if not amount:
            continue
        advance = row.get("settlement_type") == "advance"
        sign = -1 if advance else 1
        has_document = row.get("settlement_document_type") and row.get("settlement_document")
        own = advance or row.get("settlement_self") or not has_document
        document = (DOCTYPE, doc.name) if own else (row.settlement_document_type, row.settlement_document)
        values = (row.get("counterparty"), row.get("contract"), document)
        currency_amount = sign * _money(row.get("amount_currency"))
        if customers:
            content = "Початковий аванс покупця" if advance else "Початковий борг покупця"
            items.append(
                _entry(
                    doc, chart, CUSTOMER_ACCOUNT, AUXILIARY, sign * amount, content,
                    debit_values=values, currency_debit=row.get("currency"), currency_amount_debit=currency_amount,
                )
            )  # fmt: skip
        else:
            content = "Початковий аванс постачальнику" if advance else "Початковий борг постачальнику"
            items.append(
                _entry(
                    doc, chart, AUXILIARY, SUPPLIER_ACCOUNT, sign * amount, content,
                    credit_values=values, currency_credit=row.get("currency"), currency_amount_credit=currency_amount,
                )
            )  # fmt: skip
    return items


def _advance_holders(doc, chart) -> list[dict]:
    items = []
    for row in doc.get("advance_holders") or []:
        amount = _money(row.get("amount"))
        if amount:
            items.append(
                _entry(
                    doc, chart, ADVANCE_HOLDER_ACCOUNT, AUXILIARY, amount, "Початковий залишок підзвітної особи",
                    debit_values=(row.get("employee"), (DOCTYPE, doc.name)),
                    currency_debit=row.get("currency"), currency_amount_debit=_money(row.get("amount_currency")),
                )
            )  # fmt: skip
    return items


def _payroll(doc, chart) -> list[dict]:
    return [
        _entry(
            doc, chart, AUXILIARY, PAYROLL_ACCOUNT, _money(row.get("amount")), "Початкова заборгованість із зарплати",
            credit_values=(row.get("employee"),),
        )
        for row in doc.get("payroll_settlements") or []
        if _money(row.get("amount"))
    ]  # fmt: skip


def _assets(doc, chart) -> list[dict]:
    items = []
    for row in doc.get("fixed_assets") or []:
        cost, depreciation = _money(row.get("initial_cost")), _money(row.get("accumulated_depreciation"))
        if cost:
            items.append(
                _entry(
                    doc, chart, ASSET_COST_ACCOUNT, AUXILIARY, cost, "Первісна вартість необоротного активу",
                    debit_values=(row.get("asset"),), quantity_debit=1,
                )
            )  # fmt: skip
        if depreciation:
            items.append(
                _entry(
                    doc, chart, AUXILIARY, ASSET_DEPRECIATION_ACCOUNT, depreciation, "Знос необоротного активу",
                    credit_values=(row.get("asset"),),
                )
            )  # fmt: skip
    return items


def build_management_entries(doc) -> list[dict]:
    """Entries of the management ledger for the kind of the document, collapsed by account and subconto."""
    kind = doc.get("operation_kind")
    chart = _chart()
    if kind == "inventory":
        items = _inventory(doc, chart, "inventory", "Початковий залишок запасів")
    elif kind == "commission_out":
        items = _inventory(
            doc, chart, "commission_stock", "Початковий залишок товарів, переданих комісіонеру"
        )
    elif kind == "commission_in":
        items = _commission_in(doc, chart)
    elif kind == "cash":
        items = _cash(doc, chart)
    elif kind in ("customer_settlements", "supplier_settlements"):
        items = _settlements(doc, chart)
    elif kind == "advance_holders":
        items = _advance_holders(doc, chart)
    elif kind == "payroll_settlements":
        items = _payroll(doc, chart)
    elif kind == "fixed_assets":
        items = _assets(doc, chart)
    else:
        items = []
    return _collapse(items)
