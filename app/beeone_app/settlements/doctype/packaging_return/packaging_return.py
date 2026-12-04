# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Packaging Return document (VZR-032, VZR-033, VZR-034): structure, numbering, total, rights by
kind, the amount of the return (A1), the checks on save and posting and the movements (docs/взаєморозрахунки/повернення-тари.md,
«Рухи по регістрах»): «Зворотна тара», «Запаси», «Запаси на складах», the settlements and the management ledger.
The accounting entries ТР-3, ТР-4 are made by BUH-260.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt, formatdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.settlements import packaging

DEFAULT_PREFIX = "ПТ"

# the roles that work with every kind, and the role of each kind (Менеджер із закупівель / Менеджер з продажу)
ALL_KIND_ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор", "System Manager")
KIND_ROLES = {"to_supplier": "Закупівельник", "from_customer": "Менеджер з продажу"}

# the direction of the register «Returnable Packaging» of each kind
DIRECTIONS = {"to_supplier": "counterparty_at_us", "from_customer": "ours_at_counterparty"}

DOCTYPE = "Packaging Return"
PACKAGING = "Returnable Packaging"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
CUSTOMER_SETTLEMENTS = "Customer Settlements"
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [PACKAGING, STOCK, IN_WAREHOUSES, SUPPLIER_SETTLEMENTS, CUSTOMER_SETTLEMENTS, MANAGEMENT_ENTRY]
BY_DOCUMENTS = "by_documents"
# kind -> (settlement register, document that moved the packaging, order field of the register, management entry)
KINDS = {
    "to_supplier": (SUPPLIER_SETTLEMENTS, "Purchase Receipt", "supplier_order", "УП-ТР-1", "Повернення тари постачальнику"),
    "from_customer": (CUSTOMER_SETTLEMENTS, "Sales Shipment", "customer_order", "УП-ТР-2", "Повернення тари від покупця"),
}


def check_kind_right(doc):
    """Only the accountant (and heads) work with both kinds, the managers only with their own kind."""
    roles = set(frappe.get_roles())
    if roles.intersection(ALL_KIND_ROLES) or KIND_ROLES.get(doc.operation_kind) in roles:
        return
    frappe.throw(_("Недостатньо прав для виду операції „{0}“").format(_(doc.operation_kind)), frappe.PermissionError)


def direction_of(kind):
    return DIRECTIONS.get(kind or "from_customer")


