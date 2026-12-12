# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Purchase Receipt document (ZAK-027): structure, numbering, checks, totals and register movements.

Source of truth: docs/закупівлі/прибуткова-накладна.md. The movements are in purchase_receipt_movements.py, the checks in
purchase_receipt_checks.py, the behaviour of the fields in purchase_receipt_form.py, the filling on the basis of a Supplier
Order (А6з) in purchase_receipt_basis.py, the batches and the serial numbers created on posting in
purchase_receipt_references.py; the algorithms А1з–А3з are shared with the Supplier Order (beeone_app/purchases/pricing.py).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.purchases import pricing

DEFAULT_PREFIX = "ПН"
TABLES = ("inventory", "expenses", "assets")
PACKAGING_REGISTER = "Returnable Packaging"
PACKAGING_DIRECTION = "counterparty_at_us"


def _dec(value):
    return Decimal(str(value or 0))


def _money(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _packaging_rows(doc):
    """(line number, row) of the table «Тара» with a quantity; only the kind «Від постачальника» has it."""
    from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_movements as movements

    if movements._kind(doc) != movements.FROM_SUPPLIER:
        return []
    return [(no, row) for no, row in enumerate(doc.get("packaging") or [], start=1)
        if row.get("item") and _dec(row.get("quantity")) > 0]


def _packaging_amount(doc, row):
    """Deposit of a row in the accounting currency (the amount is without VAT)."""
    from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_movements as movements

    return _dec(row.get("amount")) * movements._factor(doc)


def packaging_movements(doc) -> dict[str, list[dict]]:
    """ZAK-042: the rows of the table «Тара» — «Зворотна тара» (Прихід «Тара контрагента в нас»), «Запаси» and «Запаси на
    складах» (or «Запаси до отримання» of an order warehouse) at the deposit price, «Розрахунки з постачальниками» (debt)."""
    from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_movements as m

    rows = _packaging_rows(doc)
    result = {PACKAGING_REGISTER: [], m.STOCK: [], m.IN_WAREHOUSES: [], m.TO_RECEIVE: [], m.SETTLEMENTS: []}
    if not rows:
        return result
    order_warehouse = m._order_warehouse(doc)
    total_acc = Decimal(0)
    for no, row in rows:
        quantity = _dec(row.get("quantity"))
        amount = _money(_packaging_amount(doc, row))
        total_acc += _packaging_amount(doc, row)
        base = {"organization": doc.get("organization"), "line_no": no, "item": row.item, "item_variant": None,
            "batch": None}
        result[PACKAGING_REGISTER].append({"organization": doc.get("organization"), "line_no": no,
            "direction": PACKAGING_DIRECTION, "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"), "item": row.item, "quantity": float(quantity), "amount": amount,
            "movement": "receipt"})
        result[m.STOCK].append({**base, "warehouse": doc.get("warehouse"), "customer_order": None,
            "qty": float(quantity), "amount": amount, "direction": "receipt"})
        if order_warehouse:
            result[m.TO_RECEIVE].append({**base, "warehouse": doc.get("warehouse"), "basis_document_type": m.DOCTYPE,
                "basis_document": doc.name, "qty": float(quantity), "direction": "receipt"})
        else:
            result[m.IN_WAREHOUSES].append({**base, "warehouse": doc.get("warehouse"), "bin": row.get("bin") or None,
                "qty": float(quantity), "direction": "receipt"})
    if doc.get("contract") and total_acc > 0:
        contract = frappe.db.get_value("Counterparty Contract", doc.contract,
            ["settlement_currency", "settlement_mode"], as_dict=True)
        cur_total = _dec(doc.get("packaging_amount")) or sum((_dec(r.get("amount")) for _, r in rows), Decimal(0))
        if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
            from beeone_app.sales.doctype.customer_order import pricing as sales_pricing

            rate, multiplicity = sales_pricing._currency_rate(contract.settlement_currency, doc.get("posting_date"))
            cur_total = total_acc / (_dec(rate) / (_dec(multiplicity) or Decimal(1)))
        by_documents = bool(contract) and contract.settlement_mode == m.BY_DOCUMENTS
        key = (m.DOCTYPE, doc.name, doc.get("supplier_order") or None) if by_documents else (None, None, None)
        result[m.SETTLEMENTS].append(m._settlement_row(doc, key, "receipt", "debt", cur_total, total_acc))
    return result


def ensure_packaging_registers():
    """Declare «Зворотна тара» among the registers of the document (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", PACKAGING_REGISTER):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Purchase Receipt")
    if PACKAGING_REGISTER in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Purchase Receipt", current + [PACKAGING_REGISTER])


class PurchaseReceipt(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.check_required_columns(self)

    def validate(self):
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.run_save_checks(self)
        pricing.renumber(self, TABLES)
        for table in TABLES:
            for row in self.get(table) or []:
                pricing.sync_row(self, row)
        # docs: document_amount = Σ total, vat_amount = Σ vat_amount of «Запаси», «Витрати» and «Майно»; the server recounts
        pricing.recalc_totals(self, TABLES)

    def before_submit(self):
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_references as references
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_movements import ensure_movement_registers

        checks.run_post_checks(self)
        ensure_movement_registers()
        ensure_packaging_registers()
        references.create_references(self)

    def before_update_after_submit(self):
        # editing a posted document in place (П17): the movements are rewritten by the platform
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_references as references

        checks.check_period(self)
        checks.run_post_checks(self)
        references.create_references(self)

    def before_cancel(self):
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.check_period(self)

    def make_movements(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_movements import make_movements

        result = make_movements(self)
        # T-2779: the payment schedule of the receipt in «Payment Calendar»
        from beeone_app.settlements import payment_schedule

        result["Payment Calendar"] = payment_schedule.calendar_movements(self)
        # ZAK-042: the table «Тара» adds rows to its own register and to the stock and settlement registers
        packaging = packaging_movements(self)
        for register, rows in packaging.items():
            if rows:
                result[register] = list(result.get(register) or []) + rows
        if packaging.get("Stock"):
            # УП-ПН-3 (T-2842): the deposit of the packaging in the management ledger
            from beeone_app.finance.management_postings import packaging_entries

            result["Management Entry"] = list(result.get("Management Entry") or []) + packaging_entries(
                self, packaging["Stock"], supplier=True
            )
        return result

    def check_balances(self):
        """A posted receipt cannot be unposted or lowered when its stock is already used; the registers of the stock are
        checked by the platform controls."""
        from beeone_app.inventory import balances
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_checks import check_not_used

        movements = self._collect_movements()
        prior = self.get_doc_before_save()
        first_posting = self.docstatus == 1 and prior is not None and prior.docstatus == 0
        # a repost is controlled by its new movements (check_stock below), not as an unposting
        if not first_posting and not self.flags.get("reposting"):
            check_not_used(movements)
        balances.check_stock(self, movements)
        balances.check_bin_stock(self, movements)
        balances.check_to_receive(self, movements)
        balances.check_serials(self, movements)
