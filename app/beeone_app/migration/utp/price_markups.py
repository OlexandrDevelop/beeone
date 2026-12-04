"""Одноразово: ціноутворення 1С (доопрацювання «ТТВ», рішення користувача 2026-11-24) → види цін HiveFirm.

bench --site <site> execute beeone_app.migration.utp.price_markups.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

У 1С ціна виду = остання ціна закупівлі товару × (1 + націнка / 100); націнка — з РС «ПроцентНаценкиПоПапкамНоменклатуры»
(товар → його папка → вища папка…). Кожен вид цін 1С, що має рядки в цьому регістрі, стає в HiveFirm динамічним з базою
«Остання ціна закупівлі», а рядки регістра — його таблицею «Націнки за групами номенклатури». Повторний запуск
переписує таблицю тим самим вмістом.
"""

import frappe

from beeone_app.migration.utp.base import Context

ROUNDING = {"Окр0_01": "step_0_01", "Окр0_05": "step_0_05", "Окр0_1": "step_0_10", "Окр0_5": "step_0_50", "Окр1": "step_1",
            "Окр5": "step_5", "Окр10": "step_10", "Окр50": "step_50", "Окр100": "step_100"}


def run(path="/home/frappe/utp-dump", dry=True):
    ctx = Context(path)
    types = {r["Ссылка"]["ref"]: r for r in ctx.pkg.all("Справочник.ТипыЦенНоменклатуры")}
    rows, missing = {}, 0
    for r in ctx.pkg.records("РегистрСведений.ПроцентНаценкиПоПапкамНоменклатуры"):
        price_type = ctx.ref(r.get("ТипЦены"), "Price Type")
        item = ctx.ref(r.get("Номенклатура"), "Item")
        if not (price_type and item):
            missing += 1
            continue
        rows.setdefault(price_type, []).append({"item": item, "markup_percent": float(r.get("ПроцентНаценки") or 0)})
    done = []
    for ref, t in types.items():
        name = ctx.ref({"type": "Справочник.ТипыЦенНоменклатуры", "ref": ref}, "Price Type")
        if not name or name not in rows:
            continue
        doc = frappe.get_doc("Price Type", name)
        doc.is_dynamic = 1
        doc.base_source = "last_purchase"
        doc.base_price_type = None
        doc.markup_percent = 0
        doc.rounding_method = ROUNDING.get((t.get("ПорядокОкругления") or {}).get("value") if isinstance(t.get("ПорядокОкругления"), dict)
                                           else t.get("ПорядокОкругления"), doc.rounding_method or "step_0_01")
        doc.round_up = int(bool(t.get("ОкруглятьВБольшуюСторону")))
        doc.amount_includes_vat = int(bool(t.get("ЦенаВключаетНДС", True)))
        doc.set("group_markups", sorted(rows[name], key=lambda x: x["item"]))
        done.append((doc.title, len(rows[name])))
        if not dry:
            doc.flags.ignore_permissions = True
            doc.save()
    if not dry:
        frappe.db.commit()
    print({"price_types": done, "unmapped_rows": missing, "dry": bool(dry)}, flush=True)
    return done
