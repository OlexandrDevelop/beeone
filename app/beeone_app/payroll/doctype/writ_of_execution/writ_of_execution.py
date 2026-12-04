"""Writ of Execution; see docs/зарплата/виконавчі-документи.md."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from beeone_app.payroll.writs import d, posted_rows


class WritofExecution(Document):
    def validate(self):
        if (
            frappe.db.get_value("Employee", self.employee, "organization")
            != self.organization
        ):
            frappe.throw(_("Працівник належить іншій організації"))
        account = frappe.db.get_value(
            "Bank Account",
            self.payee_bank_account,
            ["owner_type", "owner", "is_closed", "deletion_mark", "currency"],
            as_dict=True,
        )
        if (
            not account
            or account.owner_type != "counterparty"
            or account.owner != self.payee
            or account.is_closed
            or account.deletion_mark
            or account.currency != "UAH"
        ):
            frappe.throw(_("Вкажіть відкритий гривневий рахунок стягувача"))
        if self.writ_kind != "other":
            self.priority = 2
        if not 1 <= int(self.priority or 0) <= 5:
            frappe.throw(_("Черга має бути від 1 до 5"))
        if self.writ_kind == "other" and (d(self.total_debt) <= 0 or self.minor_child):
            frappe.throw(_("Для іншого стягнення вкажіть додатний загальний борг"))
        if d(self.total_debt) < 0:
            frappe.throw(_("Борг не може бути від'ємним"))
        if self.writ_kind == "alimony_percent":
            if not 0 < d(self.rate_percent) <= 100:
                frappe.throw(_("Частка має бути більше 0 і не більше 100"))
        elif d(self.monthly_amount) <= 0:
            frappe.throw(_("Місячна сума має бути додатною"))
        if self.date_to and getdate(self.date_to) < getdate(self.date_from):
            frappe.throw(_("Кінець строку раніше початку"))
        before = self.get_doc_before_save()
        if before and any(
            r.writ_of_execution == self.name
            for r in posted_rows(before.organization, before.employee)
        ):
            fields = (
                "organization",
                "employee",
                "payee",
                "payee_bank_account",
                "writ_kind",
                "minor_child",
                "rate_percent",
                "monthly_amount",
                "total_debt",
                "priority",
                "received_date",
                "date_from",
            )
            if any(str(before.get(f) or "") != str(self.get(f) or "") for f in fields):
                frappe.throw(
                    _("Реквізити використаного виконавчого документа незмінні")
                )
