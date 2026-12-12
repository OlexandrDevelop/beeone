# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Expense Report document, «Авансовий звіт» (GRO-016): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-180…GRO-195.

The advance holder reads only their own reports: `advance_holder` is the employee whose `Employee.user`
is the session user. Frappe has no role inheritance, so the user is restricted only when the advance holder
role is the only role that gives rights on the document.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "АЗ"
HOLDER_ROLE = "Підзвітна особа"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations", "use_multi_currency", "use_item_variants", "use_multiple_uom", "use_contracts")
ADVANCE_REGISTER = "Advance Holder Settlements"
# the registers the document writes (extended by GRO-189…GRO-192)
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
PURCHASES = "Purchases Register"
SUPPLIERS = "Supplier Settlements"
INCOME_EXPENSE = "Income Expense"
CASH_BASIS = "Income Expense Cash Basis"
TAX_BOOK = "Tax Book Entry"
MANAGEMENT = "Management Entry"
MOVEMENT_REGISTERS = [
    ADVANCE_REGISTER, STOCK, IN_WAREHOUSES, PURCHASES, SUPPLIERS, INCOME_EXPENSE, CASH_BASIS, TAX_BOOK, MANAGEMENT
]
# the roles that see the reports of every advance holder
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "System Manager"}


def ensure_movement_registers():
    """GRO-188: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Expense Report")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Expense Report", wanted)


def on_doctype_update():
    ensure_movement_registers()


def _own_only(user) -> bool:
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return HOLDER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_employees(user) -> list[str]:
    return frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_only(user):
        return True
    return bool(doc.get("advance_holder")) and doc.get("advance_holder") in _own_employees(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_only(user):
        return ""
    employees = _own_employees(user)
    if not employees:
        return "1=0"
    return "`tabExpense Report`.`advance_holder` in ({})".format(", ".join(frappe.db.escape(e) for e in employees))


class ExpenseReport(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def check_permission(self, permtype="write", *args, **kwargs):
        """GRO-192: a posted report is not deleted; the platform text is replaced with the BeeOne one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")

    def onload(self):
        """The VAT payer flag of the organization policy on the date of the report: `vat_rate` is mandatory for it."""
        vat_payer = None
        if self.organization:
            vat_payer = frappe.db.get_value(
                "Accounting Policy",
                {"organization": self.organization, "valid_from": ["<=", self.posting_date or frappe.utils.today()]},
                "vat_payer",
                order_by="valid_from desc",
            )
        self.set_onload("vat_payer", bool(vat_payer))
        for option in FUNCTIONAL_OPTIONS:
            self.set_onload(option, bool(frappe.db.get_single_value("BeeOne Settings", option)))

    # ------------------------------------------------------------ GRO-187: checks of the saving and the posting

    def validate(self):
        from beeone_app.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_save(self)

    def before_submit(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        ensure_movement_registers()
        from beeone_app.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_submit(self)

    def before_cancel(self):
        from beeone_app.money.doctype.expense_report import expense_report_form as checks

        checks.check_period_open(self)
        self.warn_return_receipt()

    def before_update_after_submit(self):
        """GRO-191, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced); here the period of the old and the new date and the checks of the posting are made again.
        The own movements of the report are left out of the advance balances, so an unchanged cover passes."""
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        ensure_movement_registers()
        from beeone_app.money.doctype.expense_report import expense_report_form as checks

        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            checks.check_period_open(old)
        checks.check_on_submit(self)

    def return_receipts(self) -> list[str]:
        """The later receipts «Від підзвітної особи» of the same holder and organization."""
        if not (self.get("name") and self.get("advance_holder") and frappe.db.exists("DocType", "Cash Receipt")):
            return []
        return frappe.get_all(
            "Cash Receipt",
            filters={
                "docstatus": 1,
                "operation_kind": "advance_holder_return",
                "advance_holder": self.advance_holder,
                "organization": self.organization,
                "posting_date": [">", self.posting_date],
            },
            pluck="name",
            order_by="posting_date, name",
            ignore_permissions=True,
        )

    def warn_return_receipt(self):
        """GRO-191: a warning, not a block: the cancel runs only after the user confirms it."""
        receipts = self.return_receipts()
        if receipts:
            from beeone_app.core import forms

            forms.confirm(f"Після звіту оформлено повернення залишку (ПКО {receipts[0]})", key="return_receipt")

    # ------------------------------------------------------------ GRO-188: movements of the advance holder settlements

    def _base_amount(self, amount) -> float:
        from beeone_app.money.amounts import base_amount

        return base_amount(amount, self.get("exchange_rate"), self.get("exchange_multiplicity"))

    def advance_holder_movements(self) -> list[dict]:
        """An expense (negative) per row of the advance payments by its issue document; an overspend is one more
        expense against this report, so its balance becomes negative. Zero rows are dropped by the platform."""
        base = {"organization": self.organization, "employee": self.get("advance_holder"), "currency": self.currency, "direction": "expense"}
        rows = []
        for row in self.get("advance_payments") or []:
            covered = round(float(row.get("covered_amount") or 0), 2)
            rows.append(
                {
                    **base,
                    "settlement_document_type": row.get("issue_document_type"),
                    "settlement_document": row.get("issue_document"),
                    "amount_currency": -covered,
                    "amount": -self._base_amount(covered),
                }
            )
        overspend = round(float(self.get("spent_total") or 0) - float(self.get("advance_total") or 0), 2)
        if overspend > 0:
            rows.append(
                {
                    **base,
                    "settlement_document_type": "Expense Report",
                    "settlement_document": self.name,
                    "amount_currency": -overspend,
                    "amount": -self._base_amount(overspend),
                }
            )
        return rows

    # ------------------------------------------------------------ GRO-189: stock and purchases

    def _inventory_rows(self):
        """[(row number, row, quantity in the base unit)] of the inventory rows."""
        from beeone_app.money.doctype.expense_report.expense_report_form import _factor

        return [
            (no, row, float(row.get("qty") or 0) * _factor(row.get("item"), row.get("uom")))
            for no, row in enumerate(self.get("inventory") or [], start=1)
            if row.get("item")
        ]

    def stock_movements(self, with_amount: bool) -> list[dict]:
        """Receipt grouped by (item, variant): base quantity, and the cost without VAT (`amount`) in the accounting currency."""
        groups: dict = {}
        for no, row, qty in self._inventory_rows():
            key = (row.get("item"), row.get("item_variant") or None)
            group = groups.setdefault(key, {"line_no": no, "qty": 0.0, "amount": 0.0})
            group["qty"] += qty
            group["amount"] += float(row.get("amount") or 0)
        rows = []
        for (item, variant), group in groups.items():
            row = {
                "organization": self.organization,
                "warehouse": self.get("warehouse"),
                "item": item,
                "item_variant": variant,
                "batch": None,
                "line_no": group["line_no"],
                "qty": group["qty"],
                "direction": "receipt",
            }
            if with_amount:
                row.update(customer_order=None, production_order=None, amount=self._base_amount(group["amount"]))
            rows.append(row)
        return rows

    def purchases_movements(self) -> list[dict]:
        """Turnover of the rows with a supplier; the VAT and the amount without VAT are in the accounting currency."""
        rows = []
        for no, row, qty in self._inventory_rows():
            if not row.get("supplier"):
                continue
            rows.append(
                {
                    "organization": self.organization,
                    "line_no": no,
                    "purchase_document_type": "Expense Report",
                    "purchase_document": self.name,
                    "counterparty": row.get("supplier"),
                    "item": row.get("item"),
                    "item_variant": row.get("item_variant") or None,
                    "warehouse": self.get("warehouse"),
                    "currency": self.currency,
                    "qty": qty,
                    "amount": self._base_amount(row.get("amount")),
                    "vat_amount": self._base_amount(row.get("vat_amount")),
                    "amount_currency": round(float(row.get("amount") or 0), 2),
                    "direction": "receipt",
                }
            )
        return rows

    # ------------------------------------------------------------ GRO-190: suppliers, income and expense, the book

    def _debt_balance(self, row, by_documents) -> float:
        """The supplier debt (in the contract currency) by the contract of the row, or by its settlement document under
        «за документами», without this document: the balance «before the document»."""
        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = 'debt'"]
        values = {"organization": self.organization, "contract": row.get("contract")}
        if by_documents:
            if not row.get("settlement_document"):
                return 0.0
            conditions.append("settlement_document_type = %(kind)s and settlement_document = %(document)s")
            values.update(kind=row.get("settlement_document_type"), document=row.get("settlement_document"))
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Expense Report')")
            values["own"] = self.name
        found = frappe.db.sql(
            f"select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements` where {' and '.join(conditions)}", values
        )
        return float(found[0][0]) if found else 0.0

    def _supplier_row(self, row, direction, settlement_type, share, settlement_amount, by_documents) -> dict:
        """An expense is negative, a receipt positive; `share` is the part of the payment amount."""
        sign = 1 if direction == "receipt" else -1
        document_type = document = None
        if by_documents:
            if settlement_type == "debt":
                document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
            else:
                document_type, document = "Expense Report", self.name
        return {
            "organization": self.organization,
            "counterparty": row.get("counterparty"),
            "contract": row.get("contract"),
            "settlement_document_type": document_type,
            "settlement_document": document,
            "settlement_type": settlement_type,
            "amount_currency": sign * round(settlement_amount, 2),
            "amount": sign * self._base_amount(share),
            "direction": direction,
        }

    def _store_settlement_type(self, row, settlement_type):
        if row.get("settlement_type") == settlement_type:
            return
        row.settlement_type = settlement_type
        if row.get("name") and not row.is_new():
            row.db_set("settlement_type", settlement_type, update_modified=False)

    def supplier_settlement_movements(self) -> list[dict]:
        """А3: by the contract the debt is cleared up to its balance (expense «Борг») and the rest is the receipt «Аванс»;
        by the documents the type is the one of the row."""
        from beeone_app.money.amounts import share

        rows = []
        for row in self.get("supplier_payments") or []:
            payment = round(float(row.get("payment_amount") or 0), 2)
            settlement = round(float(row.get("settlement_amount") or 0), 2)
            if payment <= 0 or settlement <= 0 or not row.get("contract"):
                continue
            by_documents = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            if by_documents:
                kind = row.get("settlement_type") or "debt"
                direction = "expense" if kind == "debt" else "receipt"
                rows.append(self._supplier_row(row, direction, kind, payment, settlement, True))
                continue
            take = round(min(settlement, max(self._debt_balance(row, False), 0)), 2)
            closed = share(payment, take, settlement) if take else 0
            if take > 0:
                rows.append(self._supplier_row(row, "expense", "debt", closed, take, False))
            if round(settlement - take, 2) > 0:
                rows.append(self._supplier_row(row, "receipt", "advance", round(payment - closed, 2), settlement - take, False))
            self._store_settlement_type(row, "debt" if take > 0 else "advance")
        return rows

    def income_expense_movements(self) -> list[dict]:
        """An expense per row by its item and business line and the department of the header; the amount is without VAT."""
        return [
            {
                "organization": self.organization,
                "department": self.get("department"),
                "business_line": row.get("business_line"),
                "income_expense_item": row.get("income_expense_item"),
                "expense": self._base_amount(row.get("amount")),
                "direction": "expense",
            }
            for row in self.get("expenses") or []
        ]

    def cash_basis_movements(self) -> list[dict]:
        from beeone_app.company.settings import is_enabled

        if not is_enabled("use_cash_basis_reporting"):
            return []
        return [
            {
                "organization": self.organization,
                "business_line": row.get("business_line"),
                "income_expense_item": row.get("income_expense_item"),
                "payment_document_type": "Expense Report",
                "payment_document": self.name,
                "expense": self._base_amount(row.get("amount")),
                "direction": "expense",
            }
            for row in self.get("expenses") or []
        ]

    def tax_book_movements(self) -> list[dict]:
        """The expenses of a sole proprietor on the general system: a receipt «Витрата» per row."""
        from beeone_app.retail import tax_adapter

        if not self.get("expenses") or tax_adapter.book_kind(self.organization, self.posting_date) != "fop_general":
            return []
        return [
            {
                "organization": self.organization,
                "entry_kind": "expense",
                "source_document_type": "Expense Report",
                "source_document": self.name,
                "counterparty": row.get("supplier"),
                "item": row.get("income_expense_item"),
                "description": row.get("description"),
                "amount": self._base_amount(row.get("amount")),
                "vat_amount": self._base_amount(row.get("vat_amount")),
                "entry_date": self.posting_date,
                "is_manual": 0,
                "direction": "receipt",
            }
            for row in self.get("expenses") or []
        ]

    def make_movements(self) -> dict:
        result = {
            SUPPLIERS: self.supplier_settlement_movements(),
            INCOME_EXPENSE: self.income_expense_movements(),
            CASH_BASIS: self.cash_basis_movements(),
            TAX_BOOK: self.tax_book_movements(),
            ADVANCE_REGISTER: self.advance_holder_movements(),
            STOCK: self.stock_movements(True),
            IN_WAREHOUSES: self.stock_movements(False),
            PURCHASES: self.purchases_movements(),
        }
        # УП-АЗ-1…3: the amounts are those of the movements above
        from beeone_app.finance.management_postings import expense_report_entries

        result[MANAGEMENT] = expense_report_entries(self, result)
        return result
