# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Закупівлі й повернення як у 1С (макети «Накладная» / «СчетЗаказ» УТП 1.2 і перенесені процедури друку):

- «Прибуткова накладна» — ПоступлениеТоваровУслуг.`ПечатьПоступлениеТоваров` (Purchase Receipt);
- «Замовлення постачальнику» — ЗаказПоставщику.`ПечатьСчетаЗаказа("Заказ")` (Supplier Order);
- «Повернення постачальнику» — ВозвратТоваровПоставщику.`ПечатьВозвратаПоставщику` (Supplier Return);
- «Зворотна накладна від покупця» — ВозвратТоваровОтПокупателя.`ПечатьВозвратаОтПокупателя` (Customer Return).

Додаткова колонка «Код/Артикул» (константа 1С `ДополнительнаяКолонкаПечатныхФормДокументов`) не виводиться — як у
«Видатковій накладній»; кількості місць у BeeOne немає, тож області «…Мест» не потрібні.
"""

import frappe
from frappe.utils import flt

from beeone_app.onec_forms import common as c
from beeone_app.onec_forms.sales import _item_title, _uom_title, vat_counted

NADKHODZHENNIA = "nadkhodzhennia_nakladna.mxl"
ZAMOVLENNIA = "zamovlennia_postachalnyku.mxl"
POVERNENNIA_POSTACHALNYKU = "povernennia_postachalnyku.mxl"
POVERNENNIA_VID_POKUPTSIA = "povernennia_vid_pokuptsia.mxl"


# ------------------------------------------------------------------ рядки
def _title(doctype, name):
    if not name:
        return ""
    field = frappe.get_meta(doctype).title_field or "name"
    return (frappe.db.get_value(doctype, name, field) or name or "").strip()


def _series(row):
    """1С `ФормированиеПечатныхФорм.ПредставлениеСерий`: « (<характеристика>; <серія>)» або порожньо."""
    parts = [p for p in (_title("Item Variant", row.get("item_variant")), _title("Item Batch", row.get("batch"))) if p]
    return f" ({'; '.join(parts)})" if parts else ""


def _stock_uom_title(item):
    """1С `Номенклатура.ЕдиницаХраненияОстатков.Представление`."""
    uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    return (frappe.db.get_value("UOM", uom, "uom_name") or uom or "") if uom else ""


def _grouped_rows(doc, table="inventory", discount=False):
    """1С: рядки ТЧ, згруповані за номенклатурою, одиницею, ціною, ставкою ПДВ, характеристикою, серією (і відсотком
    знижки), у порядку першого рядка групи (`МИНИМУМ(НомерСтроки)`)."""
    rows, groups = [], {}
    for r in doc.get(table) or []:
        if not r.get("item"):  # 1С: «рядок під час друку буде пропущений»
            continue
        key = (r.item, r.get("item_variant"), r.get("batch"), r.get("uom"), flt(r.get("price")), r.get("vat_rate"),
               flt(r.get("discount_percent")) if discount else 0)
        if key not in groups:
            groups[key] = frappe._dict(title=_item_title(r.item) + _series(r), uom=_uom_title(r), price=flt(r.get("price")),
                discount_percent=key[-1], qty=0.0, amount=0.0, vat=0.0)
            rows.append(groups[key])
        g = groups[key]
        g.qty += flt(r.get("qty"))
        g.amount += flt(r.get("amount"))
        g.vat += flt(r.get("vat_amount"))
    return rows


def _receipt_rows(doc):
    """1С `ПечатьПоступлениеТоваров`: ОБЪЕДИНИТЬ ВСЕ табличних частин, УПОРЯДОЧИТЬ ПО НомерТЧ — Оборудование (1),
    ОбъектыСтроительства (2), БланкиСтрогогоУчета (3), Товары (4, згруповані), Услуги (5, построково).
    BeeOne: обладнання з 1С завантажене товарними рядками (`inventory`), основні засоби (`assets`) — як об'єкти
    будівництва (кількість 1, ціна = сума), послуги — «Витрати» (`expenses`, назва — «Зміст» рядка)."""
    rows = []
    for r in doc.get("assets") or []:
        if not r.get("asset"):
            continue
        rows.append(frappe._dict(title=_title("Fixed Asset", r.asset), uom="", price=flt(r.amount), qty=1.0,
            amount=flt(r.amount), vat=flt(r.get("vat_amount"))))
    rows += _grouped_rows(doc)
    for r in doc.get("expenses") or []:
        if not r.get("expense_item"):
            continue
        rows.append(frappe._dict(title=(r.get("content") or "").strip() or _item_title(r.expense_item),
            uom=_stock_uom_title(r.expense_item), price=flt(r.price), qty=flt(r.qty), amount=flt(r.amount),
            vat=flt(r.get("vat_amount"))))
    return rows


def _packaging_rows(doc):
    """1С ТЧ «ВозвратнаяТара»: построково, одиниця — одиниця зберігання залишків номенклатури."""
    return [frappe._dict(title=_item_title(r.item), uom=_stock_uom_title(r.item), price=flt(r.price),
        qty=flt(r.get("quantity")), amount=flt(r.amount)) for r in doc.get("packaging") or [] if r.get("item")]


def _discount_amount(amount, percent):
    """1С `Ценообразование.ПолучитьСуммуСкидки(Сумма, ПроцентСкидки)`: знижка від суми зі знижкою."""
    percent = flt(percent)
    if not percent or percent == 100:
        return 0.0
    return round(flt(amount) * percent / (100 - percent), 2)


# ------------------------------------------------------------------ спільна частина процедур друку
def _head(title, supplier, supplier_fields, buyer, buyer_fields, contract):
    """Заголовок, Поставщик, Покупатель, ДопИнформация (договір; угоду 1С друкує лише з прапорцем договору
    `ВыводитьИнформациюОСделкеПриПечатиДокументов`, якого в BeeOne немає)."""
    parts = [
        ("Заголовок", {"ТекстЗаголовка": title}),
        ("Поставщик", {
            "ПредставлениеПоставщика": c.describe(supplier, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(supplier, supplier_fields),
        }),
        ("Покупатель", {
            "ПредставлениеПокупателя": c.describe(buyer, "ПолноеНаименование,"),
            "РеквизитыПокупателя": c.describe(buyer, buyer_fields),
        }),
    ]
    for row in c.additional_info([("Договір:", c.contract_for_print(contract))]):
        parts.append(("ДопИнформация", row))
    return parts


def _table(doc, rows, packaging=(), discounts=False):
    """Шапка таблиці, рядки, Итого(Скидка), ИтогоНДС, таблиця зворотної тари, СуммаПрописью — однакові в процедурах
    друку всіх чотирьох документів."""
    vat = vat_counted(doc)
    includes = bool(doc.get("amount_includes_vat"))
    currency = doc.get("currency") or "UAH"
    head, line, total_area = ("ШапкаТаблицы", "Строка", "Итого")
    if discounts:
        head, line, total_area = head + "Скидка", line + "Скидка", total_area + "Скидка"
    suffix = (" з " if includes else " без ") + "ПДВ" if vat else ""
    parts = [(head, {"Цена": "Ціна" + suffix, "Сумма": "Сума" + suffix})]
    total = total_vat = total_discount = 0.0
    for i, r in enumerate(rows, 1):
        params = {"НомерСтроки": i, "Товар": r.title.strip(), "Количество": r.qty, "ЕдиницаЦены": r.uom,
                  "Цена": r.price, "Сумма": r.amount}
        discount = _discount_amount(r.amount, r.get("discount_percent")) if discounts else 0.0
        if discounts:
            params.update({"Скидка": discount, "СуммаБезСкидки": r.amount + discount})
        parts.append((line, params))
        total += r.amount
        total_vat += r.vat
        total_discount += discount
    totals = {"Всего": c.money(total)}
    if discounts:
        totals.update({"ВсегоБезСкидок": c.money(total + total_discount), "ВсегоСкидок": c.money(total_discount)})
    parts.append((total_area, totals))
    if vat:
        parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total_vat), "НДС": "У тому числі ПДВ:" if includes else "Сума ПДВ:"}))
        if not includes:
            parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total + total_vat), "НДС": "Всього із ПДВ:"}))
    packaging_total = 0.0
    if packaging:
        parts += [("Пробел", {}), ("ШапкаТаблицыТара", {})]
        for i, r in enumerate(packaging, 1):
            parts.append(("СтрокаТара", {"НомерСтроки": i, "Товар": r.title.strip(), "Количество": r.qty,
                "ЕдиницаЦены": r.uom, "Цена": r.price, "Сумма": r.amount}))
            packaging_total += r.amount
        parts.append(("ИтогоТара", {"Всего": c.money(packaging_total)}))
    return parts, frappe._dict(total=total, vat_total=total_vat, vat=vat, includes=includes, currency=currency,
        count=len(rows), packaging_count=len(packaging), packaging_total=packaging_total)


def _in_words(t):
    in_words = t.total + (0 if t.includes else t.vat_total)
    line = f"Всього найменувань {t.count}, на суму {c.money(in_words, t.currency)}"
    if t.packaging_count:
        line += f"; зворотна тара {t.packaging_count}, на суму {c.money(t.packaging_total, t.currency)}"
    words = c.amount_in_words(in_words, t.currency)
    if t.vat:
        words += "\nУ т.ч. ПДВ: " + c.amount_in_words(t.vat_total, t.currency)
    return ("СуммаПрописью", {"ИтоговаяСтрока": line + ".", "СуммаПрописью": words})


# ------------------------------------------------------------------ Прибуткова накладна
def receipt_parts(doc):
    """1С `ПечатьПоступлениеТоваров`: постачальник — контрагент, покупець — організація."""
    commission = frappe.db.get_value("Counterparty Contract", doc.contract, "contract_kind") == "with_consignor" \
        if doc.get("contract") else False
    title = "Прибуткова накладна (комісія)" if commission else "Прибуткова накладна"
    parts = _head(c.document_title(doc, title),
        c.counterparty_info(doc.counterparty), "ФактическийАдрес,Телефоны,",
        c.organization_info(doc.organization),
        "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,",
        doc.get("contract"))
    table, totals = _table(doc, _receipt_rows(doc), _packaging_rows(doc))
    parts += table
    # 1С: у прибутковій накладній після тари відступу немає (на відміну від замовлення й повернень)
    parts.append(_in_words(totals))
    parts.append(("Подписи", {"ОтветственныйПредставление": "",
        "Получил": c.person_position_name(employee=doc.get("responsible"))}))
    return parts


# ------------------------------------------------------------------ Замовлення постачальнику
def supplier_order_parts(doc):
    """1С `ПечатьСчетаЗаказа("Заказ")`: рядки ТЧ Товары/Оборудование/Услуги, згруповані за номенклатурою, одиницею
    й ціною в порядку першого рядка; підпис «Отримав» — відповідальний."""
    parts = _head(c.document_title(doc, "Замовлення постачальнику"),
        c.counterparty_info(doc.counterparty), "ФактическийАдрес,Телефоны,",
        c.organization_info(doc.organization, doc.get("bank_account")),
        "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,",
        doc.get("contract"))
    table, totals = _table(doc, _grouped_rows(doc))
    parts += table
    parts.append(_in_words(totals))
    parts.append(("Подписи", {"Отпустил": "", "Получил": c.person_position_name(employee=doc.get("responsible"))}))
    return parts


# ------------------------------------------------------------------ Повернення постачальнику
def supplier_return_parts(doc):
    """1С `ПечатьВозвратаПоставщику`: постачальник — контрагент, покупець — організація; підпис «Відвантажив» —
    представник організації (BeeOne: відповідальний), далі «Отримав» за довіреністю."""
    parts = _head(c.document_title(doc, "Повернення постачальнику"),
        c.counterparty_info(doc.counterparty), "ФактическийАдрес,Телефоны,",
        c.organization_info(doc.organization),
        "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,/,ПлательщикНалогаНаПрибыль,",
        doc.get("contract"))
    table, totals = _table(doc, _grouped_rows(doc))
    parts += table
    parts.append(_in_words(totals))
    if (doc.get("place_of_composition") or "").strip():
        parts.append(("МестоСоставления", {"МестоСоставления": doc.place_of_composition.strip()}))
    parts.append(("Подписи", {"Ответственный": c.person_position_name(employee=doc.get("responsible")), "Получил": ""}))
    parts.append(("ПодписиПоДоверенности", {"ДоверенностьСерия": "", "ДоверенностьНомер": "", "ДоверенностьДата": ""}))
    return parts


# ------------------------------------------------------------------ Повернення від покупця
def customer_return_parts(doc):
    """1С `ПечатьВозвратаОтПокупателя` («Зворотна накладна від покупця»): постачальник — організація, покупець —
    контрагент; області «…Скидка», якщо в рядках є відсоток знижки."""
    parts = _head(c.document_title(doc, "Зворотна накладна від покупця"),
        c.organization_info(doc.organization),
        "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,/,ИнформацияОСтатусеПлательщикаНалогов,",
        c.counterparty_info(doc.counterparty), "ФактическийАдрес,Телефоны,",
        doc.get("contract"))
    rows = _grouped_rows(doc, discount=True)
    discounts = any(r.discount_percent for r in rows)
    table, totals = _table(doc, rows, discounts=discounts)
    parts += table
    parts.append(_in_words(totals))
    parts.append(("Подписи", {"Отпустил": "", "Получил": c.person_position_name(employee=doc.get("responsible"))}))
    return parts


FORMS = {
    "purchase_receipt": (receipt_parts, NADKHODZHENNIA, None),
    "supplier_order": (supplier_order_parts, ZAMOVLENNIA, None),
    "supplier_return": (supplier_return_parts, POVERNENNIA_POSTACHALNYKU, None),
    "customer_return": (customer_return_parts, POVERNENNIA_VID_POKUPTSIA, None),
}
