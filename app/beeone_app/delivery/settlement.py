# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Cash on delivery, the commission and the delivery cost: movements, entries ЕН-1, ЕН-2, НД-1…НД-3
(docs/доставка/гроші-і-проводки.md; рішення М1…М10).

* A waybill is posted by the system when it becomes «Отримана» (date `received_at`); only a waybill with cash on delivery has
  movements. The debt of the buyer is closed and the debt of the delivery service (377, К = Nova Poshta) is born.
* «Надходження на рахунок» of the kind «Від служби доставки» closes the debt by the breakdown: Д 311 К 377 (the credited
  amount), Д 93 К 377 (the commission), Д 631 К 377 (the delivery cost held back).
* The delivery cost for our account is NOT written by the waybill (М5): it comes with the act of the service.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.delivery import constants as k
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.money_bank import bank_money_side

DEBT_ACCOUNT = "377"
PAYABLE_ACCOUNT = "631"
EXPENSE_ACCOUNT = "93"
KIND = "from_delivery_service"
DELIVERY_REGISTRY_SETTLEMENTS = [k.REGISTER, "Customer Settlements"]
MSG_NO_COUNTERPARTY = "У служби доставки не вказано контрагента — післяплату неможливо облікувати"
MSG_NO_ITEM = "У налаштуванні служби доставки не вказано статтю {0}"
MSG_BREAKDOWN_SUM = "Сума розшифровки ЕН {0} не збігається з післяплатою"


