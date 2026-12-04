"""Salary bank exchange, docs/зарплата/платіжна-відомість.md, T-2590.

Export uses the official Mono Privat-compatible four-field template. Result CSV
is an explicitly documented normalized adapter, not a guessed native bank file.
"""

import csv
import hashlib
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _

from beeone_app.payroll.deposits import lock, money
from beeone_app.payroll.statement_payments import payout_rows

EXPORT_COLUMNS = ('RLSUM', 'LSTBL', 'INN', 'RLKOD')
RESULT_COLUMNS = ('INN', 'RLSUM', 'STATUS', 'REASON', 'REFERENCE', 'DATE')


def authorize(statement, write=True):
    statement.check_permission('write' if write else 'read')
    if frappe.session.user != 'Administrator' and 'Бачити зарплату' not in frappe.get_roles():
        frappe.throw(_('Потрібне право «Бачити зарплату»'), frappe.PermissionError)


def check_statement(statement):
    if (statement.payout_method != 'card' or statement.statement_kind != 'wages'
            or statement.state not in ('approved', 'partially_paid')):
        frappe.throw(_('Потрібна затверджена карткова відомість зарплати'))


def render_csv(rows):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, delimiter=';', lineterminator='\r\n')
    writer.writerow(EXPORT_COLUMNS)
    for row in rows:
        writer.writerow((f"{money(row.amount):.2f}", row.employee_number, row.tax_id, row.full_name))
    return stream.getvalue().encode('utf-8-sig')


def save_batch(batch):
    batch.flags.bank_exchange_command = True
    batch.save(ignore_permissions=True)


@frappe.whitelist()
def export_statement(name):
    from beeone_app.core.localization import validate_iban

    lock('Payroll Statement', name)
    statement = frappe.get_doc('Payroll Statement', name)
    authorize(statement)
    check_statement(statement)
    if not statement.get('salary_project'):
        frappe.throw(_('Вкажіть зарплатний проєкт'))
    project = frappe.get_doc('Salary Project', statement.salary_project)
    project.check_permission('read')
    project.validate()
    if project.disabled or project.organization != statement.organization or project.bank_account != statement.cash_account:
        frappe.throw(_('Зарплатний проєкт не відповідає організації та рахунку відомості'))
    batch = frappe.get_doc(dict(doctype='Payroll Bank Export', payroll_statement=name,
        organization=statement.organization, salary_project=project.name, bank=project.bank,
        contract_number=project.contract_number, file_format=project.file_format,
        bank_account=project.bank_account, cash_flow_item=project.cash_flow_item))
    tax_ids = set()
    for row in payout_rows(name):
        emp = frappe.get_doc('Employee', row['employee'])
        emp.check_permission('read')
        if emp.organization != statement.organization or emp.payout_method != 'card':
            frappe.throw(_('Працівник не відповідає зарплатній відомості'))
        if not emp.iban:
            frappe.throw(_('Не заповнено зарплатний рахунок працівника „{0}“').format(emp.title))
        try:
            iban = validate_iban(emp.iban)
        except (frappe.ValidationError, ValueError):
            frappe.throw(_('Невірний зарплатний рахунок працівника „{0}“').format(emp.title))
        individual = frappe.get_doc('Individual', emp.individual)
        individual.check_permission('read')
        tax_id = individual.tax_id or ''
        full_name = individual.full_name or ''
        if not re.fullmatch(r'[0-9]{10}', tax_id) or tax_id in tax_ids:
            frappe.throw(_('Потрібен унікальний РНОКПП працівника „{0}“').format(emp.title))
        if not emp.employee_number or not full_name or full_name[0] in '=+@-' or '\n' in full_name or '\r' in full_name:
            frappe.throw(_('Невірні реквізити працівника для банківського файлу'))
        amount = money(row['amount'])
        if not Decimal('1') <= amount <= Decimal('10000000000'):
            frappe.throw(_('Сума зарплатної виплати поза межами формату банку'))
        tax_ids.add(tax_id)
        batch.append('employees', dict(employee=emp.name, full_name=full_name, tax_id=tax_id,
            employee_number=emp.employee_number, iban=iban, amount=amount, credit_status='pending'))
    if not batch.employees:
        frappe.throw(_('Немає невиплачених рядків для банківського експорту'))
    save_batch(batch)
    file = frappe.get_doc(dict(doctype='File', file_name=batch.name + '.csv',
        content=render_csv(batch.employees), attached_to_doctype='Payroll Statement',
        attached_to_name=name, is_private=1)).insert(ignore_permissions=True)
    batch.export_file = file.file_url
    save_batch(batch)
    return dict(name=batch.name, file_url=file.file_url)


