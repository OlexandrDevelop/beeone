import frappe
from frappe import _
from frappe.model.document import Document


class SalaryProject(Document):
    def validate(self):
        account = frappe.get_doc('Bank Account', self.bank_account)
        account.check_permission('read')
        if (account.owner != self.organization or account.currency != 'UAH'
                or account.is_closed or account.get('deletion_mark')):
            frappe.throw(_('Зарплатний проєкт потребує відкритого гривневого рахунку організації'))
        if self.bank not in ('privat', 'mono') or self.file_format != 'privat_mono_csv':
            frappe.throw(_('Непідтримуваний формат зарплатного проєкту'))
        old = self.get_doc_before_save()
        if old and frappe.db.exists('Payroll Bank Export', {'salary_project': self.name}):
            if any(old.get(f) != self.get(f) for f in (
                    'organization', 'bank', 'bank_account', 'contract_number', 'file_format')):
                frappe.throw(_('Реквізити використаного зарплатного проєкту незмінні'))


def has_permission(doc, ptype=None, user=None):
    if doc.organization and not frappe.has_permission('Organization', 'read', doc=doc.organization, user=user):
        return False
    return True
