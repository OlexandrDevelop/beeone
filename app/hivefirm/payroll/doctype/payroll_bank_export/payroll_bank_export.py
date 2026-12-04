import frappe
from frappe import _
from frappe.model.document import Document


class PayrollBankExport(Document):
    def validate(self):
        if not self.flags.bank_exchange_command:
            frappe.throw(_('Банківський експорт змінюється лише командами обміну'))

    def on_trash(self):
        frappe.throw(_('Банківський експорт є незмінним журналом обміну'))


def has_permission(doc, ptype=None, user=None):
    user = user or frappe.session.user
    if user != 'Administrator' and 'Бачити зарплату' not in frappe.get_roles(user):
        return False
    if doc.payroll_statement and not frappe.has_permission(
            'Payroll Statement', 'read', doc=doc.payroll_statement, user=user):
        return False
    return True
