# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Склад як у 1С: «Накладна на переміщення» (ПеремещениеТоваров, `ПечатьПеремещениеТоваров`), «Акт списання товарів»
(СписаниеТоваров, `ПечатьСписаниеТоваров("Регл")`), «Оприбуткування товарів» (ОприходованиеТоваров,
`ПечатьОприходованияТоваров`); макети «Накладная» цих документів.

Не перенесено (у BeeOne немає даних): колонка «Код/Артикул» (константа 1С `ДополнительнаяКолонкаПечатныхФормДокументов`
не задана — як у базі користувача), колонка «Місць» (кількість місць), зворотна тара і бланки суворого обліку, склад
комісії (рядки підписів лишаються для заповнення від руки), реквізит «Підстава» (рядок 1С не переноситься).
"""

import frappe
from frappe.utils import flt

from beeone_app.inventory.storekeeper_prints import number_in_words_whole
from beeone_app.onec_forms import common as c

PEREMISHCHENNIA = "peremishchennia.mxl"
SPYSANNIA = "spysannia.mxl"
OPRYBUTKUVANNIA = "oprybutkuvannia.mxl"


# ------------------------------------------------------------------ helpers
def _title(doctype, name, field="title"):
    return ((frappe.db.get_value(doctype, name, field) if name else None) or name or "").strip()


def _item_title(item):
    """1С `Номенклатура.НаименованиеПолное`."""
    from beeone_app.onec_forms.sales import _item_title

    return _item_title(item)


def _uom_title(row):
    from beeone_app.onec_forms.sales import _uom_title

    return _uom_title(row)


def _series(row):
    """1С `ФормированиеПечатныхФорм.ПредставлениеСерий`: « (<характеристика>; <серія>)» або порожньо."""
    parts = []
    if row.get("item_variant"):
        parts.append(_title("Item Variant", row.item_variant, "variant_name"))
    if row.get("batch"):
        parts.append(_title("Item Batch", row.batch, "batch_no"))
    parts = [p for p in parts if p]
    return f" ({'; '.join(parts)})" if parts else ""


def _goods(doc, row):
    return _item_title(row.item) + _series(row)


def _warehouse_kind(unit):
    """1С `Склад.ВидСклада`: «Оптовий» (склад), «Роздрібний» (магазин з АРМ касира), «НТТ» (неавтоматизована точка)."""
    if not unit:
        return "wholesale"
    u = frappe.db.get_value("Business Unit", unit, ["unit_type", "retail_point_kind"], as_dict=True) or frappe._dict()
    if u.get("unit_type") != "retail_store":
        return "wholesale"
    return "ntt" if u.get("retail_point_kind") == "non_automated" else "retail"


def _print_currency():
    """1С `ВалютаРегламентированногоУчета` / `ВалютаУправленческогоУчета` (у BeeOne — одна валюта обліку)."""
    return frappe.db.get_single_value("BeeOne Settings", "accounting_currency") or "UAH"


def _currency_name(currency):
    """1С `Валюты.Наименование` («грн»): у ФорматСумм і в рядку «Валюта:» — без крапки скорочення."""
    return c.currency_short(currency).rstrip(".")


def _sum_text(value, currency):
    """1С `ФорматСумм(Сумма, Валюта)`: «1 234,56 грн»."""
    return f"{c.money(value)} {_currency_name(currency)}"


def _approve(doc):
    """1С `ОбщегоНазначения.ОтветственныеЛица(Организация, Дата)`: посада і представлення керівника."""
    from beeone_app.company.responsible import get_responsible

    head = get_responsible(doc.organization, "head", doc.posting_date) or {}
    return head.get("position_name") or "", head.get("short") or ""


def _commission():
    """1С `РаботаСДиалогами.ПолучитьСведенияОКомиссии`: склад комісії в документах BeeOne не ведеться — порожньо."""
    return {}


# ------------------------------------------------------------------ Переміщення товарів
def _transfer_rows(doc):
    """1С: рядки «Товари», згруповані за номенклатурою, характеристикою, серією, одиницею, ціною (перший номер рядка)."""
    rows, groups = [], {}
    for r in doc.get("inventory") or []:
        key = (r.get("item"), r.get("item_variant"), r.get("batch"), r.get("uom_doctype"), r.get("uom"),
               flt(r.get("retail_price")))
        if key not in groups:
            groups[key] = frappe._dict(item=r.get("item"), item_variant=r.get("item_variant"), batch=r.get("batch"),
                uom=r.get("uom"), uom_doctype=r.get("uom_doctype"), price=flt(r.get("retail_price")), qty=0.0)
            rows.append(groups[key])
        groups[key].qty += flt(r.get("qty"))
    return rows


def transfer_parts(doc):
    # ЕстьЦена: хоч один зі складів не оптовий — ціни і суми в роздрібних цінах
    has_price = not (_warehouse_kind(doc.get("warehouse_from")) == "wholesale"
                     and _warehouse_kind(doc.get("warehouse_to")) == "wholesale")
    org = c.organization_info(doc.organization)
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, "Накладна на переміщення")}),
        ("Организация", {
            "ПредставлениеПоставщика": c.describe(org, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(org, "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,/,ПлательщикНалогаНаПрибыль,"),
        }),
        ("Поставщик", {"ПредставлениеПоставщика": _title("Business Unit", doc.get("warehouse_from")), "РеквизитыПоставщика": ""}),
        ("Покупатель", {"ПредставлениеПокупателя": _title("Business Unit", doc.get("warehouse_to")), "РеквизитыПокупателя": ""}),
    ]
    head, line = ("ШапкаТаблицыЦена", "СтрокаЦена") if has_price else ("ШапкаТаблицы", "Строка")
    parts.append((head, {"Цена": "Роздр. ціна", "Сумма": "Сума в розд. "} if has_price else {}))
    total = 0.0
    for i, r in enumerate(_transfer_rows(doc), 1):
        if not r.item:
            continue  # 1С: рядок без номенклатури при друку пропускається (номер рядка не зсувається)
        params = {"НомерСтроки": i, "Товар": _goods(doc, r).strip(), "Количество": r.qty, "ЕдиницаЦены": _uom_title(r)}
        if has_price:
            amount = r.price * r.qty
            params.update({"Цена": r.price, "Сумма": amount})
            total += amount
        parts.append((line, params))
    if has_price:
        parts.append(("Итого", {"ИтогоСумма": total}))
    else:
        parts.append(("Подвал", {}))
    parts.append(("Подписи", {"Отпустил": c.person_position_name(employee=doc.get("responsible")), "Получил": ""}))
    return parts


# ------------------------------------------------------------------ Списання товарів
def _ledger_write_off_sums(doc):
    """1С `БухгалтерскийУчет.ПолучитьСуммуСписанияАктивов`: кредитові проводки документа з номенклатурою в субконто
    (позабалансові рахунки — ні), згорнуті за номенклатурою: {номенклатура: [кількість, сума]}; None — проводок немає."""
    entries = frappe.db.sql(
        """select e.account_cr, e.subconto_cr_doctype_1, e.subconto_cr_1, e.subconto_cr_doctype_2, e.subconto_cr_2,
                e.qty_cr, e.amount, coalesce(a.off_balance, 0) as off_balance
           from `tabLedger Entry` e left join `tabLedger Account` a on a.name = e.account_cr
           where e.registrar_type = %s and e.registrar = %s""",
        (doc.doctype, doc.name), as_dict=True)
    if not entries:
        return None
    out = {}
    for e in entries:
        if e.subconto_cr_doctype_1 == "Item" and e.subconto_cr_1 and not e.off_balance:
            s = out.setdefault(e.subconto_cr_1, [0.0, 0.0])
            s[0] += flt(e.qty_cr)
            s[1] += flt(e.amount)
        if e.subconto_cr_doctype_2 == "Item" and e.subconto_cr_2:
            s = out.setdefault(e.subconto_cr_2, [0.0, 0.0])
            s[0] += flt(e.qty_cr)
            s[1] += flt(e.amount)
    return out


def _stock_line_costs(doc):
    """Документ без проводок (не відображається в бухобліку): собівартість рядків з рухів «Запаси» (як «упр» форма 1С
    за партіями): {номер рядка: сума}."""
    out = {}
    for line_no, amount in frappe.db.sql(
        "select line_no, sum(amount) from `tabStock` where registrar_type = %s and registrar = %s and qty < 0 group by line_no",
        (doc.doctype, doc.name)):
        out[int(line_no or 0)] = -flt(amount)
    return out


def write_off_parts(doc):
    currency = _print_currency()
    org = c.organization_info(doc.organization)
    position, head = _approve(doc)
    parts = [
        ("Шапка", {"ДолжностьРуководителяОрганизации": position, "ПредставлениеОрганизации": c.describe(org, "ПолноеНаименование,"),
                   "РуководительОрганизации": head}),
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, "Акт списання товарів")}),
        ("Поставщик", {
            "ПредставлениеПоставщика": c.describe(org, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(org, "ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,"),
        }),
    ]
    for row in c.additional_info([
        ("Склад:", _title("Business Unit", doc.get("warehouse"))),
        ("Підрозділ:", _title("Business Unit", doc.get("department"))),
    ]):
        parts.append(("ДопИнформация", row))

    ntt = _warehouse_kind(doc.get("warehouse")) == "ntt"
    head_area, line = ("ШапкаТаблицыНТТ", "СтрокаНТТ") if ntt else ("ШапкаТаблицы", "Строка")
    parts.append((head_area, {}))
    sums = _ledger_write_off_sums(doc)
    line_costs = _stock_line_costs(doc) if sums is None else {}
    rounding: dict = {}  # 1С ОкруглитьСУчетомПогрешности: похибка округлення за номенклатурою
    rows = list(doc.get("inventory") or [])
    total = 0.0
    for i, r in enumerate(rows, 1):
        if not r.get("item"):
            continue
        qty = flt(r.get("qty"))
        params = {"НомерСтроки": i, "Товар": _goods(doc, r).rstrip(), "Количество": qty, "ЕдиницаЦены": _uom_title(r)}
        amount = 0.0
        if sums is None:
            amount = round(line_costs.get(i, 0.0), 2)
            params.update({"Цена": amount / qty if qty else 0, "Сумма": amount})
        elif r.item not in sums:
            params.update({"Цена": 0, "Сумма": 0})
        else:
            s_qty, s_amount = sums[r.item]
            price = (s_amount / s_qty if s_qty else 0) * (flt(r.get("conversion_factor")) or 1.0)
            amount = price * qty
            exact = amount + rounding.get(r.item, 0.0)
            rounded = round(exact, 2)
            rounding[r.item] = exact - rounded
            params.update({"Цена": price, "Сумма": rounded})
        if ntt:
            params.pop("Цена", None)
        parts.append((line, params))
        total += amount
    parts.append(("Итого", {"Всего": c.money(total)}))
    parts.append(("СуммаПрописью", {
        "ИтоговаяСтрока": f"Всього найменувань {len(rows)}, на суму {_sum_text(total, currency)}.",
        "СуммаПрописью": c.amount_in_words(total, currency),
    }))
    members = _commission()
    parts.append(("Подписи", {k: members.get(k, "") for k in (
        "ПредседательКомиссииДолжность", "ПредседательКомиссииФИО", "ПервыйЧленКомиссииДолжность", "ПервыйЧленКомиссииФИО",
        "ВторойЧленКомиссииДолжность", "ВторойЧленКомиссииФИО", "ТретийЧленКомиссииДолжность", "ТретийЧленКомиссииФИО")}))
    return parts


# ------------------------------------------------------------------ Оприбуткування товарів
def surplus_parts(doc):
    currency = _print_currency()
    org = c.organization_info(doc.organization)
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, "Оприбуткування товарів")}),
        ("Поставщик", {
            "ПредставлениеПоставщика": c.describe(org, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(org, "ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,"),
        }),
    ]
    for row in c.additional_info([
        ("Склад:", _title("Business Unit", doc.get("warehouse"))),
        ("Валюта:", _currency_name(currency)),
    ]):
        parts.append(("ДопИнформация", row))
    parts.append(("ШапкаТаблицы", {}))
    total, count = 0.0, 0
    for i, r in enumerate(doc.get("inventory") or [], 1):
        count += 1
        if not r.get("item"):
            continue
        parts.append(("Строка", {"НомерСтроки": r.get("idx") or i, "Товар": _goods(doc, r), "Количество": flt(r.get("qty")),
                                 "ЕдиницаИзмерения": _uom_title(r), "Цена": flt(r.get("price")), "Сумма": flt(r.get("amount"))}))
        total += flt(r.get("amount"))
    parts.append(("Итого", {"Всего": c.money(total)}))
    parts.append(("СуммаПрописью", {
        "ИтоговаяСтрока": f"Всього найменувань {count}, на суму {_sum_text(total, currency)}.",
        "СуммаПрописью": c.amount_in_words(total, currency),
    }))
    members = _commission()
    parts.append(("Подписи", {k: members.get(k, "") for k in (
        "ПредседательКомиссии", "ПервыйЧленКомиссии", "ВторойЧленКомиссии", "ТретийЧленКомиссии")}))
    return parts


# ------------------------------------------------------------------ Інвентаризація товарів на складі
AKT_INVENTARYZATSII = "akt_inventaryzatsii.xml"
OPYS_M21 = "inventaryzatsiinyi_opys_m21.xml"


def _count_rows(doc):
    return [r for r in doc.get("inventory") or [] if r.get("item")]


def stock_count_parts(doc):
    """1С `ПечатьДокумента` (форма «Акт інвентаризації товарів на складі», макет «ИнвентаризацияТоваровНаСкладе»):
    Заголовок, Поставщик (організація), ДопИнформация (склад, валюта), ШапкаТаблицы, Строка × N, Итого, СуммаПрописью,
    Подписи (комісія — у документі BeeOne не ведеться, порожньо). Ціна — вартість одиниці (`unit_cost`); у НТТ 1С бере
    роздрібну ціну — окремої роздрібної ціни в рядку інвентаризації немає. Кількість за обліком — `accounting_qty`,
    фактична — `actual_qty`."""
    currency = _print_currency()
    org = c.organization_info(doc.organization)
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, "Інвентаризація товарів на складі")}),
        ("Поставщик", {
            "ПредставлениеПоставщика": c.describe(org, "ПолноеНаименование,"),
            "РеквизитыПоставщика": c.describe(org, "ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,"),
        }),
    ]
    for row in c.additional_info([("Склад:", _title("Business Unit", doc.get("warehouse"))), ("Валюта:", _currency_name(currency))]):
        parts.append(("ДопИнформация", row))
    parts.append(("ШапкаТаблицы", {}))
    total = total_accounting = 0.0
    rows = _count_rows(doc)
    for i, r in enumerate(rows, 1):
        price = flt(r.get("unit_cost"))
        # 1С зберігає Сумма / СуммаУчет рядка з точністю (15,2) — підсумки рахуються по округлених рядках
        amount = round(flt(r.get("actual_qty")) * price, 2)
        accounting_amount = round(flt(r.get("accounting_qty")) * price, 2)
        parts.append(("Строка", {"НомерСтроки": i, "Товар": _goods(doc, r).rstrip(), "Количество": flt(r.get("actual_qty")),
            "КоличествоПоУчету": flt(r.get("accounting_qty")), "ЕдиницаИзмерения": _uom_title(r), "Цена": price,
            "Сумма": amount, "СуммаПоУчету": accounting_amount}))
        total += amount
        total_accounting += accounting_amount
    parts.append(("Итого", {"Всего": c.money(total), "ВсегоПоУчету": c.money(total_accounting)}))
    parts.append(("СуммаПрописью", {
        "ИтоговаяСтрока": f"Всього найменувань {len(rows)}, на суму {_sum_text(total, currency)}.",
        "СуммаПрописью": c.amount_in_words(total, currency),
    }))
    members = _commission()
    parts.append(("Подписи", {k: members.get(k, "") for k in (
        "ПредседательКомиссии", "ПервыйЧленКомиссии", "ВторойЧленКомиссии", "ТретийЧленКомиссии")}))
    return parts


def stock_count_m21_parts(doc):
    """1С `ПечатьМ21` («Інвентаризаційний опис (М-21)», макет «ИнвентаризационнаяОпись_М21»): Шапка (організація, ЄДРПОУ,
    дата, склад, матеріально відповідальна особа — відповідальна особа «Комірник» організації), ШапкаТаблицы, Строка × N
    (номенклатурний номер — код номенклатури, ціна регл. — вартість одиниці), Подвал (кількість найменувань, дата; склад
    комісії порожній)."""
    from beeone_app.company.responsible import get_responsible

    org = c.organization_info(doc.organization)
    blank = " " * 16  # 1С `&ПустаяСтрока`
    keeper = (get_responsible(doc.organization, "storekeeper", doc.posting_date) or {}).get("person_name") or ""
    date = c.date_short(doc.posting_date)
    parts = [
        ("Шапка", {"НазваниеОрганизации": c.describe(org, "ПолноеНаименование,", False),
            "ЕДРПОУОрганизации": c.describe(org, "КодПоЕДРПОУ,", False), "Дата": date,
            "ПредставлениеСклада": _title("Business Unit", doc.get("warehouse")), "ДолжностьМатериальноОтветственного": blank,
            "МатериальноОтветственный": keeper}),
        ("ШапкаТаблицы", {}),
    ]
    rows = _count_rows(doc)
    for i, r in enumerate(rows, 1):
        parts.append(("Строка", {"НомерСтроки": r.get("idx") or i,
            "НоменклатурныйНомер": frappe.db.get_value("Item", r.item, "item_code") or "",
            "Товар": _item_title(r.item).rstrip(),
            "Характеристика": _title("Item Variant", r.get("item_variant"), "variant_name") if r.get("item_variant") else "",
            "ЕдиницаИзмерения": _uom_title(r), "Количество": flt(r.get("actual_qty")), "ЦенаРегл": flt(r.get("unit_cost"))}))
    members = _commission()
    parts.append(("Подвал", {
        "КоличествоНаименований": len(rows), "КоличествоНаименованийПрописью": number_in_words_whole(len(rows)),
        "ДолжностьПредседателяКомиссии": blank, "ПредседательКомиссии": members.get("ПредседательКомиссии", ""),
        "ДолжностьПервогоЧленаКомиссии": "", "ПервыйЧленКомиссии": members.get("ПервыйЧленКомиссии", ""),
        "ДолжностьВторогоЧленаКомиссии": "", "ВторойЧленКомиссии": members.get("ВторойЧленКомиссии", ""),
        "ДолжностьТретьегоЧленаКомиссии": "", "ТретийЧленКомиссии": members.get("ТретийЧленКомиссии", ""),
        "Дата": date}))
    return parts


FORMS = {
    "stock_transfer": (transfer_parts, PEREMISHCHENNIA, None),
    "stock_write_off": (write_off_parts, SPYSANNIA, None),
    "stock_surplus": (surplus_parts, OPRYBUTKUVANNIA, None),
    "stock_count": (stock_count_parts, AKT_INVENTARYZATSII, None),
    "stock_count_m21": (stock_count_m21_parts, OPYS_M21, None),
}
