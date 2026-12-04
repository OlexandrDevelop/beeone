import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.payroll import deposits


def ensure_movement_registers():
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements('Payroll Deposit', ['Payroll Settlements', 'Ledger Entry'])


class PayrollDeposit(HiveFirmDocument):
    def validate(self):
        statement = frappe.get_doc('Payroll Statement', self.payroll_statement)
        statement.check_permission('read')
        if (statement.organization != self.organization or getdate(statement.pay_period) != getdate(self.pay_period)
                or statement.payout_method != 'cash' or statement.get('statement_kind') != 'wages'
                or statement.state not in ('approved', 'partially_paid')
                or getdate(self.posting_date) < getdate(statement.posting_date)):
            frappe.throw(_('Депонувати можна лише невиплачену касову відомість'))
        deposits.deadline(statement.funding_source, statement.cash_received_date, statement.cash_work_schedule)
        if getdate(self.posting_date) < getdate(statement.cash_received_date):
            frappe.throw(_('Депонування не може передувати отриманню готівки'))
        seen = set()
        if not self.employees:
            frappe.throw(_('Виберіть невиплачених працівників для депонування'))
        for row in self.employees:
            if row.employee in seen or deposits.money(row.amount) <= 0:
                frappe.throw(_('Невірні рядки депонування зарплати'))
            seen.add(row.employee)
        self.total_amount = sum((deposits.money(r.amount) for r in self.employees), deposits.money(0))

    def before_submit(self):
        from beeone_app.ledger.policy import ledger_enabled_on
        from beeone_app.payroll.statement_payments import paid_by_employee
        from beeone_app.payroll.settlements import debt_for

        deposits.lock('Payroll Statement', self.payroll_statement)
        statement = frappe.get_doc('Payroll Statement', self.payroll_statement)
        statement.check_permission('write')
        self.validate()
        # the deposit is the entry Дт 661 Кт 662 (ДЕП-1): it is not posted without the ledger or with «Відображати в бухобліку» off
        if not ledger_enabled_on(self.organization, self.posting_date) or not self.get('reflect_in_ledger'):
            frappe.throw(_('Для депонованої зарплати потрібен бухгалтерський облік у гривні'))
        if frappe.db.get_value('Cash Box', statement.cash_account, 'currency') != 'UAH':
            frappe.throw(_('Для депонованої зарплати потрібен бухгалтерський облік у гривні'))
        paid = paid_by_employee(statement.name)
        deposited = deposits.deposited_by_employee(statement.name, self.name)
        amounts = {r.employee: deposits.money(r.amount) for r in statement.employees}
        for row in self.employees:
            remaining = amounts.get(row.employee, deposits.money(0)) - deposits.money(paid.get(row.employee)) - deposited.get(row.employee, deposits.money(0))
            debt = debt_for(row.employee, self.pay_period, self.posting_date, self.organization)
            if deposits.money(row.amount) > min(remaining, debt):
                frappe.throw(_('Сума перевищує невиплачений залишок відомості'))
        ensure_movement_registers()

    def before_cancel(self):
        deposits.lock('Payroll Statement', self.payroll_statement)
        deposits.lock('Payroll Deposit', self.name)
        statements = frappe.get_all('Payroll Statement', filters={'payroll_deposit': self.name}, pluck='name')
        if any(deposits.paid_by_employee(name) for name in statements):
            frappe.throw(_('Спочатку скасуйте виплату депонованої зарплати'))

    def make_movements(self):
        return {'Payroll Settlements': [dict(organization=self.organization, employee=r.employee,
            pay_period=self.pay_period, amount=-deposits.money(r.amount), direction='expense') for r in self.employees]}
