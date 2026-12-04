"""Salary deposits: audited reclassification of unpaid cash wages (T-2588)."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

import frappe
from frappe import _
from frappe.utils import getdate, nowdate, nowtime


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal('.01'), ROUND_HALF_UP)


def lock(doctype, name):
    # All commands paying or reclassifying the same liability serialize here.
    if doctype not in ('Payroll Statement', 'Payroll Deposit'):
        raise ValueError(doctype)
    frappe.db.sql(f'select name from "tab{doctype}" where name=%s for update', (name,))


def deadline(source, received, schedule):
    from beeone_app.payroll.work_norm import day_hours

    if source not in ('bank', 'receipts') or not received or not schedule:
        frappe.throw(_('Заповніть джерело, дату отримання готівки та графік каси'))
    kind = frappe.db.get_value('Work Schedule', schedule, 'schedule_type')
    if kind not in ('five_day', 'six_day'):
        frappe.throw(_('Для каси потрібен тижневий графік роботи'))
    day, remaining = getdate(received), 5 if source == 'bank' else 3
    for _index in range(366):
        if day_hours(schedule, day) > 0:
            remaining -= 1
        if remaining == 0:
            return day
        day += timedelta(days=1)
    frappe.throw(_('У графіку каси немає робочих днів'))


def deposited_by_employee(statement, exclude=None):
    rows = frappe.db.sql('''select r.employee, sum(r.amount) as amount
        from `tabPayroll Deposit Employee` r join `tabPayroll Deposit` d on d.name=r.parent
        where d.docstatus=1 and d.payroll_statement=%s and d.name!=%s
        group by r.employee''', (statement, exclude or ''), as_dict=True)
    return {r.employee: money(r.amount) for r in rows}


def is_deposit_payment(doc):
    return bool(doc.get('operation_kind') == 'payroll' and doc.get('payroll_sheet')
                and frappe.db.get_value('Payroll Statement', doc.payroll_sheet, 'statement_kind') == 'deposited')


def paid_by_employee(statement, exclude=None):
    """662 debits of the statement's posted payouts, also valid during cancellation."""
    result = {}
    for doctype in ('Cash Payment', 'Bank Payment'):
        names = frappe.get_all(doctype, filters={'payroll_sheet': statement, 'docstatus': 1}, pluck='name')
        if exclude and doctype == exclude[0]:
            names = [name for name in names if name != exclude[1]]
        if not names:
            continue
        for row in frappe.get_all('Ledger Entry', filters={'registrar_type': doctype,
                'registrar': ['in', names], 'account_dr': '662'}, fields=['subconto_dr_1', 'amount'], limit_page_length=0):
            result[row.subconto_dr_1] = money(result.get(row.subconto_dr_1, 0)) + money(row.amount)
    return result


def available(deposit, exclude=None):
    result = {r.employee: money(r.amount) for r in deposit.employees}
    for name in frappe.get_all('Payroll Statement', filters={'payroll_deposit': deposit.name,
            'statement_kind': 'deposited'}, pluck='name', limit_page_length=0):
        for employee, amount in paid_by_employee(name, exclude=exclude).items():
            result[employee] = money(result.get(employee, 0)) - amount
    return result


def validate_statement(doc):
    before = doc.get_doc_before_save()
    if before and (deposited_by_employee(doc.name) or (before.get('statement_kind') == 'deposited' and before.state != 'draft')):
        for field in ('organization', 'statement_kind', 'payroll_deposit', 'payout_method',
                      'cash_account', 'cash_account_type', 'funding_source', 'cash_received_date', 'cash_work_schedule'):
            if str(before.get(field) or '') != str(doc.get(field) or ''):
                frappe.throw(_('Реквізити затвердженої або депонованої відомості незмінні'))
    if doc.get('funding_source') or doc.get('cash_received_date') or doc.get('cash_work_schedule'):
        doc.payout_deadline = deadline(doc.funding_source, doc.cash_received_date, doc.cash_work_schedule)
    else:
        doc.payout_deadline = None
    if doc.get('statement_kind') != 'deposited':
        if doc.get('payroll_deposit'):
            frappe.throw(_('Підстава депонування дозволена лише для депонованої зарплати'))
        return
    if not doc.get('payroll_deposit') or doc.get('payroll_advance') or doc.get('payroll_accrual'):
        frappe.throw(_('Вкажіть лише підставу депонування зарплати'))
    deposit = frappe.get_doc('Payroll Deposit', doc.payroll_deposit)
    deposit.check_permission('read')
    if (deposit.docstatus != 1 or deposit.organization != doc.organization
            or getdate(doc.pay_period) != getdate(deposit.pay_period)
            or getdate(doc.posting_date) < getdate(deposit.posting_date)):
        frappe.throw(_('Невірна підстава депонування зарплати'))
    allowed = available(deposit)
    own_paid = paid_by_employee(doc.name)
    for row in doc.employees:
        if money(row.amount) > allowed.get(row.employee, money(0)) + own_paid.get(row.employee, money(0)):
            frappe.throw(_('Сума перевищує залишок депонованої зарплати'))


