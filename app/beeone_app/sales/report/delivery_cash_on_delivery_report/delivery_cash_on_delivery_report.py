# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Report «Післяплата службам доставки» (docs/доставка/гроші-і-проводки.md): the cash on delivery that the services hold, by waybills.

Variants: «Післяплата» (all), «Борг НП», «Прострочені перекази», «Відправлення для акта НП» (the waybills paid by the sender with the cost to be
checked against the act, and the sum for the document «Прибуткова накладна (послуги)»).
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery.settlement import debt_of

EXPECTED_STATES = (k.CREATED, k.IN_TRANSIT, k.ARRIVED)


def _working_days_between(start, end):
    days, day = 0, getdate(start)
    end = getdate(end)
    while day < end:
        day = add_days(day, 1)
        if day.weekday() < 5:
            days += 1
    return days


def columns():
    return [
        {"fieldname": "number", "label": _("Номер НП"), "fieldtype": "Data", "width": 140},
        {"fieldname": "waybill", "label": _("Експрес-накладна"), "fieldtype": "Link", "options": k.WAYBILL, "width": 150},
        {"fieldname": "posting_date", "label": _("Дата"), "fieldtype": "Date", "width": 95},
        {"fieldname": "state", "label": _("Стан"), "fieldtype": "Data", "width": 100},
        {"fieldname": "counterparty", "label": _("Контрагент"), "fieldtype": "Link", "options": "Counterparty", "width": 160},
        {"fieldname": "base_name", "label": _("Основа"), "fieldtype": "Data", "width": 140},
        {"fieldname": "received_at", "label": _("Дата отримання"), "fieldtype": "Datetime", "width": 130},
        {"fieldname": "cod_amount", "label": _("Післяплата"), "fieldtype": "Currency", "width": 110},
        {"fieldname": "transferred", "label": _("Переказано"), "fieldtype": "Currency", "width": 110},
        {"fieldname": "commission", "label": _("Комісія"), "fieldtype": "Currency", "width": 90},
        {"fieldname": "debt", "label": _("Борг НП"), "fieldtype": "Currency", "width": 110},
        {"fieldname": "transfer_date", "label": _("Дата переказу"), "fieldtype": "Date", "width": 100},
        {"fieldname": "overdue_days", "label": _("Днів прострочення"), "fieldtype": "Int", "width": 90},
        {"fieldname": "bank_receipt", "label": _("Надходження"), "fieldtype": "Link", "options": "Bank Receipt", "width": 130},
        {"fieldname": "cost", "label": _("Вартість доставки"), "fieldtype": "Currency", "width": 110},
    ]


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Не заповнено поле „Організація“"), frappe.MandatoryError)
    conditions = ["w.organization = %(organization)s", "w.docstatus < 2", "w.state != 'cancelled'"]
    values = {"organization": filters.organization}
    for field in ("provider", "counterparty"):
        if filters.get(field):
            conditions.append(f"w.{field} = %({field})s")
            values[field] = filters[field]
    variant = filters.get("variant") or "cod"
    if variant == "act_shipments":
        conditions.append("(w.payer = 'sender' or w.state in ('refused', 'returned'))")
    else:
        conditions.append("w.cod_enabled = 1")
    if filters.date_from:
        conditions.append("coalesce(w.received_at, w.creation) >= %(date_from)s")
        values["date_from"] = filters.date_from
    if filters.date_to:
        conditions.append("coalesce(w.received_at, w.creation) <= %(date_to_end)s")
        values["date_to_end"] = f"{filters.date_to} 23:59:59"
    rows = frappe.db.sql(
        f"""select w.name, w.number, w.posting_date, w.state, w.counterparty, w.base_doctype, w.base_name, w.received_at, w.cod_amount, w.transferred_amount,
        w.withheld_commission, w.transfer_date, w.bank_receipt, w.actual_cost, w.estimated_cost, w.setting, w.cod_enabled, w.docstatus
        from `tabExpress Waybill` w where {' and '.join(conditions)} order by w.posting_date, w.name""", values, as_dict=True)
    data, totals = [], {"expected": 0.0, "debt": 0.0, "overdue": 0.0, "commission": 0.0, "cost": 0.0}
    today = nowdate()
    for r in rows:
        debt = debt_of(r.name) if r.docstatus == 1 else 0.0
        days_limit = frappe.db.get_value(k.SETTING, r.setting, "transfer_days") or 5
        overdue = 0
        if r.state == k.RECEIVED and debt > 0 and r.received_at:
            late = _working_days_between(r.received_at, today) - int(days_limit)
            overdue = max(late, 0)
        if r.state == k.RECEIVED and not r.transfer_date and not debt and r.cod_enabled and r.docstatus == 0:
            debt = flt(r.cod_amount)  # received, not posted yet: the service owes it
        state_key = ("expected" if r.state in EXPECTED_STATES else "closed" if flt(r.transferred_amount) else "overdue" if overdue else "debt")
        wanted = filters.get("transfer_state") or "all"
        if wanted != "all" and wanted != state_key and not (wanted == "debt" and state_key == "overdue"):
            continue
        if variant == "debt" and debt <= 0:
            continue
        if variant == "overdue_transfers" and not overdue:
            continue
        cost = flt(r.actual_cost) or flt(r.estimated_cost)
        data.append({"number": r.number, "waybill": r.name, "posting_date": r.posting_date, "state": _(frappe.unscrub(r.state)), "counterparty": r.counterparty,
                     "base_name": r.base_name, "received_at": r.received_at, "cod_amount": flt(r.cod_amount), "transferred": flt(r.transferred_amount),
                     "commission": flt(r.withheld_commission), "debt": debt, "transfer_date": r.transfer_date, "overdue_days": overdue,
                     "bank_receipt": r.bank_receipt, "cost": cost})
        totals["expected"] += flt(r.cod_amount) if state_key == "expected" else 0
        totals["debt"] += debt
        totals["overdue"] += debt if overdue else 0
        totals["commission"] += flt(r.withheld_commission)
        totals["cost"] += cost
    summary = [
        {"label": _("Очікується отримання"), "value": round(totals["expected"], 2), "datatype": "Currency"},
        {"label": _("Борг НП"), "value": round(totals["debt"], 2), "datatype": "Currency", "indicator": "Red" if totals["overdue"] else "Blue"},
        {"label": _("Прострочено"), "value": round(totals["overdue"], 2), "datatype": "Currency", "indicator": "Red"},
        {"label": _("Комісії"), "value": round(totals["commission"], 2), "datatype": "Currency"},
    ]
    if variant == "act_shipments":
        summary.append({"label": _("Вартість для акта НП"), "value": round(totals["cost"], 2), "datatype": "Currency"})
    return columns(), data, None, None, summary


