# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined accounts of the management chart (docs/фінанси/управлінський-план-рахунків.md, table «Рахунки»)."""

import frappe

DYNAMIC = None  # the settlement document: a dynamic subconto

# code, title, parent, type (None for a group), quantity, currency, off_balance, subconto
ACCOUNTS = [
    ("00", "Допоміжний рахунок", None, "active_passive", 0, 0, 0, []),
    ("10", "Грошові кошти", None, None, 0, 0, 0, []),
    ("10.1", "Каса", "10", "active", 0, 1, 0, ["Cash Box"]),
    ("10.2", "Банківські рахунки", "10", "active", 0, 1, 0, ["Bank Account"]),
    ("10.3", "Гроші в дорозі", "10", "active", 0, 1, 0, ["Acquiring Terminal"]),
    ("20", "Запаси", None, None, 0, 0, 0, []),
    ("20.1", "Запаси на складах", "20", "active", 1, 0, 0, ["Business Unit", "Item", "Item Batch"]),
    ("20.2", "Незавершене виробництво", "20", "active", 0, 0, 0, []),
    ("30", "Розрахунки з покупцями", None, None, 0, 0, 0, []),
    ("30.1", "Борг покупців", "30", "active", 0, 1, 0, ["Counterparty", "Counterparty Contract", DYNAMIC]),
    ("30.2", "Аванси від покупців", "30", "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract", DYNAMIC]),
    ("31", "Розрахунки з постачальниками", None, None, 0, 0, 0, []),
    ("31.1", "Борг постачальникам", "31", "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract", DYNAMIC]),
    ("31.2", "Аванси постачальникам", "31", "active", 0, 1, 0, ["Counterparty", "Counterparty Contract", DYNAMIC]),
    ("32", "Розрахунки з підзвітними особами", None, "active_passive", 0, 1, 0, ["Employee", DYNAMIC]),
    ("33", "Розрахунки з персоналом", None, "passive", 0, 0, 0, ["Employee"]),
    ("34", "Розрахунки з бюджетом", None, "active_passive", 0, 0, 0, ["Tax Kind"]),
    ("36", "Кредити та позики", None, "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract"]),
    ("40", "Необоротні активи", None, "active", 1, 0, 0, ["Fixed Asset"]),
    ("41", "Знос необоротних активів", None, "passive", 0, 0, 0, ["Fixed Asset"]),
    ("45", "Капітальні інвестиції", None, "active", 0, 0, 0, []),
    ("50", "Капітал", None, None, 0, 0, 0, []),
    ("50.1", "Власний капітал", "50", "passive", 0, 0, 0, []),
    ("50.2", "Нерозподілений прибуток", "50", "active_passive", 0, 0, 0, []),
    ("60", "Доходи", None, "result", 0, 0, 0, ["Income Expense Item", "Business Line"]),
    ("70", "Витрати", None, "result", 0, 0, 0, ["Income Expense Item", "Business Line", "Business Unit"]),
    ("80", "Фінансовий результат", None, "result", 0, 0, 0, ["Business Line"]),
    ("90", "Позабалансові", None, None, 0, 0, 1, []),
    ("90.1", "Запаси, прийняті на комісію", "90", "active", 1, 0, 1, ["Counterparty", "Item"]),
    ("90.2", "Списана дебіторська заборгованість", "90", "active", 0, 0, 1, ["Counterparty"]),
]


def _subconto_rows(subconto) -> list[dict]:
    return [
        {"reference_doctype": dt, "is_dynamic": int(dt is None), "turnover_only": 0}
        for dt in subconto
        if dt is None or frappe.db.exists("DocType", dt)
    ]


def fill_missing_subconto(name, subconto) -> bool:
    """An existing account of the code with no subconto at all gets the predefined ones (an account made before the chart,
    e.g. by the 1С migration, could not take the item and the business line of an entry). Returns True when filled."""
    if not subconto or frappe.db.exists("Management Account Subconto", {"parent": name, "parenttype": "Management Account"}):
        return False
    doc = frappe.get_doc("Management Account", name)
    doc.set("subconto", _subconto_rows(subconto))
    doc.flags.ignore_permissions = True
    doc.save()
    return True


def ensure_management_accounts():
    """Create the missing predefined accounts; existing ones (by code) are left as they are, except that an account with no
    subconto gets the predefined subconto. Idempotent."""
    if not frappe.db.table_exists("Management Account"):
        return
    for code, title, parent, kind, qty, cur, off, subconto in ACCOUNTS:
        existing = frappe.db.get_value("Management Account", {"code": code}, "name")
        if existing:
            fill_missing_subconto(existing, subconto)
            continue
        doc = frappe.get_doc({
            "doctype": "Management Account", "code": code, "title": title, "is_group": int(kind is None),
            "parent_account": parent, "account_type": kind or "active_passive", "quantity_accounting": qty,
            "currency_accounting": cur, "off_balance": off, "predefined_id": "acc_" + code.replace(".", "_"),
            "subconto": _subconto_rows(subconto),
        })
        doc.flags.ignore_permissions = True
        doc.insert()
