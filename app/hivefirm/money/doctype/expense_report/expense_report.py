# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Expense Report document, «Авансовий звіт» (GRO-016): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-180…GRO-195.

The advance holder reads only their own reports: `advance_holder` is the employee whose `Employee.user`
is the session user. Frappe has no role inheritance, so the user is restricted only when the advance holder
role is the only role that gives rights on the document.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "АЗ"
HOLDER_ROLE = "Підзвітна особа"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations", "use_multi_currency", "use_item_variants", "use_multiple_uom", "use_contracts")
ADVANCE_REGISTER = "Advance Holder Settlements"
# the registers the document writes (extended by GRO-189…GRO-192)
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
PURCHASES = "Purchases Register"
MOVEMENT_REGISTERS = [ADVANCE_REGISTER, STOCK, IN_WAREHOUSES, PURCHASES]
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
    from hivefirm.hooks import ensure_document_movements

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


class ExpenseReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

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
            self.set_onload(option, bool(frappe.db.get_single_value("HiveFirm Settings", option)))

    # ------------------------------------------------------------ GRO-187: checks of the saving and the posting

    def validate(self):
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_save(self)

    def before_submit(self):
        ensure_movement_registers()
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_submit(self)

    def before_cancel(self):
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_period_open(self)

    # ------------------------------------------------------------ GRO-188: movements of the advance holder settlements

    def _base_amount(self, amount) -> float:
        rate = float(self.get("exchange_rate") or 1)
        multiplicity = int(self.get("exchange_multiplicity") or 1)
        return round(float(amount or 0) * rate / multiplicity, 2)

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
        from hivefirm.money.doctype.expense_report.expense_report_form import _factor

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

    def make_movements(self) -> dict:
        return {
            ADVANCE_REGISTER: self.advance_holder_movements(),
            STOCK: self.stock_movements(True),
            IN_WAREHOUSES: self.stock_movements(False),
            PURCHASES: self.purchases_movements(),
        }
