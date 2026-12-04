# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The cost adjustments of «Закриття місяця» in «Запаси» get the moment of the closing (T-2514).

The step «Собівартість» wrote each adjustment at the moment of the corrected expense; all the movements of a document have
its moment (docs/склад/регістр-запаси.md, check 4 of docs/адміністрування/перевірка-регістрів.md). The adjustments and the
closing are in the same month, so the monthly totals and the balances do not change: only the date and time are moved.
"""

import frappe


def execute():
    if not (frappe.db.table_exists("Stock") and frappe.db.table_exists("Month Closing")):
        return
    frappe.db.sql(
        """UPDATE `tabStock` SET posting_date = (SELECT mc.posting_date FROM `tabMonth Closing` mc WHERE mc.name = `tabStock`.registrar),
        posting_time = (SELECT mc.posting_time FROM `tabMonth Closing` mc WHERE mc.name = `tabStock`.registrar)
        WHERE registrar_type = 'Month Closing' AND registrar IN (SELECT name FROM `tabMonth Closing`)"""
    )
