"""Періодичні та рідкісні операції: змістовні проєкти без закриття періодів."""

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, nowdate

DOCUMENTS = ['Asset Disposal', 'Asset Revaluation', 'Depreciation', 'Rent Accrual', 'Leased Asset Return',
    'Leased Asset Receipt', 'Special Wear Issue', 'Month Closing', 'Ledger Period Closing', 'Timesheet',
    'Payroll Advance', 'Time Sheet Entry', 'Piecework Order', 'Other Expenses']
CATALOGS = ['Provision Settings', 'Loan']


def generate(g):
    d = g.demo
    expense = frappe.db.get_value('Income Expense Item', {'predefined_id': 'payroll'})
    if not frappe.db.exists('Ledger Account', {'code':'101'}):
        g.insert('Ledger Account', code='101', account_name='Земельні ділянки', account_kind='active',
            parent_account=frappe.db.get_value('Ledger Account', {'code':'10'}, 'name'),
            subconto=[{'subconto_kind':frappe.db.get_value('Subconto Kind', {'reference_doctype':'Fixed Asset'}, 'name')}])
    land = g.insert('Fixed Asset', title='Земельна ділянка пасіки', asset_group='land',
        depreciation_method='none', asset_state='not_accepted')
    g.post('Asset Acquisition', **g.header(), operation_kind='surplus', department=d.c.department,
        assets=[{'asset':land.name, 'qty':1, 'cost':150000, 'commissioning_date':d.start,
            'depreciation_method':'none', 'income_expense_item':expense, 'business_line':d.business_line}])
    g.insert('Asset Revaluation', **g.header(), asset=land.name, fair_value=180000,
        reflect_in_ledger=1, reflect_in_management=1, comment='Проєкт оцінки земельної ділянки')
    for i, asset in enumerate(frappe.get_all('Fixed Asset', pluck='name', limit_page_length=5)):
        g.insert('Asset Disposal', **g.header(), operation_kind='write_off', reason='Проєкт списання зношеного майна',
            income_expense_item=expense, business_line=d.business_line,
            assets=[{'asset':asset, 'department':d.c.department}])
    for month in range(3):
        period = get_first_day(add_months(nowdate(), -month))
        g.insert('Month Closing', **g.header(), period_month=period, lock_after=0, transfer_to_ledger=0)
        g.insert('Ledger Period Closing', **g.header(), period=period)
    g.insert('Provision Settings', organization=d.org, doubtful_method='classification',
        reserve_release_item=frappe.db.get_value('Income Expense Item', {'predefined_id':'surplus_income'}), vacation_expense_item=expense, vacation_reserve=1,
        ssc_rate=22,
        planned_vacation_pay_year=180000, planned_wage_fund_year=3000000,
        classes=[{'days_from':0,'days_to':30,'percent':3}, {'days_from':31,'days_to':90,'percent':10},
            {'days_from':91,'days_to':36500,'percent':50}])
    service = frappe.db.get_value('Item', {'item_type':'service'}, 'name')
    uom = frappe.db.get_value('Item', service, 'stock_uom')
    work = frappe.db.get_value('Work Kind', {}, 'name')
    for i in range(10):
        employee = d.staff[i % len(d.staff)]
        g.insert('Time Sheet Entry', **g.header(), employee=employee.name, department=d.c.department,
            entries=[{'work_date':nowdate(), 'work_kind':work, 'hours':2}])
        g.insert('Piecework Order', **g.header(), department=d.c.department,
            works=[{'employee':employee.name, 'item':service, 'qty':10, 'uom':uom,
                'conversion_factor':1, 'rate':25}])
        party = d.suppliers[i % 2]
        g.insert('Other Expenses', **g.header(), counterparty=party.name, contract=party.contract,
            supplier_doc_number=f'ДЕМО-ПОСЛУГИ-{i+1}', supplier_doc_date=d.start, currency=d.currency,
            exchange_rate=1, exchange_multiplicity=1, department=d.c.department,
            expenses=[{'income_expense_item':expense, 'description':'Обслуговування фасувального обладнання',
                'business_line':d.business_line, 'department':d.c.department, 'amount':1000+i*100,
                'vat_rate':d.vat, 'vat_amount':200+i*20, 'total':1200+i*120}])
    g.insert('Timesheet', **g.header(), department=d.c.department, period_month=d.start,
        days=[{'employee':e.name, 'work_date':nowdate(),
            'mark':'worked' if frappe.utils.getdate(nowdate()).weekday()<5 else 'day_off',
            'hours':8 if frappe.utils.getdate(nowdate()).weekday()<5 else 0} for e in d.staff
            if frappe.db.get_value('Employee', e.name, 'department')==d.c.department])
    g.insert('Payroll Advance', **g.header(), pay_period=d.start,
        employees=[{'employee':e.name, 'salary':e.salary, 'worked_hours':80, 'norm_hours':160,
            'accrued':e.salary/2, 'pit':e.salary*0.09, 'military_levy':e.salary*0.025,
            'net_pay':e.salary*0.385} for e in d.staff])
    for name in frappe.get_all('Lease Agreement', filters={'organization':d.org}, pluck='name', limit_page_length=5):
        lease = frappe.get_doc('Lease Agreement', name)
        g.post('Leased Asset Receipt', **g.header(), lease=name, operation_kind='operating',
            amount=lease.off_balance_value, reflect_in_ledger=1, reflect_in_management=1)
        g.insert('Leased Asset Return', **g.header(), lease=name, amount=lease.off_balance_value, reflect_in_ledger=1)
        g.insert('Rent Accrual', **{**g.header(), 'posting_date':get_last_day(nowdate())}, reflect_in_ledger=1, reflect_in_management=1,
            business_line=d.business_line, leases=[{'lease':name, 'counterparty':lease.counterparty,
                'days':30, 'amount':lease.monthly_rent, 'amount_net':lease.monthly_rent,
                'vat_amount':lease.monthly_rent*0.2}])
    # Позики — лише приклади договорів; видачі та банківські відправлення не створюються.
    for i in range(5):
        contract = g.insert('Counterparty Contract', counterparty=d.suppliers[0].name, organization=d.org,
            contract_kind='other', contract_date=d.start, settlement_currency=d.currency,
            settlement_mode='by_contract', contract_name=f'Фінансування сезону {i+1}').name
        g.insert('Loan', loan_title=f'Фінансування сезонної закупівлі {i+1}', organization=d.org,
            lender=d.suppliers[0].name, contract=contract, loan_kind='loan', term_kind='short_term',
            currency=d.currency, principal=100000+i*25000, annual_rate=12,
            ledger_account=frappe.db.get_value('Ledger Account', {'code':'6851'}, 'name'),
            start_date=d.start, end_date=add_months(d.start, 12))
    assets = []
    for asset in frappe.get_all('Fixed Asset', filters={'asset_group':['!=','land']}, pluck='name', limit_page_length=5):
        cost = frappe.db.get_value('Asset Acquisition Item', {'asset':asset}, 'cost')
        assets.append({'asset':asset, 'cost':cost, 'residual_before':cost, 'accumulated_before':0, 'amount':round(cost/60, 2),
            'depreciation_method':'straight_line', 'useful_life_months':60, 'department':d.c.department,
            'income_expense_item':expense, 'business_line':d.business_line})
    g.insert('Depreciation', **{**g.header(), 'posting_date':get_last_day(nowdate())},
        period_month=d.start, assets=assets)
    for i in range(5):
        wear = g.insert('Item', item_name=f'Рукавички пасічника, розмір {i+6}', item_type='stock',
            stock_uom=d.items[0].uom, vat_rate=d.vat)
        g.insert('Ledger Account Mapping', account_purpose='stock', organization=d.org,
            object_type='Item', object=wear.name, warehouse=d.c.warehouse,
            account=frappe.db.get_value('Ledger Account', {'code':'221'}, 'name'))
        g.post('Purchase Receipt', **g.header(), operation_kind='from_supplier',
            counterparty=d.suppliers[0].name, contract=d.suppliers[0].contract,
            supplier_number=f'ДЕМО-СПЕЦ-{i+1}', supplier_date=d.start,
            currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation='taxable',
            warehouse=d.c.warehouse, department=d.c.department,
            inventory=[d.row(frappe._dict(name=wear.name,uom=d.items[0].uom), 20, 80)])
        g.post('Special Wear Issue', **g.header(), warehouse=d.c.warehouse, recipient_type='employee',
            employee=d.staff[i].name, department=d.c.department, writeoff_method='at_once',
            reflect_in_ledger=1, reflect_in_management=1, income_expense_item=expense,
            business_line=d.business_line, items=[{'item':wear.name, 'quantity':1,
                'uom':d.items[0].uom, 'cost':80, 'expensed':80}])
