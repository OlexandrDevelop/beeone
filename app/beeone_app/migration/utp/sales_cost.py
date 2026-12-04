"""Одноразово: собівартість продажів з 1С у регістр продажів HiveFirm (рішення користувача 2026-11-23).

bench --site <site> execute beeone_app.migration.utp.sales_cost.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

1С (УТП) списувала партії при проведенні реалізації і писала собівартість у регістр «ПродажиСебестоимость»
(реєстратори — Реалізація товарів і послуг, Повернення від покупця; ресурс «Стоимость» — без ПДВ). HiveFirm
пише собівартість у регістр продажів (`Sales Register.cost`), а перенесення залишило її нульовою. Команда бере
собівартість 1С за документом і номенклатурою й розподіляє на рядки регістру HiveFirm того ж документа й
номенклатури пропорційно кількості (зі знаком; остання частка поглинає округлення). Пише лише `cost` прямим
оновленням рядків регістру (документи не перепроводяться). Повторний запуск дає той самий результат. `dry` лише
рахує й порівнює підсумки за місяцями.

`run_income_expense` (T-2542) — та сама собівартість 1С у регістр «Доходи і витрати» (стаття «Собівартість реалізації»,
П&L): видаткова накладна з 1С мала лише рядки виручки, бо собівартість у HiveFirm пише проведення, а перенесення не
проводило документи. Для кожного рядка накладної з ненульовою `Sales Register.cost` пише рядок витрат з вимірами рядка
виручки того ж рядка документа. Записи попереднього запуску (стаття собівартості, реєстратор — перенесена накладна)
спершу видаляються, тож повторний запуск дає той самий результат; після запису перераховуються підсумки регістрів.
"""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.migration.utp.base import Context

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
        "by_month_beeone_app": {m: str(v) for m, v in sorted(months_new.items())[-6:]},
    }
    print(summary, flush=True)
    return summary


def _rebuild_totals(*registers):
    from frappe.beeone.registers.totals import rebuild_totals

    for register in registers:
        rebuild_totals(frappe.get_doc("Register", register))


def run_income_expense(dry=True):
    """Собівартість перенесених видаткових накладних (`Sales Register.cost`) → «Доходи і витрати» (див. опис модуля)."""
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_goods"})
    migrated = """select docname from utp_map where doctype = 'Sales Shipment'"""
    costs = frappe.db.sql(
        f"""select sr.registrar, sr.line_no, sum(sr.cost) as cost from `tabSales Register` sr
        where sr.registrar_type = 'Sales Shipment' and sr.registrar in ({migrated})
        group by sr.registrar, sr.line_no having sum(sr.cost) <> 0""",
        as_dict=True,
    )
    income = {}
    for row in frappe.db.sql(
        f"""select * from `tabIncome Expense` where registrar_type = 'Sales Shipment' and registrar in ({migrated})
        and income_expense_item != %(item)s order by registrar, line_no, name""",
        {"item": item},
        as_dict=True,
    ):
        income.setdefault((row.registrar, row.line_no), row)
    rows, without_income, months = [], 0, defaultdict(Decimal)
    for cost in costs:
        source = income.get((cost.registrar, cost.line_no))
        if not source:
            without_income += 1
            continue
        months[str(source.posting_date)[:7]] += _dec(cost.cost)
        rows.append((source, cost.cost))
    if not dry:
        frappe.db.sql(
            f"""delete from `tabIncome Expense` where registrar_type = 'Sales Shipment' and income_expense_item = %(item)s
            and registrar in ({migrated})""",
            {"item": item},
        )
        now = frappe.utils.now()
        for i, (source, cost) in enumerate(rows, 1):
            frappe.db.sql(
                """insert into `tabIncome Expense` (name, creation, modified, modified_by, owner, docstatus, idx, organization,
                department, business_line, income_expense_item, order_type, "order", income, expense, registrar_type,
                registrar, line_no, posting_date, posting_time, direction)
                values (%s, %s, %s, 'Administrator', 'Administrator', 0, %s, %s, %s, %s, %s, %s, %s, 0, %s, 'Sales Shipment',
                %s, %s, %s, %s, 'expense')""",
                (frappe.generate_hash(length=10), now, now, 1000 + (source.line_no or 0), source.organization,
                 source.department, source.business_line, item, source.order_type, source.get("order"), cost,
                 source.registrar, source.line_no, source.posting_date, source.posting_time),
            )
            if i % 2000 == 0:
                frappe.db.commit()
        _rebuild_totals("Income Expense", "Sales Register")
        frappe.db.commit()
    summary = {
        "rows_to_write" if dry else "rows_written": len(rows),
        "lines_without_income_row": without_income,
        "by_month": {m: str(v) for m, v in sorted(months.items())[-6:]},
    }
    print(summary, flush=True)
    return summary
