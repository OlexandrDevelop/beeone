"""Додаткові пов'язані приклади запасів, виробництва та майна."""

import frappe
from frappe.utils import nowdate

DOCUMENTS = ['Stock Count', 'Stock Write-off', 'Stock Surplus', 'Customer Return', 'Supplier Return',
    'Production', 'Asset Transfer', 'Asset Modernization', 'Asset Count', 'Ledger Operation', 'Employee Certificate']
CATALOGS = ['Lease Agreement', 'Recurring Payment']  # T-2790: регулярні платежі cash_gap.py


def generate(g):
    d = g.demo
    income = frappe.db.get_value('Income Expense Item', {'predefined_id': 'surplus_income'})
    expense = frappe.db.get_value('Income Expense Item', {'predefined_id': 'payroll'})
    for i in range(10):
        item = d.items[i % len(d.items)]
        row = {'item': item.name, 'qty': 1, 'uom_doctype': 'UOM', 'uom': item.uom, 'conversion_factor': 1}
        common = {**g.header(), 'warehouse': d.c.warehouse, 'department': d.c.department,
            'business_line': d.business_line}
        g.insert('Stock Count', **common, inventory=[{**row, 'accounting_qty': 30, 'actual_qty': 30,
            'unit_cost': item.buy}])
        g.post('Stock Surplus', **common, operation_kind='surplus', income_item=income,
            inventory=[{**row, 'price': item.buy, 'amount': item.buy}])
        g.post('Stock Write-off', **common, operation_kind='spoilage', expense_item=expense,
            inventory=[{**row, 'reason': 'Пошкодження пакування при транспортуванні'}])
    for dt, source, op, basis in [('Customer Return', 'Sales Shipment', 'from_customer', 'base_shipment'),
            ('Supplier Return', 'Purchase Receipt', 'to_supplier', 'base_receipt')]:
        for name in frappe.get_all(source, filters={'organization': d.org, 'docstatus': 1}, pluck='name',
                order_by='posting_date asc, posting_time asc', limit_page_length=10):
            doc = frappe.get_doc(source, name)
            row = doc.inventory[0].as_dict()
            for field in ('name', 'parent', 'parenttype', 'parentfield', 'doctype', 'idx'):
                row.pop(field, None)
            row['qty'] = 1
            row['amount'] = row['price']
            row['vat_amount'] = round(row['price'] * 0.2, 2)
            row['total'] = row['amount'] + row['vat_amount']
            g.insert(dt, **g.header(), operation_kind=op, counterparty=doc.counterparty, contract=doc.contract,
                currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation='taxable',
                warehouse=d.c.warehouse, department=d.c.department, business_line=d.business_line,
                inventory=[row], return_reason='Пошкоджена етикетка', **{basis: name})
    for i, asset in enumerate(frappe.get_all('Fixed Asset', pluck='name', limit_page_length=5)):
        g.insert('Asset Transfer', **g.header(), department_to=d.sales_department,
            responsible_to=d.staff[i].name, reason='Передача матеріально відповідальній особі',
            assets=[{'asset': asset, 'department_from': d.c.department, 'department_to': d.sales_department,
                'responsible_to': d.staff[i].name}])
        investment(g, asset, 3000+i*500)
        g.insert('Asset Modernization', **g.header(), asset=asset, amount=3000+i*500,
            new_useful_life_months=72, reflect_in_ledger=1, reflect_in_management=1,
            comment='Оновлення обладнання, проєкт документа')
        g.insert('Asset Count', **g.header(), department=d.c.department, responsible=d.staff[i].name,
            basis='Планова річна інвентаризація', assets=[{'asset':asset, 'department':d.c.department,
                'accounting_qty':1, 'actual_qty':1, 'residual_value':frappe.db.get_value(
                    'Asset Acquisition Item', {'asset':asset}, 'cost')}])
    for i, employee in enumerate(d.staff):
        g.insert('Employee Certificate', certificate_date=nowdate(), employee=employee.name,
            organization=d.org, certificate_kind='employment', purpose='За місцем вимоги', show_salary=1)
    for i in range(10):
        g.insert('Ledger Operation', **g.header(), operation_content='Проєкт коригування забезпечення витрат',
            entries=[{'account_dr': frappe.db.get_value('Ledger Account', {'code': '92'}),
                'account_cr': frappe.db.get_value('Ledger Account', {'code': '471'}), 'amount': 1000+i*100,
                'content': 'Резерв майбутніх витрат, документ для ознайомлення'}])
    party = d.suppliers[0]
    for i in range(5):
        contract = g.insert('Counterparty Contract', counterparty=party.name, organization=d.org,
            contract_kind='other', contract_date=d.start, settlement_currency=d.currency,
            settlement_mode='by_contract', contract_name=f'Оренда секції {i+1}')
        g.insert('Lease Agreement', title=f'Оренда складського приміщення {i+1}', organization=d.org,
            lease_kind='operating', counterparty=party.name, contract=contract.name,
            object_name=f'Складське приміщення, секція {i+1}', start_date=d.start,
            end_date=f'{frappe.utils.getdate(nowdate()).year+2}-12-31', off_balance_value=120000,
            monthly_rent=5000+i*1000, vat_rate=d.vat, income_expense_item=expense, department=d.c.department)


def investment(g, asset, amount):
    """Капітальні витрати на модернізацію: звичайна проведена бухгалтерська операція."""
    d = g.demo
    values = {'Fixed Asset':asset, 'Counterparty':d.suppliers[0].name,
        'Counterparty Contract':d.suppliers[0].contract, 'Organization':d.org,
        'Item':d.items[0].name, 'Business Unit':d.c.warehouse}
    entry = {'amount':amount, 'content':'Роботи підрядника з модернізації обладнання'}
    for side, code in [('dr','1522'), ('cr','631')]:
        account = frappe.get_doc('Ledger Account', frappe.db.get_value('Ledger Account', {'code':code}, 'name'))
        entry[f'account_{side}'] = account.name
        if account.quantity_accounting:
            entry[f'qty_{side}'] = 1
        if account.currency_accounting:
            entry[f'currency_{side}'] = d.currency
            entry[f'currency_amount_{side}'] = amount
        for number, row in enumerate(account.subconto, 1):
            dt = frappe.db.get_value('Subconto Kind', row.subconto_kind, 'reference_doctype')
            if dt not in values:
                continue
            entry[f'subconto_{side}_kind_{number}'] = row.subconto_kind
            entry[f'subconto_{side}_doctype_{number}'] = dt
            entry[f'subconto_{side}_{number}'] = values[dt]
    g.post('Ledger Operation', **g.header(), operation_content='Капітальні витрати на модернізацію', entries=[entry])