def parse_result(content):
    try:
        if isinstance(content, bytes):
            content = content.decode('utf-8-sig')
        reader = csv.DictReader(io.StringIO(content.lstrip('\ufeff'), newline=''), delimiter=';', strict=True)
        if tuple(reader.fieldnames or ()) != RESULT_COLUMNS:
            raise ValueError('columns')
        result, seen = [], set()
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError('columns')
            tax_id, amount, status, reason, reference, day = (row[k].strip() for k in RESULT_COLUMNS)
            if tax_id in seen or not re.fullmatch(r'[0-9]{10}', tax_id):
                raise ValueError('tax id')
            if not re.fullmatch(r'[0-9]+[.,][0-9]{2}', amount):
                raise ValueError('amount')
            amount = Decimal(amount.replace(',', '.'))
            if amount <= 0 or not amount.is_finite():
                raise ValueError('amount')
            if status not in ('credited', 'rejected') or (status == 'credited' and not reference) or (status == 'rejected' and not reason):
                raise ValueError('status')
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) or len(reference) > 140:
                raise ValueError('date/reference')
            date.fromisoformat(day)
            seen.add(tax_id)
            result.append(dict(tax_id=tax_id, amount=amount, credit_status=status,
                rejection_reason=reason, bank_reference=reference, payment_date=day))
        if not result:
            raise ValueError('empty')
        return result
    except (UnicodeError, csv.Error, ValueError, InvalidOperation):
        frappe.throw(_('Невірний реєстр банку: очікується INN;RLSUM;STATUS;REASON;REFERENCE;DATE'))


def result_key(project, reference):
    return hashlib.sha256((project + '\0' + reference).encode()).hexdigest()


@frappe.whitelist()
def import_result(name, file_url):
    """All rows are checked before any posting; savepoint also protects direct callers."""
    batch = frappe.get_doc('Payroll Bank Export', name)
    lock('Payroll Statement', batch.payroll_statement)
    batch.reload()  # another import may have completed while this transaction waited
    statement = frappe.get_doc('Payroll Statement', batch.payroll_statement)
    authorize(statement)
    batch.check_permission('read')
    frappe.has_permission('Bank Payment', 'create', throw=True)
    frappe.has_permission('Bank Payment', 'submit', throw=True)
    file = frappe.get_doc('File', {'file_url': file_url})
    file.check_permission('read')
    if (not file.is_private or file.attached_to_doctype != 'Payroll Statement'
            or file.attached_to_name != statement.name or file.file_url == batch.export_file):
        frappe.throw(_('Прикріпіть приватний реєстр результату до цієї відомості'))
    results = parse_result(file.get_content())
    snapshot = {r.tax_id: r for r in batch.employees}
    remaining = {r['employee']: money(r['amount']) for r in payout_rows(statement.name)}
    todo, keys = [], set()
    for value in results:
        row = snapshot.get(value['tax_id'])
        if not row or money(row.amount) != value['amount']:
            frappe.throw(_('Реєстр банку не відповідає знімку експортованої відомості'))
        if row.credit_status != 'pending':
            if any(str(row.get(k) or '') != str(v) for k, v in value.items() if k not in ('tax_id', 'amount')):
                frappe.throw(_('Суперечливий повтор результату банку'))
            if row.credit_status == 'credited' and frappe.db.get_value('Bank Payment', row.bank_payment, 'docstatus') != 1:
                frappe.throw(_('Платіж скасовано; створіть новий банківський експорт'))
            continue
        check_statement(statement)
        if (statement.organization != batch.organization or statement.cash_account != batch.bank_account
                or statement.get('salary_project') != batch.salary_project):
            frappe.throw(_('Реквізити відомості змінилися після банківського експорту'))
        if value['payment_date'] < str(statement.posting_date)[:10] or value['payment_date'] > frappe.utils.nowdate():
            frappe.throw(_('Дата банківського результату поза періодом виплати'))
        key = result_key(batch.salary_project, value['bank_reference']) if value['credit_status'] == 'credited' else None
        if key and (key in keys or frappe.db.exists('Payroll Bank Export Employee', {'result_key': key})):
            frappe.throw(_('Банківську операцію вже використано'))
        if key:
            keys.add(key)
        if value['amount'] > remaining.get(row.employee, money(0)):
            frappe.throw(_('Банківський результат перевищує невиплачений залишок працівника'))
        todo.append((row, value, key))
    frappe.db.savepoint('salary_bank_import')
    try:
        payments = []
        for row, value, key in todo:
            row.update({k: v for k, v in value.items() if k not in ('tax_id', 'amount')})
            if key:
                row.result_key = key
                save_batch(batch)
                payment = make_payment(statement, batch, row)
                row.bank_payment = payment.name
                save_batch(batch)  # bind the immutable recipient before posting
                payment.submit()
                payments.append(payment.name)
            save_batch(batch)
            frappe.db.set_value('Payroll Statement Employee', {'parent': statement.name, 'employee': row.employee},
                dict(bank_credit_status='Зараховано' if key else 'Не зараховано',
                     bank_rejection_reason='' if key else row.rejection_reason), update_modified=False)
        return dict(payments=payments, processed=len(todo))
    except Exception:
        frappe.db.rollback(save_point='salary_bank_import')
        raise