# ---------------------------------------------------------------- the register and the movement lists
def ensure_register():
    """The platform Register «Розрахунки зі службами доставки» (accumulation, balance) and its index; idempotent."""
    if not frappe.db.exists("DocType", "Register") or not frappe.db.exists("DocType", k.REGISTER):
        return

    def dimension(name, restrict=0):
        return {"doctype": "Register Field", "fieldname": name, "role": "Dimension", "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Balance", "registrar_type_field": "registrar_type", "registrar_field": "registrar",
        "line_no_field": "line_no", "date_field": "posting_date", "time_field": "posting_time", "direction_field": "direction",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [dimension("organization", 1), dimension("provider"), dimension("waybill"), dimension("currency"),
              {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
              {"doctype": "Register Field", "fieldname": "commission", "role": "Resource"},
              {"doctype": "Register Field", "fieldname": "delivery_fee", "role": "Resource"}]
    reg = frappe.get_doc("Register", k.REGISTER) if frappe.db.exists("Register", k.REGISTER) else frappe.get_doc({"doctype": "Register", "register_doctype": k.REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", [])  # a negative balance is shown in the report in red, never blocked
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)
    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        db.ensure_columns_index("tab" + k.REGISTER, "delivery_settlements_waybill", ["organization", "provider", "waybill"])
    except Exception:
        frappe.log_error("Delivery Settlements: indexes were not created")
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def ensure_movement_registers():
    """The registers an express waybill writes (Document Movements); the registers must exist."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    wanted = [k.REGISTER, "Customer Settlements"]
    if not all(frappe.db.exists("Register", name) for name in wanted):
        return
    current = list(meta.movement_registers(k.WAYBILL))
    merged = wanted + [name for name in current if name not in wanted]
    if current != merged:
        from beeone_app.hooks import ensure_document_movements

        ensure_document_movements(k.WAYBILL, merged)


# ---------------------------------------------------------------- the waybill
def provider_counterparty(waybill):
    return frappe.db.get_value(k.PROVIDER, waybill.provider, "counterparty")


def service_contract(waybill):
    return frappe.db.get_value(k.SETTING, waybill.setting, "contract")


def check_postable(waybill):
    if waybill.cod_enabled:
        if not provider_counterparty(waybill):
            frappe.throw(_(MSG_NO_COUNTERPARTY))


def delivery_movements(waybill):
    if not waybill.cod_enabled or flt(waybill.cod_amount) <= 0:
        return []
    return [{
        "organization": waybill.organization, "provider": waybill.provider, "waybill": waybill.name, "currency": c.accounting_currency(),
        "amount": flt(waybill.cod_amount), "commission": 0, "delivery_fee": 0, "direction": "receipt",
    }]


def customer_movements(waybill):
    """The buyer paid through the service: an expense of the debt of the shipment, or — for an order without a shipment —
    a receipt of the advance with this waybill as its document."""
    if not waybill.cod_enabled or flt(waybill.cod_amount) <= 0:
        return []
    amount = flt(waybill.cod_amount)
    counterparty, contract = waybill.counterparty, waybill.contract
    mode = frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") if contract else None
    row = {"organization": waybill.organization, "counterparty": counterparty, "contract": contract,
           "customer_order": waybill.customer_order or None}
    if waybill.sales_shipment:
        row.update(settlement_type="debt", amount_currency=-amount, amount=-amount, direction="expense",
                   settlement_document_type=k.SHIPMENT if mode == "by_documents" else None,
                   settlement_document=waybill.sales_shipment if mode == "by_documents" else None)
    else:
        row.update(settlement_type="advance", amount_currency=amount, amount=amount, direction="receipt",
                   settlement_document_type=k.WAYBILL, settlement_document=waybill.name)
    return [row]


def post_received(waybill):
    """The system posts the waybill when it is received, by the date of the receipt (the first open day when the period is closed)."""
    from frappe.beeone.registers import posting

    if waybill.docstatus != 0 or not waybill.cod_enabled:
        return False
    day = getdate(waybill.received_at or nowdate())
    waybill.posting_date = day
    for _step in range(800):
        if not posting.period_locked(waybill):
            break
        day = add_days(day, 1)
        waybill.posting_date = day
    else:
        return False
    if day != getdate(waybill.received_at or nowdate()):
        from beeone_app.delivery.waybill import add_event

        add_event(waybill, "error", _("Період закрито: ЕН проведено датою {0}").format(day))
    try:
        waybill.flags.system_update = True
        waybill.submit()
    except Exception as exc:
        waybill.reload()
        waybill.last_error = str(exc)[:250]
        waybill.flags.system_update = True
        waybill.save(ignore_permissions=True)
        return False
    return True


# ---------------------------------------------------------------- the entries of the waybill
@rule("ЕН-1", k.WAYBILL, source="register:Customer Settlements", when=lambda ctx: bool(ctx.doc.sales_shipment) and bool(ctx.row))
def rule_en_1(ctx: PostingContext):
    return _waybill_entries(ctx, "Оплата післяплатою (відвантаження)")


@rule("ЕН-2", k.WAYBILL, source="register:Customer Settlements", when=lambda ctx: not ctx.doc.sales_shipment and bool(ctx.row))
def rule_en_2(ctx: PostingContext):
    return _waybill_entries(ctx, "Оплата замовлення через службу доставки (аванс)")


def _waybill_entries(ctx, content):
    doc = ctx.doc
    counterparty, contract = provider_counterparty(doc), service_contract(doc)
    opposite = {"dr": DEBT_ACCOUNT, "dr_subconto": c.lenient(DEBT_ACCOUNT, counterparty=counterparty, contract=contract)}
    return c.settlement_entries(ctx, "Customer Settlements", {"debt": "cr", "advance": "cr"}, opposite, content)


# ---------------------------------------------------------------- «Надходження на рахунок»: «Від служби доставки»
def _rows(doc):
    return doc.get("delivery_breakdown") or []


def _sum(doc, field):
    return sum((c.d(r.get(field)) for r in _rows(doc)), c.d(0))


def _is_kind(ctx):
    return c.kind(ctx.doc) == KIND


def _service_side(doc, side, amount):
    counterparty = doc.get("counterparty") or frappe.db.get_value(k.PROVIDER, doc.get("delivery_provider"), "counterparty")
    sub = c.lenient(DEBT_ACCOUNT, counterparty=counterparty, contract=doc.get("delivery_contract"))
    return {side: DEBT_ACCOUNT, f"{side}_subconto": sub}


@rule("НД-1", "Bank Receipt", when=lambda ctx: _is_kind(ctx) and _sum(ctx.doc, "net_amount") > 0)
def rule_nd_1(ctx: PostingContext):
    doc = ctx.doc
    amount = _sum(doc, "net_amount")
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(_service_side(doc, "cr", amount))
    entry["content"] = "Зараховано післяплату від служби доставки"
    return [entry]


@rule("НД-2", "Bank Receipt", when=lambda ctx: _is_kind(ctx) and _sum(ctx.doc, "commission") > 0)
def rule_nd_2(ctx: PostingContext):
    doc = ctx.doc
    amount = _sum(doc, "commission")
    setting = _setting_of(doc)
    item = frappe.db.get_value(k.SETTING, setting, "commission_expense_item") if setting else None
    entry = {"dr": EXPENSE_ACCOUNT, "dr_subconto": c.lenient(EXPENSE_ACCOUNT, income_expense_item=item, department=doc.get("department")),
             "amount": c.base(doc, amount), "content": "Комісія служби доставки за переказ"}
    entry.update(_service_side(doc, "cr", amount))
    return [entry]


@rule("НД-3", "Bank Receipt", when=lambda ctx: _is_kind(ctx) and _sum(ctx.doc, "delivery_fee") > 0)
def rule_nd_3(ctx: PostingContext):
    doc = ctx.doc
    amount = _sum(doc, "delivery_fee")
    counterparty = doc.get("counterparty") or frappe.db.get_value(k.PROVIDER, doc.get("delivery_provider"), "counterparty")
    entry = {"dr": PAYABLE_ACCOUNT, "dr_subconto": c.lenient(PAYABLE_ACCOUNT, counterparty=counterparty, contract=doc.get("delivery_contract")),
             "amount": c.base(doc, amount), "content": "Утримано вартість доставки з переказу"}
    entry.update(_service_side(doc, "cr", amount))
    return [entry]


def _setting_of(doc):
    rows = _rows(doc)
    if not rows:
        return None
    return frappe.db.get_value(k.WAYBILL, rows[0].waybill, "setting")


# ---------------------------------------------------------------- the debt of the service
def debt_of(waybill):
    """The debt of the service by a waybill: what it received less what it has transferred (register balance)."""
    value = frappe.db.sql("select coalesce(sum(amount), 0) from `tabDelivery Settlements` where waybill = %s", (waybill,))[0][0]
    return flt(value, 2)


def open_waybills(organization, provider, exclude=()):
    """The received waybills with cash on delivery and a debt of the service (candidates of a breakdown)."""
    rows = frappe.get_all(k.WAYBILL, filters={"organization": organization, "provider": provider, "state": k.RECEIVED, "cod_enabled": 1, "docstatus": 1},
                          fields=["name", "number", "cod_amount", "received_at"], order_by="received_at, name", limit_page_length=0)
    return [r for r in rows if r.name not in exclude and debt_of(r.name) > 0]


# ---------------------------------------------------------------- the Bank Receipt of the kind
def bank_receipt_movements(receipt):
    """Delivery Settlements: an expense per row of the breakdown (the commission and the delivery cost in their own resources)."""
    if receipt.get("operation_kind") != KIND:
        return []
    rows = []
    for row in _rows(receipt):
        cod = flt(row.cod_amount)
        rows.append({
            "organization": receipt.organization, "provider": receipt.get("delivery_provider"), "waybill": row.waybill,
            "currency": receipt.get("currency") or c.accounting_currency(), "amount": -cod,
            "commission": -flt(row.commission), "delivery_fee": -flt(row.delivery_fee), "direction": "expense",
        })
    return rows


def check_breakdown(receipt):
    """The checks of the posting of the kind (docs «Перевірки при проведенні»)."""
    if receipt.get("operation_kind") != KIND:
        return
    rows = _rows(receipt)
    if not rows:
        frappe.throw(_("Не заповнено розшифровку переказів служби доставки"))
    provider = receipt.get("delivery_provider")
    if not provider or not frappe.db.get_value(k.PROVIDER, provider, "counterparty"):
        frappe.throw(_(MSG_NO_COUNTERPARTY))
    total = 0.0
    seen = set()
    for row in rows:
        waybill = frappe.db.get_value(k.WAYBILL, row.waybill, ["organization", "provider", "state", "cod_enabled", "cod_amount", "setting", "number"], as_dict=True)
        if not waybill or waybill.organization != receipt.organization or waybill.provider != provider:
            frappe.throw(_("ЕН {0} не належить організації й службі документа").format(row.waybill))
        if row.waybill in seen:
            frappe.throw(_("ЕН {0} повторюється в розшифровці").format(waybill.number))
        seen.add(row.waybill)
        debt = debt_of(row.waybill)
        closed_here = frappe.db.get_value(k.WAYBILL, row.waybill, "bank_receipt")
        if debt <= 0 or (closed_here and closed_here != receipt.get("name")):
            frappe.throw(_("ЕН {0} уже закрито переказом {1}").format(waybill.number, closed_here or ""))
        if flt(row.commission) < 0 or flt(row.delivery_fee) < 0 or flt(row.commission) + flt(row.delivery_fee) > flt(waybill.cod_amount) + 0.005:
            frappe.throw(_(MSG_BREAKDOWN_SUM).format(waybill.number))
        total += flt(row.cod_amount) - flt(row.commission) - flt(row.delivery_fee)
        item = frappe.db.get_value(k.SETTING, waybill.setting, ["cash_flow_item", "commission_expense_item", "delivery_expense_item"], as_dict=True)
        if flt(row.commission) and not item.commission_expense_item:
            frappe.throw(_(MSG_NO_ITEM).format("«Комісія за переказ»"))
    if abs(round(total, 2) - flt(receipt.get("document_amount"))) > 0.005:
        frappe.throw(_("Сума розшифровки {0} не збігається з сумою платежу {1}").format(round(total, 2), receipt.get("document_amount")))


def fill_breakdown_row(row):
    """cod_amount, number and net_amount of a row from its waybill."""
    data = frappe.db.get_value(k.WAYBILL, row.waybill, ["number", "cod_amount"], as_dict=True) or {}
    row.number, row.cod_amount = data.get("number"), flt(data.get("cod_amount"))
    row.net_amount = round(flt(row.cod_amount) - flt(row.commission) - flt(row.delivery_fee), 2)


def after_receipt_posted(receipt, unpost=False):
    """The waybills get (or lose) the data of the transfer."""
    if receipt.get("operation_kind") != KIND:
        return
    for row in _rows(receipt):
        values = ({"transferred_amount": 0, "transfer_date": None, "withheld_commission": 0, "bank_receipt": None} if unpost else
                  {"transferred_amount": flt(row.net_amount), "transfer_date": receipt.get("posting_date"),
                   "withheld_commission": flt(row.commission), "bank_receipt": receipt.get("name")})
        frappe.db.set_value(k.WAYBILL, row.waybill, values, update_modified=False)
        if not unpost:
            _event(row.waybill, _("Переказ {0} зараховано: {1}").format(receipt.get("name"), row.net_amount))


def _event(waybill, text):
    from beeone_app.delivery.waybill import log_event

    log_event(waybill, "transfer_received", text)


def fill_by_provider(receipt):
    """«Заповнити за службою»: the received waybills with a debt, not yet in the breakdown."""
    present = {r.waybill for r in _rows(receipt)}
    for w in open_waybills(receipt.organization, receipt.get("delivery_provider"), present):
        receipt.append("delivery_breakdown", {"waybill": w.name, "number": w.number, "cod_amount": w.cod_amount, "commission": 0,
                                              "delivery_fee": 0, "net_amount": w.cod_amount})


@frappe.whitelist()
def fill_receipt_rows(doc):
    """«Заповнити за службою»: the rows of the breakdown for the form (the received waybills with a debt, the ones in the form kept)."""
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    receipt = frappe.get_doc(doc) if isinstance(doc, dict) else doc
    frappe.has_permission("Bank Receipt", "write", throw=True)
    if not receipt.get("delivery_provider"):
        frappe.throw(_("Вкажіть службу доставки"))
    rows = [{"waybill": r.waybill, "number": r.number, "cod_amount": r.cod_amount, "commission": r.commission, "delivery_fee": r.delivery_fee,
             "net_amount": r.net_amount} for r in receipt.get("delivery_breakdown") or []]
    present = {r["waybill"] for r in rows}
    for w in open_waybills(receipt.organization, receipt.get("delivery_provider"), present):
        rows.append({"waybill": w.name, "number": w.number, "cod_amount": w.cod_amount, "commission": 0, "delivery_fee": 0, "net_amount": w.cod_amount})
    return rows