def _round(value, places=2):
    """Commercial rounding (half up), as in the amounts of HiveBooks."""
    return float(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def _value(row, key):
    return row.get(key) if hasattr(row, "get") else getattr(row, key, None)


def _key_filters(doc, **extra):
    filters = {"direction": direction_of(doc.get("operation_kind")), "counterparty": doc.get("counterparty")}
    for fieldname in ("organization", "contract"):
        if doc.get(fieldname):
            filters[fieldname] = doc.get(fieldname)
    filters.update(extra)
    return filters


def register_balances(doc):
    """{item: [quantity, amount]} of the register on the date of `doc`; a draft has no movements of its own yet."""
    if not (doc.get("counterparty") and doc.get("posting_date")):
        return {}
    rows = packaging.balances(at=doc.get("posting_date"), filters=_key_filters(doc), group_by=["item"])
    result = {}
    for row in rows:
        quantity, amount = flt(row.get("quantity"), 3), flt(row.get("amount"), 2)
        result[row.get("item")] = [quantity, amount]
    return result


def recalc_amounts(doc):
    """A1: `amount` and `price` of the rows from the register balance; rows of one item take the balance in turn."""
    left = register_balances(doc)
    for row in doc.get("packaging") or []:
        quantity = flt(_value(row, "quantity"), 3)
        balance = left.get(_value(row, "item"))
        if not balance or quantity <= 0 or balance[0] <= 0:
            amount = 0.0
        elif abs(quantity - balance[0]) < packaging.QUANTITY_EPSILON:
            amount = balance[1]
        else:
            amount = _round(balance[1] * quantity / balance[0])
        row.amount = flt(amount, 2)
        row.price = _round(amount / quantity) if quantity > 0 else 0.0
        if balance:
            balance[0] -= quantity
            balance[1] = flt(balance[1] - amount, 2)
    doc.total_amount = flt(sum(flt(row.amount) for row in doc.get("packaging") or []), 2)


def _item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def check_contract(doc):
    """The contract must be the contract of the counterparty and the organization with packaging left in the direction."""
    contract = doc.get("contract")
    if not contract:
        return
    values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
    fits = bool(values) and values.counterparty == doc.counterparty
    if fits and values.organization and doc.organization:
        fits = values.organization == doc.organization
    if fits:
        rows = packaging.balances(at=doc.get("posting_date"), filters=_key_filters(doc), group_by=["item"])
        fits = any(flt(row.get("quantity"), 3) > 0 for row in rows)
    if not fits:
        frappe.throw(_("Договір {0} не підходить до цього документа").format(contract), frappe.ValidationError)


def check_warehouse(doc):
    warehouse = doc.get("warehouse")
    if not warehouse or not frappe.get_meta("Business Unit").has_field("organization"):
        return
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    if owner and doc.organization and owner != doc.organization:
        frappe.throw(_("Склад {0} належить іншій організації").format(warehouse), frappe.ValidationError)


def check_rows(doc):
    for row in doc.get("packaging") or []:
        number = row.get("idx")
        if row.get("item"):
            item_type, is_group = frappe.db.get_value("Item", row.item, ["item_type", "is_group"]) or (None, 0)
            if is_group or item_type != "stock":
                frappe.throw(
                    _("Тара, рядок {0}: {1} не є запасом").format(number, _item_title(row.item)), frappe.ValidationError
                )
        if flt(row.get("quantity")) <= 0:
            frappe.throw(_("Тара, рядок {0}: кількість має бути більше нуля").format(number), frappe.ValidationError)


def check_quantities(doc):
    """On posting: the quantity of each packaging does not exceed the balance of the counterparty."""
    returned = {}
    for row in doc.get("packaging") or []:
        returned[row.item] = returned.get(row.item, 0.0) + flt(row.quantity, 3)
    left = register_balances(doc)
    for item, quantity in returned.items():
        have = left.get(item, [0.0, 0.0])[0]
        if quantity > have + packaging.QUANTITY_EPSILON:
            frappe.throw(
                _("Тару {0} повертають у кількості {1}, а в контрагента {2}: {3}").format(
                    _item_title(item),
                    packaging._number(quantity),
                    frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") or doc.counterparty,
                    packaging._number(have),
                ),
                frappe.ValidationError,
            )


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


def _rows(doc):
    """(line number, row) of the table «Тара» with an item and a quantity."""
    return [
        (no, row)
        for no, row in enumerate(doc.get("packaging") or [], start=1)
        if row.get("item") and flt(row.get("quantity"), 3) > 0
    ]


def settlement_document(doc, register, basis_type, items):
    """The invoice that moved the packaging; of several the earliest with an unpaid debt (None unless «by documents»)."""
    contract = doc.get("contract")
    if not contract or frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") != BY_DOCUMENTS:
        return None
    meta = frappe.get_meta(basis_type)
    field = meta.get_field("packaging")
    if not field or not field.options or not items:
        return None
    parents = {
        row.parent
        for row in frappe.get_all(
            field.options, filters={"parenttype": basis_type, "item": ["in", list(items)]}, fields=["parent"],
            ignore_permissions=True,
        )
    }
    header = {"docstatus": 1, "counterparty": doc.counterparty, "contract": contract, "name": ["in", list(parents)]}
    if doc.get("organization"):
        header["organization"] = doc.organization
    candidates = frappe.get_all(
        basis_type, filters=header, fields=["name"], order_by="posting_date asc, creation asc", ignore_permissions=True
    ) if parents else []
    names = [row.name for row in candidates]
    if len(names) <= 1:
        return names[0] if names else None
    from frappe.beeone.registers.query import balance

    rows = balance(
        register, at=doc.get("posting_date"),
        filters={"counterparty": doc.counterparty, "contract": contract, "settlement_type": "debt",
                 "settlement_document_type": basis_type},
        group_by=["settlement_document"], resources=["amount"],
    )
    unpaid = {row.get("settlement_document") for row in rows if abs(flt(row.get("amount"), 2)) > 0.005}
    return next((name for name in names if name in unpaid), names[0])


def _contract_currency_amount(doc, amount):
    """The amount in the settlement currency of the contract (the accounting currency when none)."""
    currency = frappe.db.get_value("Counterparty Contract", doc.contract, "settlement_currency") if doc.get("contract") else None
    if not currency:
        return None, amount
    from beeone_app.sales.doctype.customer_order import pricing as sales_pricing

    rate, multiplicity = sales_pricing._currency_rate(currency, doc.get("posting_date"))
    return currency, _round(Decimal(str(amount)) / (rate / (multiplicity or Decimal(1))))


def packaging_movements(doc) -> dict[str, list[dict]]:
    kind = doc.get("operation_kind") or "from_customer"
    register, basis_type, order_field, _code, _title = KINDS[kind]
    rows = _rows(doc)
    result = {name: [] for name in MOVEMENT_REGISTERS}
    if not rows:
        return result
    outgoing = kind == "to_supplier"
    sign = -1 if outgoing else 1
    for no, row in rows:
        quantity, amount = flt(row.quantity, 3), flt(row.amount, 2)
        base = {"organization": doc.organization, "line_no": no, "item": row.item, "item_variant": None, "batch": None}
        result[PACKAGING].append({
            "organization": doc.organization, "line_no": no, "direction": direction_of(kind),
            "counterparty": doc.counterparty, "contract": doc.get("contract"), "item": row.item,
            "quantity": -quantity, "amount": -amount, "movement": "expense",
        })
        stock_direction = "expense" if outgoing else "receipt"
        result[STOCK].append({**base, "warehouse": doc.warehouse, "customer_order": None, "qty": sign * quantity,
            "amount": sign * amount, "direction": stock_direction})
        result[IN_WAREHOUSES].append({**base, "warehouse": doc.warehouse, "bin": None, "qty": sign * quantity,
            "direction": stock_direction})
    total = flt(sum(flt(row.amount, 2) for _no, row in rows), 2)
    if doc.get("contract") and total > 0:
        document = settlement_document(doc, register, basis_type, {row.item for _no, row in rows})
        currency, in_currency = _contract_currency_amount(doc, total)
        result[register].append({
            "organization": doc.organization, "counterparty": doc.counterparty, "contract": doc.contract,
            "settlement_document_type": basis_type if document else None, "settlement_document": document,
            order_field: None, "settlement_type": "debt",
            "amount_currency": -flt(in_currency, 2), "amount": -total, "direction": "expense",
        })
    return result


def management_entries(doc) -> list[dict]:
    """УП-ТР-1 (to a supplier) Дт 31.1 Кт 20.1; УП-ТР-2 (from a customer) Дт 20.1 Кт 30.1, on `amount` of the row."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    kind = doc.get("operation_kind") or "from_customer"
    register, basis_type, _order, code, title = KINDS[kind]
    rows = [(no, row) for no, row in _rows(doc) if flt(row.amount, 2)]
    if not rows:
        return []
    chart = _chart()
    document = settlement_document(doc, register, basis_type, {row.item for _no, row in rows})
    pair = (basis_type, document) if document else None
    entries = []
    for _no, row in rows:
        amount = flt(row.amount, 2)
        quantity = flt(row.quantity, 3)
        stock = (doc.warehouse, row.item)
        partner = (doc.counterparty, doc.get("contract"), pair)
        currency, in_currency = _contract_currency_amount(doc, amount)
        side = {"currency": currency, "currency_amount": in_currency} if currency else {}
        if kind == "to_supplier":
            entries.append(_entry(
                doc, chart, "31.1", "20.1", amount, f"{code} {title}", partner, stock, quantity_credit=quantity,
                **{f"{k}_debit": v for k, v in side.items()},
            ))
        else:
            entries.append(_entry(
                doc, chart, "20.1", "30.1", amount, f"{code} {title}", stock, partner, quantity_debit=quantity,
                **{f"{k}_credit": v for k, v in side.items()},
            ))
    return entries


class PackagingReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Повернення тари {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        check_kind_right(self)
        check_contract(self)
        check_warehouse(self)
        check_rows(self)
        recalc_amounts(self)

    def before_submit(self):
        check_kind_right(self)
        if not self.get("packaging"):
            frappe.throw(_("Заповніть табличну частину „Тара“"), frappe.ValidationError)
        check_quantities(self)
        ensure_movement_registers()

    def make_movements(self):
        result = packaging_movements(self)
        result[MANAGEMENT_ENTRY] = management_entries(self)
        return result

    def check_balances(self):
        """The packaging balance of the counterparty may not go below zero (VZR-031), also on unposting."""
        packaging.check_packaging(self, self._collect_movements())