@frappe.whitelist()
def create_purchase_receipt_draft(organization, provider, waybills):
    """«Створити надходження послуг»: a draft «Прибуткова накладна» (послуги, ТЧ «Витрати») for the cost of the waybills whose
    sender pays — the supplier is the service, the row has the item of expenses of the setting (ЕН-4: Д 93 К 631). The accountant
    checks it against the act of the service and posts it; the act wins (docs «Вартість доставки», М5)."""
    from beeone_app.company.settings import get_setting

    frappe.only_for(("Бухгалтер-обліковець", "Керівник", "Адміністратор"))
    names = frappe.parse_json(waybills) if isinstance(waybills, str) else waybills
    rows = frappe.get_all(k.WAYBILL, filters={"name": ["in", names], "organization": organization, "provider": provider},
                          fields=["number", "actual_cost", "estimated_cost", "setting"])
    if not rows:
        frappe.throw(_("Немає ЕН для акта"))
    counterparty = frappe.db.get_value(k.PROVIDER, provider, "counterparty")
    setting = frappe.get_doc(k.SETTING, rows[0].setting)
    if not counterparty:
        frappe.throw(_("У служби доставки не вказано контрагента — післяплату неможливо облікувати"))
    if not setting.delivery_expense_item:
        frappe.throw(_("У налаштуванні служби доставки не вказано статтю {0}").format("«Стаття витрат: доставка»"))
    service = frappe.db.get_value("Item", {"item_type": "service"}, "name")
    if not service:
        frappe.throw(_("Немає номенклатури-послуги для рядка витрат"))
    vat_rate = get_setting("default_vat_rate") or frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 20})
    rate = flt(frappe.db.get_value("VAT Rate", vat_rate, "rate"))
    total = round(sum(flt(r.actual_cost) or flt(r.estimated_cost) for r in rows), 2)
    net = round(total / (1 + rate / 100), 2)
    doc = frappe.get_doc({
        "doctype": "Purchase Receipt", "operation_kind": "from_supplier", "organization": organization, "counterparty": counterparty,
        "contract": setting.contract, "posting_date": nowdate(), "posting_time": frappe.utils.nowtime(), "supplier_number": "АКТ-НП",
        "supplier_date": nowdate(), "warehouse": get_setting("default_warehouse"), "department": get_setting("default_department"),
        "currency": get_setting("accounting_currency"), "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable",
        "comment": _("ЕН: {0}").format(", ".join(r.number for r in rows if r.number)),
        "expenses": [{"expense_item": service, "income_expense_item": setting.delivery_expense_item, "qty": 1, "price": net, "amount": net,
                      "vat_rate": vat_rate, "vat_amount": round(total - net, 2), "total": total}],
    })
    doc.insert(ignore_permissions=True)
    return {"document": doc.name, "amount": total}
