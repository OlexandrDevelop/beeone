"""Одноразово: реквізити робочого місця працівника складу з 1С (доопрацювання УТП користувача, 2026-11-23).

bench --site <site> execute beeone_app.migration.utp.storekeeper.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

Переносить у вже завантажені документи (без перепроведення, `db.set_value` без зміни `modified`):
- Реалізація: «Отгрузил» → `shipped`, «КомментарийКладовщика» → `storekeeper_comment`, «МестоСоставленияДокумента»,
  «АдресПогрузки», «АдресРазгрузки» → `place_of_composition`, `loading_address`, `unloading_address` (Sales Shipment);
- Замовлення покупця: «КомментарийДляСклада» → `warehouse_comment`, «Оплата» (Оплата / БезОплати) → `payment_kind`,
  час «ДатаОтгрузки» → `shipment_time` (Customer Order);
- Надходження: «СтатусПТУ» → `receipt_status` (Purchase Receipt);
- предвизначений список «СкладиМестоКладовщика» → «Склади місця комірника» в налаштуваннях HiveFirm.
Повторний запуск нічого не змінює. `dry` лише рахує.
"""

import frappe

from beeone_app.migration.utp.base import Context, text
from beeone_app.migration.utp.package import empty, enum

PAYMENT = {"Оплата": "with_payment", "БезОплати": "without_payment"}
STATUS = {
    "Прийнятий": "goods_accepted",
    "ПрийнятийЗУточненням": "goods_accepted_with_clarification",
    "НеПрийнятий": "goods_not_accepted",
}


def _set(stats, doctype, name, values, dry):
    current = frappe.db.get_value(doctype, name, list(values), as_dict=True)
    if current is None:
        stats["missing"] = stats.get("missing", 0) + 1
        return
    changed = {k: v for k, v in values.items() if str(current.get(k) or "") != str(v or "")}
    if not changed:
        return
    stats[doctype] = stats.get(doctype, 0) + 1
    if not dry:
        frappe.db.set_value(doctype, name, changed, update_modified=False)


def run(path="/home/frappe/utp-dump", dry=True):
    ctx = Context(path)
    stats = {}

    for r in ctx.pkg.records("Документ.РеализацияТоваровУслуг"):
        values = {}
        if r.get("Отгрузил"):
            values["shipped"] = 1
        if text(r.get("КомментарийКладовщика")):
            values["storekeeper_comment"] = text(r.get("КомментарийКладовщика"))
        # реквізити ТТН 2026: місце складання, адреси навантаження й розвантаження
        for source, field in (("МестоСоставленияДокумента", "place_of_composition"), ("АдресПогрузки", "loading_address"),
                              ("АдресРазгрузки", "unloading_address")):
            if text(r.get(source)):
                values[field] = text(r.get(source))
        name = values and ctx.ref(r["Ссылка"], "Sales Shipment")
        if name:
            _set(stats, "Sales Shipment", name, values, dry)

    for r in ctx.pkg.records("Документ.ЗаказПокупателя"):
        values = {}
        if text(r.get("КомментарийДляСклада")):
            values["warehouse_comment"] = text(r.get("КомментарийДляСклада"))
        payment = PAYMENT.get(enum(r.get("Оплата")) or "")
        if payment:
            values["payment_kind"] = payment
        shipment = r.get("ДатаОтгрузки") or ""
        if shipment and not shipment.startswith("0001") and shipment[11:19] not in ("", "00:00:00"):
            values["shipment_time"] = shipment[11:19]
        name = values and ctx.ref(r["Ссылка"], "Customer Order")
        if name:
            _set(stats, "Customer Order", name, values, dry)

    for r in ctx.pkg.records("Документ.ПоступлениеТоваровУслуг"):
        status = STATUS.get(enum(r.get("СтатусПТУ")) or "")
        name = status and ctx.ref(r["Ссылка"], "Purchase Receipt")
        if name:
            _set(stats, "Purchase Receipt", name, {"receipt_status": status}, dry)

    warehouses = []
    for r in ctx.pkg.records("Справочник.ПредопределенныеЭлементы"):
        if r.get("Код") != "СкладиМестоКладовщика":
            continue
        for row in r.get("СписокЭлементов") or []:
            item = row.get("ЭлементСписка")
            unit = None if empty(item) else ctx.ref(item, "Business Unit")
            if unit and unit not in warehouses:
                warehouses.append(unit)
    settings = frappe.get_single("BeeOne Settings")
    have = [row.warehouse for row in settings.get("storekeeper_warehouses") or []]
    if warehouses and have != warehouses:
        stats["storekeeper_warehouses"] = warehouses
        if not dry:
            settings.set("storekeeper_warehouses", [{"warehouse": w} for w in warehouses])
            settings.flags.ignore_mandatory = True
            settings.save(ignore_permissions=True)
    if not dry:
        frappe.db.commit()
    print(f"storekeeper fields {'to set' if dry else 'set'}: {stats}; errors: {ctx.errors[:5]}", flush=True)
    return stats
