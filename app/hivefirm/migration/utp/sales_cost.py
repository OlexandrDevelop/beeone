"""Одноразово: собівартість продажів з 1С у регістр продажів HiveFirm (рішення користувача 2026-11-23).

bench --site <site> execute hivefirm.migration.utp.sales_cost.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

1С (УТП) списувала партії при проведенні реалізації і писала собівартість у регістр «ПродажиСебестоимость»
(реєстратори — Реалізація товарів і послуг, Повернення від покупця; ресурс «Стоимость» — без ПДВ). HiveFirm
пише собівартість у регістр продажів (`Sales Register.cost`), а перенесення залишило її нульовою. Команда бере
собівартість 1С за документом і номенклатурою й розподіляє на рядки регістру HiveFirm того ж документа й
номенклатури пропорційно кількості (зі знаком; остання частка поглинає округлення). Пише лише `cost` прямим
оновленням рядків регістру (документи не перепроводяться). Повторний запуск дає той самий результат. `dry` лише
рахує й порівнює підсумки за місяцями.
"""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import frappe

from hivefirm.migration.utp.base import Context

SOURCES = {
    "Документ.РеализацияТоваровУслуг": "Sales Shipment",
    "Документ.ВозвратТоваровОтПокупателя": "Customer Return",
}
CENT = Decimal("0.01")


def _dec(v):
    return Decimal(str(v or 0))


def run(path="/home/frappe/utp-dump", dry=True, commit_every=500):
    ctx = Context(path)
    cost_1c = defaultdict(lambda: [Decimal(0), Decimal(0)])  # (doctype, name, item) -> [qty, cost]
    unmapped = 0
    for r in ctx.pkg.records("РегистрНакопления.ПродажиСебестоимость"):
        if not r.get("Активность", True):
            continue
        reg = r.get("Регистратор") or {}
        doctype = SOURCES.get(reg.get("type"))
        name = doctype and ctx.ref(reg, doctype)
        item = ctx.ref(r.get("Номенклатура"), "Item")
        if not (name and item):
            unmapped += 1
            continue
        acc = cost_1c[(doctype, name, item)]
        acc[0] += _dec(r.get("Количество"))
        acc[1] += _dec(r.get("Стоимость"))

    rows = defaultdict(list)
    for row in frappe.db.sql(
        """select name, registrar_type, registrar, item, qty, cost, posting_date from `tabSales Register`
        where registrar_type in %(types)s order by registrar, item, line_no, name""",
        {"types": tuple(SOURCES.values())},
        as_dict=True,
    ):
        rows[(row.registrar_type, row.registrar, row.item)].append(row)

    updates, months_1c, months_new, no_rows = [], defaultdict(Decimal), defaultdict(Decimal), 0
    for key, (qty_1c, cost) in cost_1c.items():
        target = rows.get(key)
        if not target:
            no_rows += 1
            continue
        month = str(target[0].posting_date)[:7]
        months_1c[month] += cost
        total_qty = sum(_dec(r.qty) for r in target)
        rest = cost
        for i, r in enumerate(target):
            if i == len(target) - 1:
                value = rest
            elif total_qty:
                value = (cost * _dec(r.qty) / total_qty).quantize(CENT, rounding=ROUND_HALF_UP)
            else:
                value = (cost / len(target)).quantize(CENT, rounding=ROUND_HALF_UP)
            rest -= value
            months_new[month] += value
            if _dec(r.cost) != value:
                updates.append((r.name, value))

    if not dry:
        for i, (name, value) in enumerate(updates, 1):
            frappe.db.sql("update `tabSales Register` set cost = %s where name = %s", (value, name))
            if i % commit_every == 0:
                frappe.db.commit()
        frappe.db.commit()
    summary = {
        "pairs_1c": len(cost_1c),
        "rows_to_update" if dry else "rows_updated": len(updates),
        "pairs_without_rows": no_rows,
        "unmapped_1c_rows": unmapped,
        "by_month_1c": {m: str(v) for m, v in sorted(months_1c.items())[-6:]},
        "by_month_hivefirm": {m: str(v) for m, v in sorted(months_new.items())[-6:]},
    }
    print(summary, flush=True)
    return summary
