"""Одноразово: залишки й вартість «Запасів» як у 1С (рішення користувача 2026-11-25).

1. `commission_assets` — «Ввод в эксплуатацию ОС» 1С, що списував товари зі складу, як «Прийняття до обліку майна»
   (вид «Із запасів»): рух «Запасів» (видаток товару за вартістю партій 1С), «Стан майна», параметри амортизації й
   управлінські проводки. Бухоблік цих документів уже перенесено з проводок 1С (Ledger Operation), тож документ
   проводок не пише. Документи 1С без списання партій (товар не зі складу) не переносяться.

   bench --site <site> execute hivefirm.migration.utp.stock_fifo.commission_assets --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

2. `rewrite_costs` — сума списання кожного видатку «Запасів» до `until` (перший день першого незакритого місяця) за
   FIFO партій по складах з доставкою — тим самим алгоритмом, що крок «Собівартість» закриття місяця
   (finance/month_closing/step_cost.py). Оцінки, записані при перенесенні, розходилися з 1С (KRUMIX 1200 кг: 131 592 грн
   проти 7 380 у 1С). Пише лише `amount` рядків регістру (документи не перепроводяться: бухоблік і собівартість
   продажів уже взято з 1С); сторона надходження переміщення отримує вартість переміщених шарів. Повторний запуск дає
   той самий результат. Місяць `until` і пізніші виправляє закриття місяця (воно ж коригує собівартість продажів).

   bench --site <site> execute hivefirm.migration.utp.stock_fifo.rewrite_costs --kwargs "{'organization': '000000001', 'until': '2026-11-01', 'dry': 1}"
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import add_days, get_first_day, getdate

from hivefirm.migration.utp.base import Context, date, time
from hivefirm.migration.utp.documents import business_line, default_department, doc_name

ONEC_TYPE = "Документ.ВводВЭксплуатациюОС"
DOCTYPE = "Asset Acquisition"
METHODS = {"_100": "once_100", "_50_50": "once_50_50", "Прямолинейный": "straight_line", "Линейный": "straight_line"}


def _batches(ctx):
    """{registrar ref: [qty, cost]} of the write-offs of «ПартииТоваровНаСкладах» by the commissioning documents."""
    found = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for r in ctx.pkg.records("РегистрНакопления.ПартииТоваровНаСкладах"):
        reg = r.get("Регистратор") or {}
        if reg.get("type") != ONEC_TYPE or not r.get("Активность", True):
            continue
        found[reg["ref"]][0] += Decimal(str(r.get("Количество") or 0))
        found[reg["ref"]][1] += Decimal(str(r.get("Стоимость") or 0))
    return found


def commission_assets(path="/home/frappe/utp-dump", dry=True):
    from hivefirm.ledger.postings import engine

    ctx = Context(path)
    frappe.flags.in_migration_utp = True
    batches = _batches(ctx)
    own = engine.ledger_entries
    # the ledger of the commissioning came from the entries of 1С: the document writes no entries of its own
    engine.ledger_entries = lambda doc: [] if doc.doctype == DOCTYPE else own(doc)
    depreciation = frappe.db.get_value("Income Expense Item", {"predefined_id": "depreciation"}, "name")
    done, skipped, total = [], [], Decimal(0)
    try:
        for r in ctx.pkg.records(ONEC_TYPE):
            src = {"type": ONEC_TYPE, "ref": r["Ссылка"]["ref"]}
            label = f"{r.get('Номер')} {r.get('Дата')}"
            if not r.get("Проведен") or r.get("ПометкаУдаления"):
                continue
            if r["Ссылка"]["ref"] not in batches:
                skipped.append(f"{label}: без списання партій")
                continue
            existing = ctx.map.get(src, DOCTYPE)
            if existing and frappe.db.exists(DOCTYPE, existing):
                done.append(existing)
                continue
            qty, cost = batches[r["Ссылка"]["ref"]]
            item = ctx.ref(r.get("Номенклатура"), "Item")
            assets = [ctx.ref(row.get("ОсновноеСредство"), "Fixed Asset") for row in r.get("ОС") or []]
            warehouse = ctx.ref(r.get("Склад"), "Business Unit")
            if not (item and warehouse and assets and all(assets)):
                skipped.append(f"{label}: не перенесено номенклатуру, склад або ОЗ")
                continue
            organization = ctx.ref(r.get("Организация"), "Organization")
            per_asset = cost / len(assets)
            rows = []
            for index, asset in enumerate(assets):
                part = cost - per_asset * (len(assets) - 1) if index == len(assets) - 1 else per_asset
                method = frappe.db.get_value("Fixed Asset", asset, "depreciation_method") or \
                    METHODS.get((r.get("СпособНачисленияАмортизацииБУ") or {}).get("value"), "straight_line")
                rows.append({
                    "asset": asset, "item": item, "uom": frappe.db.get_value("Item", item, "stock_uom"),
                    "qty": float(qty) / len(assets), "cost": float(round(part, 2)), "commissioning_date": date(r["Дата"]),
                    "depreciation_method": method,
                    "useful_life_months": int(r.get("СрокПолезногоИспользованияБУ") or 0) or None,
                    "income_expense_item": depreciation, "business_line": business_line(ctx),
                })
            doc = frappe.get_doc({
                "doctype": DOCTYPE, "posting_date": date(r["Дата"]), "posting_time": time(r["Дата"]),
                "operation_kind": "from_inventory", "organization": organization,
                "department": ctx.ref(r.get("Подразделение"), "Business Unit") or default_department(ctx),
                "warehouse": warehouse, "comment": f"З 1С: Ввод в эксплуатацию ОС {r.get('Номер')}", "assets": rows,
            })
            frappe.db.savepoint("utp_asset")
            try:
                # the catalog of 1С brought the state «В експлуатації»: the acceptance needs «Не прийнято до обліку»
                for asset in assets:
                    frappe.db.set_value("Fixed Asset", asset, "asset_state", "not_accepted", update_modified=False)
                doc.flags.ignore_permissions = True
                name = doc_name(r)
                if frappe.db.exists(DOCTYPE, name):
                    from hivefirm.migration.utp.base import unique_name

                    name = unique_name(DOCTYPE, name)
                doc.insert(set_name=name)
                doc.submit()
                ctx.map.set(src, DOCTYPE, doc.name)
                done.append(doc.name)
                total += cost
            except Exception as e:
                frappe.db.rollback(save_point="utp_asset")
                ctx.log("asset", label, e)
    finally:
        engine.ledger_entries = own
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    result = {"posted": len(done), "cost": float(total), "skipped": skipped, "errors": ctx.errors, "dry": bool(dry)}
    print(result)
    return result


def rewrite_costs(organization, until, dry=True):
    """FIFO by warehouse over all the movements before `until`; writes the final amounts of the expenses."""
    from hivefirm.finance.month_closing import step_cost

    until = getdate(get_first_day(until))
    # the «month» of the replay is the last one before `until`: all the movements before `until`, the landed costs up to it
    doc = frappe._dict(organization=organization, period_month=until, cost_method="fifo")
    landed = step_cost._landed_per_unit(frappe._dict(organization=organization, period_month=add_days(until, -1)))
    rows = step_cost._month_rows(doc, transfers=True, before=True)
    layers = defaultdict(list)
    costs, _layer_rows, _shortages = step_cost._replay(doc, layers, rows, True, {}, landed)
    changed, delta, by_month = 0, Decimal(0), defaultdict(Decimal)
    for row, amount in costs:
        difference = step_cost._delta(row, amount)
        if abs(difference) < Decimal("0.005"):
            continue
        new = float(amount) if Decimal(str(row["qty"])) > 0 else -float(amount)
        changed += 1
        delta += difference
        by_month[str(row["posting_date"])[:7]] += difference
        if not dry:
            frappe.db.set_value("Stock", row["name"], "amount", new, update_modified=False)
    if not dry:
        from frappe.beeone.registers.totals import rebuild_totals

        rebuild_totals(frappe.get_doc("Register", "Stock"))
        frappe.db.commit()
    value = frappe.db.sql(
        "select sum(amount) from `tabStock` where organization = %s and posting_date < %s", (organization, until)
    )[0][0]
    layers_value = sum(layer[4] for queue in layers.values() for layer in queue)
    result = {
        "rows": len(costs), "changed": changed, "stock_value_change": float(delta), "dry": bool(dry),
        "stock_value_after": float(value or 0) + (float(delta) if dry else 0), "fifo_layers_value": float(layers_value),
        "by_month": {month: float(amount) for month, amount in sorted(by_month.items())},
    }
    print(result)
    return result