def make_payment(statement, batch, row):
    doc = frappe.get_doc(dict(doctype='Bank Payment', operation_kind='payroll',
        organization=statement.organization, payroll_sheet=statement.name, payroll_employee=row.employee,
        payroll_bank_export=batch.name, bank_account=batch.bank_account, currency='UAH',
        posting_date=row.payment_date, posting_time='23:59:59', exchange_rate=1, exchange_multiplicity=1,
        cash_flow_item=batch.cash_flow_item, document_amount=row.amount, reflect_in_ledger=1,
        payment_purpose=_('Зарплата за відомістю {0}; операція банку {1}').format(statement.name, row.bank_reference)))
    doc.flags.salary_bank_import = True
    doc.insert()
    return doc


def validate_payment(doc, method=None):
    old = doc.get_doc_before_save()
    if old and old.get('payroll_bank_export'):
        for field in ('payroll_bank_export', 'payroll_employee', 'payroll_sheet', 'organization', 'bank_account',
                      'document_amount', 'posting_date', 'currency', 'operation_kind', 'reflect_in_ledger'):
            if str(doc.get(field)) != str(old.get(field)):
                frappe.throw(_('Реквізити імпортованої банківської виплати незмінні'))
    if not doc.get('payroll_bank_export') and not doc.get('payroll_employee'):
        return
    batch = frappe.get_doc('Payroll Bank Export', doc.get('payroll_bank_export'))
    rows = [r for r in batch.employees if r.employee == doc.get('payroll_employee')]
    if len(rows) != 1:
        frappe.throw(_('Невірна прив’язка банківської виплати до працівника'))
    row = rows[0]
    if (doc.operation_kind != 'payroll' or doc.currency != 'UAH' or not doc.reflect_in_ledger
            or doc.organization != batch.organization or doc.payroll_sheet != batch.payroll_statement
            or doc.bank_account != batch.bank_account or money(doc.document_amount) != money(row.amount)
            or str(doc.posting_date)[:10] != str(row.payment_date)[:10]):
        frappe.throw(_('Невірна прив’язка банківської виплати до працівника'))
    if doc.is_new() and doc.flags.salary_bank_import:
        return
    if row.bank_payment != doc.name or row.credit_status != 'credited':
        frappe.throw(_('Невірна прив’язка банківської виплати до працівника'))


def on_cancel_payment(doc, method=None):
    if doc.get('payroll_bank_export'):
        lock('Payroll Statement', doc.payroll_sheet)
        frappe.db.set_value('Payroll Statement Employee', {'parent': doc.payroll_sheet, 'employee': doc.payroll_employee},
            dict(bank_credit_status='Скасовано', bank_rejection_reason=''), update_modified=False)
