# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payroll Statement document (ZAR-077): structure and numbering only.

The document is not submittable and writes no registers. Header checks on save are ZAR-078 (docs/зарплата/платіжна-відомість.md,
«Поведінка полів › Шапка»); the rows, the state machine and the totals are added by ZAR-079…ZAR-086.
"""

import re

import frappe
from frappe import _
from frappe.utils import formatdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.payroll import statement_payments
from beeone_app.payroll.doctype.payroll_statement.payroll_statement_form import (
    ACCOUNT_TYPE,
    CARD,
    CASH,
    _balance,
    _organization_accounts,
    _organization_boxes,
    month_start,
    on_create_payroll_statement,
    recalculate_state,
)

DEFAULT_PREFIX = "ПВ"
REQUIRED = (
    ("organization", "Організація"),
    ("pay_period", "Місяць нарахування"),
    ("payout_method", "Спосіб виплати"),
    ("cash_account", "Каса / рахунок"),
)
# Selects that the user must choose consciously: Frappe would otherwise fill the first option
IBAN_FORMAT = re.compile(r"^UA\d{27}$")
CHOSEN_SELECTS = ("payout_method", "cash_account_type")


def _format_amount(value):
    """`# ###,##`: space-grouped thousands, comma as the decimal separator."""
    return f"{frappe.utils.flt(value, 2):,.2f}".replace(",", " ").replace(".", ",")


class PayrollStatement(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        chosen = {fieldname: self.get(fieldname) for fieldname in CHOSEN_SELECTS}
        super()._set_defaults()
        for fieldname, value in chosen.items():
            if not value:
                self.set(fieldname, None)

    def validate(self):
        from beeone_app.payroll.deposits import validate_statement

        validate_statement(self)
        self.check_state()
        self.check_header()

    def check_state(self):
        """`state` is changed only by the commands «Затвердити» / «Повернути в чернетку»; a manual value is ignored.

        An approved statement follows `paid_amount` (ZAR-081); a draft stays a draft.
        """
        if self.flags.get("state_command"):
            return
        before = self.get_doc_before_save()
        self.state = before.state if before else "draft"
        recalculate_state(self)

    def has_payouts(self):
        """Posted payouts exist: the payouts of the statement in «Розрахунки з персоналом» (ZAR-082)."""
        if self.is_new():
            return False
        from beeone_app.payroll.deposits import deposited_by_employee

        return bool(deposited_by_employee(self.name)) or any(v > 0 for v in statement_payments.paid_by_employee(self.name).values())

    def on_trash(self):
        if self.has_payouts():
            frappe.throw(_("За відомістю проведено виплати"), frappe.ValidationError)

    def _change_state(self, target):
        self.flags.state_command = True
        self.state = target
        self.save(ignore_permissions=True)
        return self.state

    @frappe.whitelist()
    def approve(self):
        """«Затвердити»: draft → approved; the right «Затвердження відомостей»; the checks of ZAR-083 are added here."""
        frappe.only_for("Затвердження відомостей")
        if self.state != "draft":
            frappe.throw(_("Відомість затверджена; поверніть її в чернетку"), frappe.ValidationError)
        self.check_approvable()
        return self._change_state("approved")

    def check_approvable(self):
        """Checks on approval: rows, amounts against the debt, IBAN for cards, the period of the date is open."""
        from frappe.beeone.registers import posting

        rows = self.get("employees") or []
        if self.get("statement_kind") == "contributions":
            if float(self.get("contributions_amount") or 0) <= 0:
                frappe.throw(_("Не заповнено суму внесків"), frappe.ValidationError)
            if posting.period_locked(self):
                frappe.throw(_("Дата документа в закритому періоді"), frappe.ValidationError)
            return
        if not rows:
            frappe.throw(_("Не заповнено список „Працівники“"), frappe.ValidationError)
        for row in rows:
            if float(row.get("amount") or 0) <= 0:
                frappe.throw(_("Нульова сума в рядку {0}").format(row.idx), frappe.ValidationError)
        advance = self._advance_net() if self.get("payroll_advance") else None
        for row in rows:
            title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
            # an advance is paid before the month is accrued: the limit is the advance of the employee, not the debt
            if self.get('statement_kind') == 'deposited':
                from beeone_app.payroll.deposits import available

                balance = available(frappe.get_doc('Payroll Deposit', self.payroll_deposit)).get(row.employee, 0)
            else:
                balance = advance.get(row.employee, 0) if advance is not None else _balance(self, row.employee)
            if float(row.amount) > float(balance or 0):
                frappe.throw(
                    _("Сума до виплати „{0}“ перевищує борг ({1})").format(title, _format_amount(balance)),
                    frappe.ValidationError,
                )
            if self.payout_method == CARD:
                if not row.get("iban"):
                    frappe.throw(_("Не заповнено IBAN співробітника „{0}“").format(title), frappe.ValidationError)
                if not IBAN_FORMAT.match(row.iban):
                    frappe.throw(_("Невірний формат IBAN (рядок {0})").format(row.idx), frappe.ValidationError)
        if posting.period_locked(self):
            frappe.throw(_("Дата документа в закритому періоді"), frappe.ValidationError)

    def _advance_net(self):
        """{employee: net pay of the advance not yet in other statements of the advance}."""
        if frappe.db.get_value("Payroll Advance", self.payroll_advance, "docstatus") != 1:
            frappe.throw(_("Розрахунок авансу „{0}“ не проведено").format(self.payroll_advance), frappe.ValidationError)
        net = {}
        for row in frappe.get_all("Payroll Advance Employee", filters={"parent": self.payroll_advance, "parenttype": "Payroll Advance"},
                                  fields=["employee", "net_pay"]):
            net[row.employee] = net.get(row.employee, 0) + float(row.net_pay or 0)
        others = frappe.get_all("Payroll Statement", filters={"payroll_advance": self.payroll_advance, "name": ["!=", self.name],
                                                              "state": ["!=", "draft"]}, pluck="name")
        if others:
            for row in frappe.get_all("Payroll Statement Employee", filters={"parent": ["in", others]}, fields=["employee", "amount"]):
                net[row.employee] = net.get(row.employee, 0) - float(row.amount or 0)
        return net

    @frappe.whitelist()
    def back_to_draft(self):
        """«Повернути в чернетку»: approved → draft while there are no payouts."""
        frappe.only_for("Затвердження відомостей")
        if self.state != "approved" or self.has_payouts():
            frappe.throw(_("За відомістю проведено виплати"), frappe.ValidationError)
        return self._change_state("draft")

    def check_header(self):
        """Header checks: required fields, month, cash box / account, department, basis, payout method of the rows."""
        for fieldname, label in REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.ValidationError)
        from beeone_app.company.settings import is_enabled

        if not is_enabled("use_payroll"):
            frappe.throw(_("Зарплату вимкнено в налаштуваннях обліку"), frappe.ValidationError)
        self.pay_period = month_start(self.pay_period)
        if self.pay_period > month_start(frappe.utils.today()):
            frappe.throw(_("Місяць нарахування не може бути пізніше за поточний"), frappe.ValidationError)
        self.check_locked_fields()
        self.check_cash_account()
        self.check_department()
        self.check_basis()
        self.check_row_methods()
        self.check_rows()

    def check_locked_fields(self):
        before = self.get_doc_before_save()
        if not before:
            return
        locked = []
        if before.state != "draft":
            locked.append("pay_period")
        if before.state == "paid":
            locked += ["posting_date", "posting_time"]
        for fieldname in locked:
            if str(self.get(fieldname)) != str(before.get(fieldname)):
                frappe.throw(_("Відомість затверджена; поверніть її в чернетку"), frappe.ValidationError)

    def check_cash_account(self):
        expected = ACCOUNT_TYPE.get(self.payout_method)
        allowed = []
        if self.cash_account_type == expected:
            allowed = _organization_boxes(self.organization) if self.payout_method == CASH else _organization_accounts(self.organization)
        if self.cash_account not in allowed:
            frappe.throw(_("Каса / рахунок „{0}“ не підходить способу виплати").format(self._title("cash_account")), frappe.ValidationError)

    def check_department(self):
        if self.department and frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
            frappe.throw(_("Структурна одиниця „{0}“ не є підрозділом").format(self._title("department")), frappe.ValidationError)

    def check_basis(self):
        if not self.payroll_accrual:
            return
        values = frappe.db.get_value("Payroll Accrual", self.payroll_accrual, ["docstatus", "organization", "pay_period"], as_dict=True)
        if not values or values.docstatus != 1:
            frappe.throw(_("Нарахування „{0}“ не проведено").format(self.payroll_accrual), frappe.ValidationError)
        if values.organization != self.organization or month_start(values.pay_period) != self.pay_period:
            frappe.throw(_("Організація й місяць відомості мають збігатися з нарахуванням"), frappe.ValidationError)

    def check_row_methods(self):
        if self.get('statement_kind') == 'deposited':
            return  # a depositor may request a different way of receiving the old debt
        if frappe.flags.get("in_migration_utp"):
            return  # the 1С history: the way of payment of the employee could change after the statement
        for row in self.get("employees") or []:
            employee = frappe.db.get_value("Employee", row.employee, ["payout_method", "title"], as_dict=True)
            if employee and employee.payout_method != self.payout_method:
                frappe.throw(
                    _("Співробітник „{0}“ отримує зарплату іншим способом (рядок {1})").format(employee.title or row.employee, row.idx),
                    frappe.ValidationError,
                )

    def check_rows(self):
        """Rows: no repeats, IBAN format; `balance` is read again and `paid` is not taken from the form (ZAR-079)."""
        before = self.get_doc_before_save()
        old = {r.name: r for r in (before.get("employees") or [])} if before else {}
        seen = set()
        # `paid` is the sum of the posted payouts, never the value of the form (ZAR-082)
        paid = statement_payments.paid_by_employee(self.name) if before else {}
        if before and before.state != "draft" and len(self.get("employees") or []) != len(old):
            frappe.throw(_("Відомість затверджена; поверніть її в чернетку"), frappe.ValidationError)
        for row in self.get("employees") or []:
            if row.employee in seen:
                title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
                frappe.throw(_("Співробітник „{0}“ повторюється (рядок {1})").format(title, row.idx), frappe.ValidationError)
            seen.add(row.employee)
            if row.iban and (self.payout_method == CARD) and not IBAN_FORMAT.match(row.iban):
                frappe.throw(_("Невірний формат IBAN (рядок {0})").format(row.idx), frappe.ValidationError)
            if before and before.state != "draft":
                previous = old.get(row.name)
                if not previous or float(previous.amount or 0) != float(row.amount or 0) or previous.employee != row.employee:
                    frappe.throw(_("Відомість затверджена; поверніть її в чернетку"), frappe.ValidationError)
            row.balance = _balance(self, row.employee)
            row.paid = paid.get(row.employee, 0)
            previous = old.get(row.name)
            row.bank_credit_status = previous.get('bank_credit_status') if previous else None
            row.bank_rejection_reason = previous.get('bank_rejection_reason') if previous else None

    def _title(self, fieldname):
        """The readable name of the linked value: the title when the target has one."""
        value = self.get(fieldname)
        doctype = self.get("cash_account_type") if fieldname == "cash_account" else "Business Unit"
        if value and doctype and frappe.get_meta(doctype).has_field("title"):
            return frappe.db.get_value(doctype, value, "title") or value
        return value

    def fill_by_debt(self):
        """А1 «Заповнити за боргом» (ZAR-080)."""
        from beeone_app.payroll import statement_fill

        return statement_fill.fill_by_debt(self)

    def fill_by_accrual(self):
        """А2 «Заповнити за нарахуванням» (ZAR-080); returns the warnings."""
        from beeone_app.payroll import statement_fill

        return statement_fill.fill_by_accrual(self)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def get_title(self):
        return f"Платіжна відомість № {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def refresh_statement(self):
        """Recalculates `paid`, `paid_amount` and `state` after a payout is posted or cancelled (ZAR-082)."""
        statement_payments.refresh_statement(self.name)
        self.reload()

    def make_movements(self):
        return {}


MODULE = "beeone_app.payroll.doctype.payroll_statement.payroll_statement"
PAYOUT_BY_METHOD = {CASH: "Cash Payment", CARD: "Bank Payment"}
# the money documents are filled by their own tasks; the statement gives the kind, the sheet, the box / account and the amount


def basis_entries():
    """Rows of the platform `BASIS`: Payroll Accrual → Payroll Statement (ZAR-084); the payouts are made by `make_payout`."""
    return [
        {
            "source": "Payroll Accrual",
            "target": "Payroll Statement",
            "label": "Платіжна відомість",
            "method": f"{MODULE}.make_statement_from_accrual",
            "args": {"name": "{name}"},
            "submitted": True,
        },
        {
            "source": "Payroll Statement",
            "target": "Cash Payment",
            "label": "Видаток з каси",
            "method": f"{MODULE}.make_payout",
            "args": {"name": "{name}"},
            "when": {"payout_method": [CASH], "state": ["approved", "partially_paid"]},
        },
        {
            "source": "Payroll Statement",
            "target": "Bank Payment",
            "label": "Списання з рахунку",
            "method": f"{MODULE}.make_payout",
            "args": {"name": "{name}"},
            "when": {"payout_method": [CARD], "state": ["approved", "partially_paid"]},
        },
    ]


@frappe.whitelist()
def make_statement_from_accrual(name):
    """A draft statement on the basis of a posted accrual: the header, the payout method of the majority, rows by А2."""
    values = frappe.db.get_value("Payroll Accrual", name, "docstatus")
    if values != 1:
        frappe.throw(_("Нарахування „{0}“ не проведено").format(name), frappe.ValidationError)
    doc = frappe.new_doc("Payroll Statement")
    doc.payroll_accrual = name
    on_create_payroll_statement(doc)
    doc.owner = frappe.session.user
    doc.fill_by_accrual()
    return doc


@frappe.whitelist()
def make_payout(name):
    """A draft Cash Payment (cash) / Bank Payment (card) of kind «Виплата зарплати» for the remainder of an approved statement."""
    from beeone_app.payroll.statement_payments import payout_rows

    statement = frappe.get_doc("Payroll Statement", name)
    statement.check_permission("read")
    if statement.state == "draft":
        frappe.throw(_("Відомість не затверджена"), frappe.ValidationError)
    if statement.state == "paid":
        frappe.throw(_("Відомість виплачена повністю"), frappe.ValidationError)
    rows = payout_rows(name)
    doctype = PAYOUT_BY_METHOD[statement.payout_method]
    doc = frappe.new_doc(doctype)
    doc.operation_kind = "payroll"
    doc.payroll_sheet = name
    doc.organization = statement.organization
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    if doctype == "Cash Payment":
        doc.cash_box = statement.cash_account
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_cash_flow_item
    else:
        doc.bank_account = statement.cash_account
        from beeone_app.money.doctype.bank_payment.bank_payment_form import default_cash_flow_item
    doc.cash_flow_item = default_cash_flow_item("payroll")
    doc.document_amount = round(sum(r["amount"] for r in rows), 2)
    return doc
