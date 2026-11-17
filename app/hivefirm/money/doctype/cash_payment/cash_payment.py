# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Payment document, «Видаток з каси» (GRO-011): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-120…GRO-136.

The cashier works only with the documents of the cash box where they are the cashier: `Cash Box.cashier`
is the employee whose `Employee.user` is the session user. Frappe has no role inheritance, so the user is
restricted only when the cashier role is the only role that gives rights on the document.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВКО"
CASHIER_ROLE = "Касир"
# the roles that see the documents of every cash box
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "System Manager"}


def _own_box_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_boxes(user) -> list[str]:
    return frappe.get_all(
        "Cash Box",
        filters={"cashier": ["in", frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True) or [""]]},
        pluck="name",
        ignore_permissions=True,
    )


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return True
    return bool(doc.get("cash_box")) and doc.get("cash_box") in _own_boxes(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return ""
    boxes = _own_boxes(user)
    if not boxes:
        return "1=0"
    return "`tabCash Payment`.`cash_box` in ({})".format(", ".join(frappe.db.escape(box) for box in boxes))


class CashPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_rate()
        self.check_rows()
        self.check_amounts()

    def check_rows(self):
        """GRO-123: the contract of every row belongs to the counterparty, the organization and the kind; the linked
        order, settlement document and invoice belong to the contract / counterparty."""
        from hivefirm.money.doctype.cash_payment.cash_payment_form import (
            CONTRACT_KINDS,
            TABLE_KINDS,
            _link_contract,
            settlement_document_debt,
        )

        from hivefirm.company.settings import get_setting

        if self.get("operation_kind") not in TABLE_KINDS or not get_setting("use_contracts"):
            return
        for row in self.get("payment_details") or []:
            if not row.get("contract"):
                frappe.throw(f"У рядку {row.idx} не вибрано договір")
            values = frappe.db.get_value(
                "Counterparty Contract",
                row.contract,
                ["counterparty", "organization", "contract_kind", "deletion_mark"],
                as_dict=True,
            )
            if (
                not values
                or values.deletion_mark
                or values.counterparty != self.get("counterparty")
                or values.organization != self.get("organization")
                or values.contract_kind != CONTRACT_KINDS[self.operation_kind]
            ):
                frappe.throw(f"Договір „{row.contract}“ не належить контрагенту / організації / виду операції")
            if row.get("order") and _link_contract(row.order_type, row.order) not in (None, row.contract):
                frappe.throw(f"Замовлення „{row.order}“ не належить договору")
            if row.get("invoice"):
                invoice_counterparty = frappe.db.get_value(row.invoice_type, row.invoice, "counterparty")
                if invoice_counterparty and invoice_counterparty != self.get("counterparty"):
                    frappe.throw("Рахунок не належить контрагенту")
            if (
                row.get("settlement_document")
                and row.get("settlement_type") == "debt"
                and settlement_document_debt(self, row.settlement_document) <= 0
            ):
                frappe.throw("Документ розрахунків не має боргу")

    def check_amounts(self):
        """GRO-124: the amounts of the rows are positive, the VAT rate is active and filled for a VAT payer, the VAT is
        inside the payment amount."""
        from hivefirm.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS, is_vat_payer

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        payer = is_vat_payer(self.get("organization"), self.posting_date or frappe.utils.today())
        for row in self.get("payment_details") or []:
            if float(row.get("payment_amount") or 0) <= 0:
                frappe.throw(f"Сума платежу в рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_amount") or 0) <= 0:
                frappe.throw(f"Сума розрахунків у рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_rate") or 0) <= 0:
                frappe.throw(f"Курс розрахунків у рядку {row.idx} має бути більшим за нуль")
            if int(row.get("settlement_multiplicity") or 0) < 1:
                frappe.throw(f"Кратність у рядку {row.idx} має бути не меншою за 1")
            if payer and not row.get("vat_rate"):
                frappe.throw(f"Не вибрано ставку ПДВ у рядку {row.idx}")
            if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "disabled"):
                frappe.throw("Ставку ПДВ вимкнено")
            if not 0 <= float(row.get("vat_amount") or 0) <= float(row.get("payment_amount") or 0):
                frappe.throw(f"ПДВ у рядку {row.idx} має бути від нуля до суми платежу")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.company.settings import get_setting
        from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency"):
            return
        if self.currency and not get_rate(self.currency, self.posting_date or frappe.utils.today()):
            date = str(self.posting_date or frappe.utils.today())[:10]
            frappe.throw(f"Не задано курс валюти {self.currency} на {date}")

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
