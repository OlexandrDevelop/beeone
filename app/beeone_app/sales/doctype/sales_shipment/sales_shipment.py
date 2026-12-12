# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Sales Shipment document (PRD-008): structure, numbering, registry of parts.

Behaviour, checks and movements are added by later tasks in the files
`sales_shipment_*_checks.py` and `sales_shipment_*_movements.py` of this folder.
"""

import importlib
import pkgutil
from decimal import Decimal
from pathlib import Path

import frappe
from frappe.utils import flt

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.forms import recalculate_totals
from beeone_app.core.numbering import name_for
from beeone_app.sales.doctype.sales_shipment.sales_shipment_balance_checks import check_balances_after_movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_post_checks import check_unpost
from beeone_app.inventory.balances import _allow_negative, _number
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import (
    collect_movements,
    post_check,
    run_post_checks,
    run_save_checks,
    save_check,
)

DEFAULT_PREFIX = "ВН"
PACKAGING = "packaging"
PACKAGING_REGISTER = "Returnable Packaging"
PACKAGING_DIRECTION = "ours_at_counterparty"


def _import_parts() -> None:
    """Import every sales_shipment_*_checks.py and sales_shipment_*_movements.py of the folder."""
    for module in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("sales_shipment_") and module.name.endswith(("_checks", "_movements")):
            importlib.import_module(f"{__package__}.{module.name}")


_import_parts()


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _packaging_rows(doc):
    """(line number, row) of the table «Тара» with a quantity; only the kind «Продаж» has it."""
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_sales_movements import is_sale

    if not is_sale(doc):
        return []
    return [
        (no, row)
        for no, row in enumerate(doc.get(PACKAGING) or [], start=1)
        if row.get("item") and _dec(row.get("quantity")) > 0
    ]


def packaging_movements(doc) -> dict[str, list[dict]]:
    """PRD-191: the rows of the table «Тара» — «Зворотна тара» (Прихід «Наша тара в контрагента»), expense of «Запаси» and
    «Запаси на складах» (or receipt «до відвантаження» of an order warehouse) at the deposit price, debt of the buyer."""
    from beeone_app.sales.doctype.sales_shipment import sales_shipment_settlement_movements as settlements
    from beeone_app.sales.doctype.sales_shipment import sales_shipment_stock_movements as stock
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_sales_movements import accounting_factor

    rows = _packaging_rows(doc)
    result = {
        PACKAGING_REGISTER: [],
        stock.STOCK: [],
        stock.IN_WAREHOUSES: [],
        stock.TO_SHIP: [],
        settlements.SETTLEMENTS: [],
    }
    if not rows:
        return result
    factor = accounting_factor(doc)
    order_warehouse = stock._order_warehouse(doc)
    total_acc = Decimal(0)
    for no, row in rows:
        quantity = float(_dec(row.get("quantity")))
        amount_acc = _dec(row.get("amount")) * factor
        total_acc += amount_acc
        amount = stock._money(amount_acc)
        base = {"organization": doc.get("organization"), "line_no": no, "item": row.item, "item_variant": None,
            "batch": None, "warehouse": doc.get("warehouse")}
        result[PACKAGING_REGISTER].append({"organization": doc.get("organization"), "line_no": no,
            "direction": PACKAGING_DIRECTION, "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"), "item": row.item, "quantity": quantity, "amount": amount,
            "movement": "receipt"})
        result[stock.STOCK].append({**base, "customer_order": None, "qty": -quantity, "amount": -amount,
            "direction": "expense"})
        if order_warehouse:
            result[stock.TO_SHIP].append({**base, "basis_document_type": stock.DOCTYPE, "basis_document": doc.name,
                "qty": quantity, "direction": "receipt"})
        else:
            result[stock.IN_WAREHOUSES].append({**base, "bin": None, "qty": -quantity, "direction": "expense"})
    if doc.get("contract") and total_acc > 0:
        contract = frappe.db.get_value("Counterparty Contract", doc.contract,
            ["settlement_currency", "settlement_mode"], as_dict=True)
        total_cur = sum((_dec(r.get("amount")) for _, r in rows), Decimal(0))
        if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
            total_cur = total_acc / settlements._contract_rate(contract.settlement_currency, doc.get("posting_date"))
        by_documents = bool(contract) and contract.settlement_mode == settlements.BY_DOCUMENTS
        key = (stock.DOCTYPE, doc.name, doc.get("customer_order") or None) if by_documents else (None, None, None)
        result[settlements.SETTLEMENTS].append(
            settlements._settlement_row(doc, contract, key, "receipt", "debt", total_cur, total_acc))
    return result


def ensure_packaging_registers():
    """Declare «Зворотна тара» among the registers of the document (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", PACKAGING_REGISTER):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Sales Shipment")
    if PACKAGING_REGISTER in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Sales Shipment", current + [PACKAGING_REGISTER])


def ensure_management_registers():
    """Declare «Management Entry» among the registers of the document."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", "Management Entry"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Sales Shipment")
    if "Management Entry" in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Sales Shipment", current + ["Management Entry"])


def _packaging_errors(doc) -> list[str]:
    """Control of the stock of the warehouse for the table «Тара»: the demand of its rows together with the own rows
    «Запаси» of the same item is compared with the balance of the item without the rows of this document."""
    from beeone_app.sales.doctype.sales_shipment import sales_shipment_balance_checks as balances

    if _allow_negative():
        return []
    needs: dict[str, float] = {}
    for _no, row in _packaging_rows(doc):
        needs[row.item] = needs.get(row.item, 0.0) + flt(row.get("quantity"))
    if not needs:
        return []
    for _no, row, item in balances._stock_rows(doc):
        if item and row.item in needs and balances._is_own(row):
            needs[row.item] += balances._base_qty(row)
    errors = []
    for item, need in needs.items():
        have = balances._balance(doc, "Stock",
            {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": item})
        if have - need < 0:
            name = frappe.db.get_value("Item", item, "item_name") or item
            errors.append(
                f"Недостатньо залишку „{name}“ на складі „{balances._title('Business Unit', doc.get('warehouse'))}“: "
                f"потрібно {_number(need)}, є {_number(have)}"
            )
    return errors


@post_check
def check_packaging_stock_on_post(doc):
    errors = _packaging_errors(doc)
    if errors:
        frappe.throw(errors, as_list=True)


@save_check
def check_packaging_stock_on_posted_edit(doc):
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is not None and before.docstatus == 1 and doc.docstatus == 1:
        check_packaging_stock_on_post(doc)


class SalesShipment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        recalculate_totals(self)
        run_save_checks(self)

    def before_submit(self):
        run_post_checks(self)
        ensure_packaging_registers()
        ensure_management_registers()

    def before_cancel(self):
        check_unpost(self)

    def check_balances(self):
        """After the movements are written (BeeOneDocument.post_movements / repost): the balance checks of a posting."""
        if self.docstatus == 1:
            check_balances_after_movements(self)

    def make_movements(self):
        result = collect_movements(self)
        # PRD-191: the table «Тара» adds rows to its own register and to the stock and settlement registers
        packaging = packaging_movements(self)
        for register, rows in packaging.items():
            if rows:
                result[register] = list(result.get(register) or []) + rows
        if packaging.get("Stock"):
            # УП-ВН-3 (T-2842): the deposit of the packaging in the management ledger
            from beeone_app.finance.management_postings import packaging_entries

            result["Management Entry"] = list(result.get("Management Entry") or []) + packaging_entries(
                self, packaging["Stock"], supplier=False
            )
        return result
