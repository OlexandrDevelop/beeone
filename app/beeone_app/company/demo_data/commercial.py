"""Безпечні приклади платіжних доручень, виписки та еквайрингу."""

import frappe
from frappe.utils import nowdate

DOCUMENTS = ['Card Payment', 'Cash Transfer', 'Payment Order', 'Bank Statement Line']
CATALOGS = [('Acquiring Terminal', False), ('Income Expense Item', True), ('Cash Flow Item', False)]


def iban(index):
    bban = f'300001{2600000000000000000+index:019d}'
    return f'UA{98-int(bban+"301000")%97:02d}{bban}'


def generate(g):
    d = g.demo
    from beeone_app.finance.data.income_expense_items import EXPENSE_ACCOUNT, EXPENSE_ELEMENTS
    expense = g.insert('Income Expense Item', title='Комісія банку за еквайринг', item_kind='expense',
        expense_class='indirect', distribution_method='none', expense_element=EXPENSE_ELEMENTS[-1],
        management_account=frappe.db.get_value('Management Account', {'code':EXPENSE_ACCOUNT}, 'name'))
    flow = g.insert('Cash Flow Item', title='Переказ між власними рахунками', direction='payment', cash_flow_activity='operating')
    party = d.suppliers[0]
    contract = g.insert('Counterparty Contract', counterparty=party.name, organization=d.org,
        contract_kind='other', contract_date=d.start, settlement_currency=d.currency,
        settlement_mode='by_contract', contract_name='Демонстраційний еквайринг')
    terminals = []
    for i in range(5):
        terminals.append(g.insert('Acquiring Terminal', title=f'Термінал магазину {i+1}', organization=d.org,
            acquirer=party.name, acquirer_contract=contract.name, bank_account=d.c.bank_account,
            currency=d.currency, terminal_id=f'DEMO-{i+1}', commission_percent=1.5,
            commission_expense_item=expense.name, commission_withheld=1).name)
    accounts = {}
    for i, supplier in enumerate(d.suppliers):
        accounts[supplier.name] = g.insert('Bank Account', owner_type='counterparty', owner=supplier.name,
            bank=frappe.db.get_value('Bank Account', d.c.bank_account, 'bank'), iban=iban(i+1),
            currency=d.currency, title=f'Демонстраційний рахунок постачальника {i+1}').name
    for i in range(10):
        customer, supplier = d.customers[i % 2], d.suppliers[i % 2]
        g.post('Card Payment', **g.header(), operation_kind='customer_payment', acquiring_terminal=terminals[i % 5],
            currency=d.currency, exchange_rate=1, exchange_multiplicity=1, counterparty=customer.name,
            cash_flow_item=d.cf_in, document_amount=500, card_mask='**** **** **** 1234',
            authorization_code=f'DEMO{i+1:04}', payment_details=[d.payment_row(customer.contract, 500)])
        g.post('Cash Transfer', **{**g.header(), 'posting_date':nowdate(), 'posting_time':'19:00:00'}, source_kind='cash', source_cash_box=d.c.cash_box,
            target_kind='bank', target_bank_account=d.c.bank_account, source_currency=d.currency,
            target_currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
            source_amount=50, target_amount=50, cash_flow_item=flow.name, payment_purpose='Внесення виручки на рахунок')
        g.insert('Payment Order', posting_date=nowdate(), organization=d.org, operation_kind='supplier_payment',
            bank_account=d.c.bank_account, currency=d.currency, counterparty=supplier.name,
            counterparty_bank_account=accounts[supplier.name], cash_flow_item=d.cf_out,
            document_amount=500, payment_purpose='Оплата продукції пасіки (демонстраційний документ)',
            payment_priority='5', payment_date=nowdate(), order_state='prepared',
            payment_details=[d.payment_row(supplier.contract, 500)])
        g.insert('Bank Statement Line', bank_account=d.c.bank_account, operation_date=nowdate(), amount=500,
            currency=d.currency, counterparty=customer.name, contract=customer.contract,
            counterparty_name=frappe.db.get_value('Counterparty', customer.name, 'counterparty_name'),
            bank_document_number=f'ДЕМО-{i+1:04}', external_id=f'DEMO-STATEMENT-{i+1:04}',
            payment_purpose='Демонстраційна виписка — очікує зіставлення', line_state='new')
