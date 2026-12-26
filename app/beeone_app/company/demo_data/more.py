"""Додаткові пов'язані приклади запасів, виробництва та майна."""

import frappe
from frappe.utils import nowdate

DOCUMENTS = ['Inventory Writedown', 'Stock Count', 'Stock Write-off', 'Stock Surplus', 'Customer Return', 'Supplier Return',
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
    writedown(g)
    for i, asset in enumerate(frappe.get_all('Fixed Asset', pluck='name', limit_page_length=5)):
        g.insert('Asset Transfer', **g.header(), department_to=d.sales_department,
            responsible_to=d.staff[i].name, reason='Передача матеріально відповідальній особі',
            assets=[{'asset': asset, 'department_from': d.c.department, 'department_to': d.sales_department,
                'responsible_to': d.staff[i].name}])
        investment(g, asset, 3000+i*500)
        g.post('Asset Modernization', **g.header(), asset=asset, amount=3000+i*500,
            new_useful_life_months=72, reflect_in_ledger=1, reflect_in_management=1,
            comment='Оновлення обладнання')
        g.insert('Asset Count', **g.header(), department=d.c.department, responsible=d.staff[i].name,
            basis='Планова річна інвентаризація', assets=[{'asset':asset, 'department':d.c.department,
                'accounting_qty':1, 'actual_qty':1, 'residual_value':frappe.db.get_value(
                    'Asset Acquisition Item', {'asset':asset}, 'cost')}])
    for i, employee in enumerate(d.staff):
        g.insert('Employee Certificate', certificate_date=nowdate(), employee=employee.name,
            organization=d.org, certificate_kind='employment', purpose='За місцем вимоги', show_salary=1)
    for i in range(10):
        g.post('Ledger Operation', **g.header(), operation_content='Коригування забезпечення витрат',
            entries=[{'account_dr': frappe.db.get_value('Ledger Account', {'code': '92'}),
                'account_cr': frappe.db.get_value('Ledger Account', {'code': '471'}), 'amount': 1000+i*100,
                'content': 'Резерв майбутніх витрат'}])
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


def returns(g):
    """Повернення покупців і постачальникам — останнім кроком перед закриттям, за документами БЕЗ податкової накладної.

    Повернення після ПН потребує розрахунку коригування (ПКУ ст. 192.1): ПП-3 / ПвП-3 сторнують 643 / 644, а ПН вже перенесла
    ПДВ на 6412 / 6442, тож сальдо 6432 / 6442 стало б протилежним виду рахунку (T-3122). Тому основою беруться відвантаження без
    виданої ПН і надходження без отриманої; ПДВ рядка — частка ПДВ документа-основи (у неплатника нуль)."""
    d = g.demo
    invoiced = {
        'Customer Return': set(frappe.get_all('Tax Invoice', filters={'organization': d.org, 'docstatus': 1,
            'base_document_type': 'Sales Shipment'}, pluck='base_document', limit_page_length=0)),
        'Supplier Return': set(frappe.get_all('Incoming Tax Invoice', filters={'organization': d.org, 'docstatus': 1,
            'purchase_document_type': 'Purchase Receipt'}, pluck='purchase_document', limit_page_length=0)),
    }
    for dt, source, op, basis, kind in [('Customer Return', 'Sales Shipment', 'from_customer', 'base_shipment', 'sale'),
            ('Supplier Return', 'Purchase Receipt', 'to_supplier', 'base_receipt', 'from_supplier')]:
        names = [name for name in frappe.get_all(source, filters={'organization': d.org, 'docstatus': 1,
            'operation_kind': kind}, pluck='name', order_by='posting_date asc, posting_time asc, name asc',
            limit_page_length=0) if name not in invoiced[dt]]
        made = 0
        for name in names:
            if made == 10:
                break
            doc = frappe.get_doc(source, name)
            row = doc.inventory[0].as_dict()
            for field in ('name', 'parent', 'parenttype', 'parentfield', 'doctype', 'idx'):
                row.pop(field, None)
            # повернення одиниці товару: ПДВ — частка ПДВ рядка документа-основи
            unit_vat = round(float(row.get('vat_amount') or 0) / float(row.get('qty') or 1), 2)
            row['qty'] = 1
            row['amount'] = row['price']
            row['vat_amount'] = unit_vat
            row['total'] = row['amount'] + row['vat_amount']
            # товар основи міг бути проданий після надходження (серійний, одиничний): береться наступний документ
            frappe.db.savepoint('demo_return')
            try:
                g.post(dt, **g.header(), operation_kind=op, counterparty=doc.counterparty, contract=doc.contract,
                    currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation=doc.vat_taxation,
                    warehouse=d.c.warehouse, department=d.c.department, business_line=d.business_line,
                    inventory=[row], return_reason='Пошкоджена етикетка', **{basis: name})
                made += 1
            except frappe.ValidationError as error:
                frappe.db.rollback(save_point='demo_return')
                print(f'Демо: {dt} за {name} пропущено: {error}', flush=True)


def investment(g, asset, amount):
    """Капітальні витрати на модернізацію: звичайна проведена бухгалтерська операція Дт 1521 Кт 631 (капітальні інвестиції;
    модернізацію МД-1 списує з 1521 — Інструкція № 291, рахунок 15, інакше 1521 має кредитове сальдо)."""
    d = g.demo
    values = {'Fixed Asset':asset, 'Counterparty':d.suppliers[0].name,
        'Counterparty Contract':d.suppliers[0].contract, 'Organization':d.org,
        'Item':d.items[0].name, 'Business Unit':d.c.warehouse}
    entry = {'amount':amount, 'content':'Роботи підрядника з модернізації обладнання'}
    for side, code in [('dr','1521'), ('cr','631')]:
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


def writedown(g):
    """T-2851: уцінка запасів до чистої вартості реалізації — НП(С)БО 9, Дт 946 Кт 281 за партіями. Документ вимагає
    політики «Собівартість у бухобліку — партіями при проведенні»: нова редакція політики діє з початку поточного місяця,
    тож закриті місяці демо (К1) і проведені в них відвантаження не змінюються."""
    d = g.demo
    from beeone_app.company.policy import last_values

    date = str(d.today)
    first = str(frappe.utils.get_first_day(d.today))
    if not (last_values(d.org, date) or {}).get('ledger_cost_on_posting'):
        base = frappe.get_doc('Accounting Policy', frappe.get_all('Accounting Policy', filters={'organization': d.org},
            order_by='valid_from desc', pluck='name', limit=1)[0])
        values = base.as_dict()
        for field in ('name', 'owner', 'creation', 'modified', 'modified_by', 'docstatus', 'idx'):
            values.pop(field, None)
        values.update(valid_from=first, ledger_cost_on_posting=1)
        policy = frappe.get_doc(values)
        policy.flags.system_fill = True
        policy.insert(ignore_permissions=True)
    for part in range(3):
        doc = frappe.get_doc({'doctype': 'Inventory Writedown', 'organization': d.org, 'posting_date': date,
            'posting_time': f'{18 + part}:00:00', 'operation_kind': 'writedown', 'warehouse': d.c.warehouse,
            'comment': 'Уцінка залишків із сумнівним терміном придатності до чистої вартості реалізації'})
        doc.fill_batches()
        rows = [row for row in doc.items if row.book_value > 0][part * 3: part * 3 + 2]
        doc.set('items', rows)
        for number, row in enumerate(rows):
            row.net_realizable_value = round(row.book_value * (0.9 - number * 0.05), 2)
        doc.insert(ignore_permissions=True)
        doc.submit()
        g.posted.append({'doctype': 'Inventory Writedown', 'name': doc.name})
