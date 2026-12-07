# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Продажі як у 1С: «Видаткова накладна» (РеализацияТоваровУслуг, макет «Накладная», процедура `ПечатьДокумента`)."""

import frappe
from frappe.utils import flt

from beeone_app.onec_forms import common as c

NAKLADNA = "realizatsiia_nakladna.mxl"


def vat_counted(doc, table="inventory"):
    """1С `УчитыватьНДС`: документ рахує ПДВ — оподатковуваний і в рядках є ПДВ (документи неплатника ПДВ і операції
    без ПДВ друкуються без колонок і рядків ПДВ, як у 1С)."""
    if doc.get("vat_taxation") and doc.vat_taxation != "taxable":
        return False
    return any(flt(r.get("vat_amount")) for r in doc.get(table) or [])


def _uom_title(row):
    from beeone_app.inventory.storekeeper_prints import _uom_title

    return _uom_title(row)


def _item_title(item):
    return (frappe.db.get_value("Item", item, "full_name") or frappe.db.get_value("Item", item, "item_name") or item or "").strip()


def goods_rows(doc, table="inventory"):
    """1С: рядки товарів, згруповані за номенклатурою, одиницею, ціною, ставкою (перший номер рядка), далі послуги."""
    rows, groups = [], {}
    for r in doc.get(table) or []:
        if not r.get("item"):
            continue
        key = (r.item, r.get("item_variant"), r.get("uom"), flt(r.get("price")), r.get("vat_rate"),
               flt(r.get("discount_percent")))
        if key not in groups:
            groups[key] = frappe._dict(item=r.item, uom=r.get("uom"), uom_doctype=r.get("uom_doctype"),
                price=flt(r.get("price")), qty=0.0, amount=0.0, vat=0.0)
            rows.append(groups[key])
        g = groups[key]
        g.qty += flt(r.get("qty"))
        g.amount += flt(r.get("amount"))
        g.vat += flt(r.get("vat_amount"))
    return rows


def shipment_parts(doc):
    vat = vat_counted(doc)
    includes = bool(doc.get("amount_includes_vat"))
    supplier = c.organization_info(doc.organization, doc.get("bank_account"))
    buyer = c.counterparty_info(doc.counterparty)
    title = "Видаткова накладна"
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, title)}),
        ("Поставщик", {
            "ПредставлениеПоставщика": c.describe(supplier, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(supplier, "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,"),
        }),
        ("Покупатель", {
            "ПредставлениеПокупателя": c.describe(buyer, "ПолноеНаименование,"),
            "РеквизитыПокупателя": c.describe(buyer, "ФактическийАдрес,Телефоны,"),
        }),
    ]
    for row in c.additional_info([
        ("Договір:", c.contract_for_print(doc.get("contract"))),
        ("Угода:", c.document_presentation("Customer Order", doc.get("customer_order"))),
        ("Адреса доставки:", doc.get("unloading_address")),
    ]):
        parts.append(("ДопИнформация", row))

    rows = goods_rows(doc)
    discounts = any(flt(r.get("discount_amount")) or flt(r.get("discount_percent")) for r in doc.get("inventory") or [])
    head, line, total_area = ("ШапкаТаблицыСкидка", "СтрокаСкидка", "ИтогоСкидка") if discounts else ("ШапкаТаблицы", "Строка", "Итого")
    suffix = (" з " if includes else " без ") + "ПДВ" if vat else ""
    parts.append((head, {"Цена": "Ціна" + suffix, "Сумма": "Сума" + suffix}))
    total = total_vat = total_discount = 0.0
    for i, r in enumerate(rows, 1):
        params = {"НомерСтроки": i, "Товар": _item_title(r.item), "Количество": r.qty, "ЕдиницаЦены": _uom_title(r),
                  "Цена": r.price, "Сумма": r.amount}
        if discounts:
            discount = round(r.price * r.qty - r.amount, 2)
            params.update({"Скидка": discount, "СуммаБезСкидки": r.amount + discount})
            total_discount += discount
        parts.append((line, params))
        total += r.amount
        total_vat += r.vat
    totals = {"Всего": c.money(total)}
    if discounts:
        totals.update({"ВсегоБезСкидок": c.money(total + total_discount), "ВсегоСкидок": c.money(total_discount)})
    parts.append((total_area, totals))
    if vat:
        parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total_vat), "НДС": "У тому числі ПДВ:" if includes else "Сума ПДВ:"}))
        if not includes:
            parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total + total_vat), "НДС": "Всього із ПДВ:"}))
    in_words = total + (0 if includes else total_vat)
    currency = doc.get("currency") or "UAH"
    words = c.amount_in_words(in_words, currency)
    if vat:
        words += "\nУ т.ч. ПДВ: " + c.amount_in_words(total_vat, currency)
    parts.append(("СуммаПрописью", {
        "ИтоговаяСтрока": f"Всього найменувань {len(rows)}, на суму {c.money(in_words, currency)}.",
        "СуммаПрописью": words,
    }))
    if doc.get("place_of_composition"):
        parts.append(("МестоСоставления", {"МестоСоставления": doc.place_of_composition.strip()}))
    parts.append(("Подписи", {"Ответственный": c.person_position_name(employee=doc.get("responsible")), "Получил": ""}))
    parts.append(("ПодписиПоДоверенности", {"ДоверенностьСерия": "", "ДоверенностьНомер": "", "ДоверенностьДата": ""}))
    return parts


FORMS = {
    "sales_shipment": (shipment_parts, NAKLADNA, None),
}