@frappe.whitelist()
def deposit_unpaid(name, employees):
    from beeone_app.payroll.statement_payments import payout_rows

    lock('Payroll Statement', name)
    statement = frappe.get_doc('Payroll Statement', name)
    statement.check_permission('write')
    frappe.has_permission('Payroll Deposit', 'submit', throw=True)
    selected = set(frappe.parse_json(employees))
    rows = [r for r in payout_rows(name) if r['employee'] in selected]
    if not rows or {r['employee'] for r in rows} != selected:
        frappe.throw(_('Виберіть невиплачених працівників для депонування'))
    doc = frappe.get_doc(dict(doctype='Payroll Deposit', payroll_statement=name,
        organization=statement.organization, pay_period=statement.pay_period,
        posting_date=nowdate(), posting_time=nowtime(),
        employees=[dict(employee=r['employee'], amount=r['amount']) for r in rows]))
    doc.insert()
    doc.submit()
    return doc.name


def before_payment(doc, method=None):
    if doc.get('operation_kind') != 'payroll' or not doc.get('payroll_sheet'):
        return
    from beeone_app.payroll.statement_payments import distribute, refresh_statement

    lock('Payroll Statement', doc.payroll_sheet)
    sheet = frappe.get_doc('Payroll Statement', doc.payroll_sheet)
    sheet.check_permission('read')
    if sheet.get('payroll_deposit'):
        lock('Payroll Deposit', sheet.payroll_deposit)
    refresh_statement(sheet.name)
    exclude = (doc.doctype, doc.name)
    rows = distribute(sheet.name, doc.document_amount, exclude=exclude, employee=doc.get('payroll_employee'))
    if money(doc.document_amount) <= 0 or sum((money(r['amount']) for r in rows), money(0)) != money(doc.document_amount):
        frappe.throw(_('Сума перевищує залишок депонованої зарплати'))
    if is_deposit_payment(doc):
        from beeone_app.ledger.policy import ledger_enabled_on

        deposit = frappe.get_doc('Payroll Deposit', sheet.payroll_deposit)
        remaining = available(deposit, exclude=exclude)
        if deposit.docstatus != 1 or doc.currency != 'UAH' or not doc.get('reflect_in_ledger') or not ledger_enabled_on(doc.organization, doc.posting_date):
            frappe.throw(_('Для депонованої зарплати потрібен бухгалтерський облік у гривні'))
        if getdate(doc.posting_date) < getdate(deposit.posting_date):
            frappe.throw(_('Виплата не може передувати депонуванню'))
        for row in rows:
            if money(row['amount']) > remaining.get(row['employee'], money(0)):
                frappe.throw(_('Сума перевищує залишок депонованої зарплати'))


@frappe.whitelist()
def make_deposit_statement(name, payout_method='cash', cash_account=None):
    from beeone_app.payroll.doctype.payroll_statement.payroll_statement_form import default_cash_account

    deposit = frappe.get_doc('Payroll Deposit', name)
    deposit.check_permission('read')
    frappe.has_permission('Payroll Statement', 'create', throw=True)
    if deposit.docstatus != 1 or payout_method not in ('cash', 'card'):
        frappe.throw(_('Невірна підстава депонування зарплати'))
    doc = frappe.new_doc('Payroll Statement')
    doc.update(dict(organization=deposit.organization, posting_date=nowdate(), posting_time=nowtime(),
        pay_period=deposit.pay_period, state='draft', statement_kind='deposited', payroll_deposit=name,
        payout_method=payout_method, cash_account_type='Cash Box' if payout_method == 'cash' else 'Bank Account',
        cash_account=cash_account or default_cash_account(deposit.organization, payout_method)))
    for employee, amount in available(deposit).items():
        if amount > 0:
            doc.append('employees', dict(employee=employee, amount=amount,
                iban=frappe.db.get_value('Employee', employee, 'iban') if payout_method == 'card' else None))
    if not doc.employees:
        frappe.throw(_('Немає залишку депонованої зарплати'))
    return doc


@frappe.whitelist()
def make_cash_return(name):
    deposit = frappe.get_doc('Payroll Deposit', name)
    deposit.check_permission('read')
    frappe.has_permission('Cash Payment', 'create', throw=True)
    if deposit.docstatus != 1:
        frappe.throw(_('Невірна підстава депонування зарплати'))
    statement = frappe.get_doc('Payroll Statement', deposit.payroll_statement)
    doc = frappe.new_doc('Cash Payment')
    doc.update(dict(operation_kind='to_bank', organization=deposit.organization,
        cash_box=statement.cash_account, posting_date=nowdate(), posting_time=nowtime(),
        document_amount=deposit.total_amount, comment=_('Повернення готівки за депонуванням {0}').format(name)))
    return doc
