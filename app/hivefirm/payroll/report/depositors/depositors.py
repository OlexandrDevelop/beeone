"""662 turnover and balance by employee, including manual accounting entries."""

import frappe
from frappe import _
from frappe.utils import getdate


def data(organization, date_from, date_to):
    if getdate(date_from) > getdate(date_to):
        frappe.throw(_('Дата початку перевищує дату закінчення'))
    # Both sides are unpivoted so a transfer within 662 retains both turnovers.
    return frappe.db.sql('''select employee,
        sum(case when posting_date < %(start)s then credit-debit else 0 end) as opening,
        sum(case when posting_date >= %(start)s then credit else 0 end) as credit,
        sum(case when posting_date >= %(start)s then debit else 0 end) as debit,
        sum(credit-debit) as balance
        from (
            select subconto_cr_1 as employee, posting_date, amount as credit, 0 as debit
            from `tabLedger Entry` where organization=%(org)s and account_cr='662' and posting_date<=%(end)s
            union all
            select subconto_dr_1 as employee, posting_date, 0 as credit, amount as debit
            from `tabLedger Entry` where organization=%(org)s and account_dr='662' and posting_date<=%(end)s
        ) e group by employee order by employee''',
        dict(org=organization, start=getdate(date_from), end=getdate(date_to)), as_dict=True)


def execute(filters=None):
    filters = frappe._dict(filters or {})
    frappe.only_for('Бачити зарплату')
    frappe.has_permission('Organization', 'read', filters.organization, throw=True)
    if not filters.organization or not filters.date_from or not filters.date_to:
        frappe.throw(_('Заповніть організацію та період'))
    columns = [dict(fieldname='employee', label=_('Employee'), fieldtype='Link', options='Employee', width=240)]
    columns += [dict(fieldname=f, label=_(label), fieldtype='Currency', width=160)
        for f, label in [('opening', 'Opening Balance'), ('credit', 'Deposited Wages'),
                         ('debit', 'Paid Deposits'), ('balance', 'Closing Balance')]]
    return columns, data(filters.organization, filters.date_from, filters.date_to)
