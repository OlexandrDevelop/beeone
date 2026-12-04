"""661 signed balances and turnovers. Contract: docs/зарплата/звіт-розрахунки-з-персоналом.md."""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import add_months, cint, get_first_day, get_last_day, getdate

from beeone_app.payroll.report.personnel_reports import (
    column,
    document_columns,
    parameters,
)

MEASURES = ('opening', 'accrued', 'withheld', 'paid', 'other_debit', 'closing')


def movements(filters):
    # Unpivot both sides: 661 -> 661 transfers must retain both employees and turnovers.
    rows = frappe.db.sql('''select posting_date, registrar_type, registrar,
        subconto_cr_1 as employee, amount as credit, 0 as debit
        from `tabLedger Entry` where organization=%(organization)s and account_cr='661'
        and posting_date<=%(date_to)s
        union all
        select posting_date, registrar_type, registrar,
        subconto_dr_1 as employee, 0 as credit, amount as debit
        from `tabLedger Entry` where organization=%(organization)s and account_dr='661'
        and posting_date<=%(date_to)s''', filters, as_dict=True)
    return [r for r in rows if not filters.get('employee') or r.employee == filters.employee]


def amounts(rows, start):
    values = dict.fromkeys(MEASURES, Decimal(0))
    for row in rows:
        credit, debit = Decimal(str(row.credit or 0)), Decimal(str(row.debit or 0))
        values['closing'] += credit - debit
        if getdate(row.posting_date) < start:
            values['opening'] += credit - debit
        else:
            values['accrued'] += credit
            key = ('withheld' if row.registrar_type == 'Payroll Accrual' else
                   'paid' if row.registrar_type in ('Cash Payment', 'Bank Payment') else 'other_debit')
            values[key] += debit
    return values


def execute(filters=None):
    filters = parameters(filters)
    columns = [column('employee', 'Employee', 'Link', 'Employee'), column('month', 'Month', 'Date')]
    columns += [column(key, label) for key, label in zip(MEASURES,
        ('Opening Balance', 'Accrued', 'Withheld', 'Paid', 'Other Payroll Debits', 'Closing Balance'))]
    if cint(filters.get('details')):
        columns += document_columns()
    by_employee = defaultdict(list)
    facts = movements(filters)
    for fact in facts:
        by_employee[fact.employee or ''].append(fact)
    result = []
    for employee, employee_rows in sorted(by_employee.items()):
        month = get_first_day(filters.date_from)
        while month <= filters.date_to:
            start = max(month, filters.date_from)
            end = min(get_last_day(month), filters.date_to)
            chunk = [r for r in employee_rows if getdate(r.posting_date) <= end]
            values = amounts(chunk, start)
            if any(values.values()):
                result.append(dict(employee=employee, month=month, **values))
            if cint(filters.get('details')):
                documents = defaultdict(list)
                for row in chunk:
                    if getdate(row.posting_date) >= start:
                        documents[(row.registrar_type, row.registrar)].append(row)
                for (doctype, name), rows in sorted(documents.items()):
                    detail = amounts(rows, start)
                    detail['opening'] = detail['closing'] = None
                    result.append(dict(employee=employee, month=month, registrar_type=doctype,
                        registrar=name, indent=1, **detail))
            month = add_months(month, 1)
    # One opening/closing for the whole period, never sum monthly balance snapshots.
    result.append(dict(is_total=1, **amounts(facts, filters.date_from)))
    return columns, result
