"""Additive, idempotent setup; never rewrite an existing account or its references."""

import frappe
from frappe import _


def execute():
    existing = frappe.db.get_value('Ledger Account', {'code': '662'}, 'name')
    if existing:
        doc = frappe.get_doc('Ledger Account', existing)
        if (doc.name != '662' or doc.account_kind != 'passive' or doc.is_group
                or doc.currency_accounting or doc.off_balance
                or [r.subconto_kind for r in doc.subconto] != ['employee']):
            frappe.throw(_('Рахунок 662 має несумісну структуру; наявні дані збережено'))
    else:
        if frappe.db.exists('Ledger Account', '662'):
            frappe.throw(_('Рахунок 662 має несумісну структуру; наявні дані збережено'))
        frappe.get_doc(dict(doctype='Ledger Account', code='662',
            account_name='Розрахунки з депонентами', account_kind='passive', parent_account='66',
            is_group=0, currency_accounting=0, quantity_accounting=0, off_balance=0,
            is_predefined=1, subconto=[dict(subconto_kind='employee', turnover_only=0)])).insert(ignore_permissions=True)
    from beeone_app.payroll.doctype.payroll_deposit.payroll_deposit import ensure_movement_registers

    ensure_movement_registers()
