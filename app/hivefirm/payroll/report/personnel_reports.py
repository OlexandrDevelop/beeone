"""Shared access and columns for the T-2591 payroll reports."""

import frappe
from frappe import _
from frappe.utils import getdate


def parameters(filters):
    filters = frappe._dict(filters or {})
    frappe.only_for('Бачити зарплату')
    if not all(filters.get(key) for key in ('organization', 'date_from', 'date_to')):
        frappe.throw(_('Заповніть організацію та період'))
    frappe.has_permission('Organization', 'read', filters.organization, throw=True)
    filters.date_from, filters.date_to = getdate(filters.date_from), getdate(filters.date_to)
    if filters.date_from > filters.date_to:
        frappe.throw(_('Дата початку перевищує дату закінчення'))
    return filters


def column(name, label, fieldtype='Currency', options=None):
    return {'fieldname': name, 'label': _(label), 'fieldtype': fieldtype, 'options': options, 'width': 170}


def document_columns():
    return [column('registrar_type', 'Registrar Type', 'Link', 'DocType'),
            column('registrar', 'Registrar', 'Dynamic Link', 'registrar_type')]
