"""Signed payroll facts by department and earning/deduction kind (T-2591)."""

import frappe
from frappe.utils import cint

from beeone_app.payroll.report.personnel_reports import (
    column,
    document_columns,
    parameters,
)


def execute(filters=None):
    filters = parameters(filters)
    columns = [column('department', 'Department', 'Link', 'Business Unit'),
        column('earning_kind', 'Accrual Deduction Kind', 'Link', 'Earning Deduction Kind'),
        column('record_kind', 'Record Kind', 'Data')]
    dimensions = ['department', 'earning_kind', 'record_kind']
    if cint(filters.get('details')):
        dimensions += ['registrar_type', 'registrar']
        columns += document_columns()
    columns += [column(key, label) for key, label in
        [('accrued', 'Accrued'), ('withheld', 'Withheld'), ('employer_contribution', 'Employer Contribution')]]
    employee = 'and employee=%(employee)s' if filters.get('employee') else ''
    group = ', '.join(dimensions)
    rows = frappe.db.sql(f'''select {group},
        sum(case when record_kind='accrued' then amount else 0 end) as accrued,
        sum(case when record_kind='withheld' then amount else 0 end) as withheld,
        sum(case when record_kind='employer_contribution' then amount else 0 end) as employer_contribution
        from `tabPayroll Register` where organization=%(organization)s
        and pay_period between %(date_from)s and %(date_to)s {employee}
        group by {group} order by {group}''', filters, as_dict=True)
    return columns, rows
