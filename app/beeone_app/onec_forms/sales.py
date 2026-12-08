# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Продажі як у 1С: «Видаткова накладна» (РеализацияТоваровУслуг, макет «Накладная», процедура `ПечатьДокумента`),
«Акт надання послуг» (макет «Акт», `ПечатьАктаОбОказанииУслуг`), «Рахунок на оплату» (СчетНаОплатуПокупателю) і
«Замовлення покупця» (ЗаказПокупателя) — макет «СчетЗаказ», `ПечатьСчетаЗаказа`."""

import datetime

import frappe
from frappe.utils import flt, getdate

from beeone_app.core import mxl
from beeone_app.onec_forms import common as c

NAKLADNA = "realizatsiia_nakladna.mxl"


def vat_counted(doc, table="inventory"):
    """1С `УчитыватьНДС`: документ рахує ПДВ — оподатковуваний і в рядках є ПДВ (документи неплатника ПДВ і операції
    без ПДВ друкуються без колонок і рядків ПДВ, як у 1С)."""
    if doc.get("vat_taxation") and doc.vat_taxation != "taxable":
        return False
    return any(flt(r.get("vat_amount")) for r in doc.get(table) or [])


def _uom_title(row):
    """1С `ЕдиницаИзмерения.Представление`: коротка назва одиниці («шт», «кг», «м2»), як у колонці «Од.» макета 1С."""
    uom = row.get("uom")
    if not uom:
        return ""
    if row.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", uom, "uom_name") or uom
    return frappe.db.get_value("UOM", uom, "symbol") or frappe.db.get_value("UOM", uom, "uom_name") or uom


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


# ------------------------------------------------------------------ спільне для акта, рахунку, замовлення
AKT = "realizatsiia_akt.mxl"
RAKHUNOK = "rakhunok_pokuptsiu.mxl"
ZAMOVLENNIA = "zamovlennia_pokuptsia.mxl"

# 1С константа `ДополнительнаяКолонкаПечатныхФормДокументов`: None — без колонки, "Артикул" або "Код" (у BeeOne
# такого налаштування немає; колонка вмикається тут).
EXTRA_COLUMN = None
# 1С `глЗначениеПеременной("ДатаОкончанияПереходаНаСтандартIBAN")`: після неї — область «ЗаголовокСчета2020».
IBAN_TRANSITION_END = datetime.date(2020, 5, 1)
SERVICE_TYPES = ("service", "work", "operation")


def _vat_counted(doc, tables):
    return any(vat_counted(doc, t) for t in tables)


def _service_title(item, content=None):
    """1С `ПолучитьЧастьЗапросаДляВыбораСодержания`: зміст рядка, інакше повна назва, інакше назва номенклатури."""
    return (content or "").strip() or _item_title(item)


def _stock_uom_title(item):
    """1С `Номенклатура.ЕдиницаХраненияОстатков.Представление`."""
    uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    return (frappe.db.get_value("UOM", uom, "uom_name") or uom or "") if uom else ""


def _variant_suffix(variant):
    """1С `ФормированиеПечатныхФорм.ПредставлениеСерий`: « (<характеристика>)» (серій у рядках цих документів немає)."""
    if not variant:
        return ""
    title = frappe.db.get_value("Item Variant", variant, "variant_name") or variant
    return f" ({title})"


def _code(item):
    if EXTRA_COLUMN == "Артикул":
        return frappe.db.get_value("Item", item, "sku") or ""
    if EXTRA_COLUMN == "Код":
        return frappe.db.get_value("Item", item, "item_code") or item
    return ""


def _row(r, title, uom):
    return frappe._dict(item=r.item, variant=r.get("item_variant"), title=title, uom=uom, uom_row=r,
        price=flt(r.get("price")), qty=flt(r.get("qty")), amount=flt(r.get("amount")), vat=flt(r.get("vat_amount")),
        discount_percent=flt(r.get("discount_percent")))


def _goods_grouped(rows):
    """1С запит табличної частини «Товары»: групування за номенклатурою, одиницею, % знижки, ціною, характеристикою
    (порядок — за першим номером рядка групи)."""
    out, groups = [], {}
    for r in rows:
        key = (r.item, r.get("item_variant"), r.get("uom"), flt(r.get("discount_percent")), flt(r.get("price")))
        if key not in groups:
            groups[key] = _row(r, _item_title(r.item), _uom_title(r))
            groups[key].update(qty=0.0, amount=0.0, vat=0.0)
            out.append(groups[key])
        g = groups[key]
        g.qty += flt(r.get("qty"))
        g.amount += flt(r.get("amount"))
        g.vat += flt(r.get("vat_amount"))
    return out


def _services(rows):
    """1С запит табличної частини «Услуги»: рядки без групування, одиниця — одиниця зберігання номенклатури."""
    return [_row(r, _service_title(r.item, r.get("content")), _stock_uom_title(r.item)) for r in rows if r.get("item")]


def _has_discounts(rows):
    """1С `ЕстьСкидки`: є % знижки в рядках або сума рядка відрізняється від ціна × кількість."""
    if sum(r.discount_percent for r in rows):
        return True
    return any(round(r.price * r.qty, 2) != round(r.amount, 2) for r in rows if r.price * r.qty)


def _discount(r):
    """1С: знижка рядка = сума / (100 − %) × % де % = (1 − сума / (ціна × кількість)) × 100 ⇒ ціна × кількість − сума."""
    return round(r.price * r.qty - r.amount, 2) if r.price * r.qty else 0.0


def _price_suffix(vat, includes):
    return ((" з " if includes else " без ") + "ПДВ") if vat else ""


def _vat_totals(parts, vat, includes, total, total_vat):
    """1С: області «ИтогоНДС» — «У тому числі ПДВ:»/«Сума ПДВ:» і, якщо сума без ПДВ, «Всього із ПДВ:»."""
    if not vat:
        return
    parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total_vat), "НДС": "У тому числі ПДВ:" if includes else "Сума ПДВ:"}))
    if not includes:
        parts.append(("ИтогоНДС", {"ВсегоНДС": c.money(total + total_vat), "НДС": "Всього із ПДВ:"}))


def _bank(account):
    """(рахунок IBAN, назва банку) банківського рахунку — 1С `СведенияОЮрФизЛице(...).НомерСчета`, `.Банк`."""
    if not account:
        return "", ""
    row = frappe.db.get_value("Bank Account", account, ["iban", "bank"], as_dict=True) or frappe._dict()
    bank = (frappe.db.get_value("Bank", row.bank, "title") or row.bank) if row.get("bank") else ""
    return row.get("iban") or "", bank or ""


def _contract_kind(contract):
    return frappe.db.get_value("Counterparty Contract", contract, "contract_kind") if contract else None


def _counterparty_head(counterparty):
    """1С `ОбщегоНазначения.ОтветственныеЛицаКонтрагента`: керівник контрагента — контактна особа з роллю «директор»
    (основна першою) → (посада, «Прізвище І. П.»)."""
    from beeone_app.company.doctype.responsible_person.responsible_person import short_signature

    rows = frappe.get_all("Contact Person", filters={"counterparty": counterparty, "contact_role": "director",
        "deletion_mark": 0}, fields=["contact_name", "position"], order_by="is_main desc, creation asc", limit=1)
    if not rows:
        return "", ""
    return (rows[0].position or "").strip(), short_signature(rows[0].contact_name)


def _organization_head(organization, on_date):
    """1С `ОбщегоНазначения.ОтветственныеЛица(Организация, Дата)`: (РуководительДолжность, РуководительПредставление)."""
    from beeone_app.company.responsible import get_responsible

    head = get_responsible(organization, "head", on_date) or {}
    return (head.get("position_name") or "").strip(), head.get("short") or ""


def _contact_name(contact):
    return (frappe.db.get_value("Contact Person", contact, "contact_name") or "").strip() if contact else ""


def _row_weight(r):
    """ТТВ `ДопОбщийМодульПолныеПрава.ПолучитьВесПоСтроке(Количество, ЕдиницаЦены)`: кількість × вага одиниці, кг."""
    from beeone_app.inventory.storekeeper_prints import _base_uom_and_weight

    if not r.uom_row.get("uom"):
        return 0.0
    return r.qty * _base_uom_and_weight(r.uom_row)[1]


# ------------------------------------------------------------------ «Акт надання послуг»
def service_act_parts(doc):
    """1С `ПечатьАктаОбОказанииУслуг` (РеализацияТоваровУслуг, макет «Акт»): Шапка (ЗАТВЕРДЖУЮ), Заголовок,
    ТекстАктаНачало, ДопИнформация, ТекстАктаКонец, таблиця послуг, Итого, ИтогоНДС, СуммаПрописью,
    МестоСоставления, Подписи."""
    vat = _vat_counted(doc, ("services",))
    includes = bool(doc.get("amount_includes_vat"))
    currency = doc.get("currency") or "UAH"
    supplier = c.organization_info(doc.organization, doc.get("bank_account"))
    buyer = c.counterparty_info(doc.counterparty)
    head_position, head = _organization_head(doc.organization, doc.posting_date)
    buyer_position, buyer_head = _counterparty_head(doc.counterparty)
    buyer_kind = frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_kind") if doc.counterparty else None
    if not buyer_position and buyer_kind == "legal_entity":
        buyer_position = "Директор"
    # 1С: `ПредставительОрганизации` (посада + ПІБ) і `Получил` — реквізитів у BeeOne немає
    supplier_agent = buyer_agent = ""
    parts = [
        ("Шапка", {
            "ДолжностьРуководителяПоставщика": head_position,
            "ПредставлениеПоставщика": c.describe(supplier, "ПолноеНаименование,"),
            "РуководительПоставщика": head,
            "ДолжностьРуководителяПокупателя": buyer_position,
            "ПредставлениеПокупателя": c.describe(buyer, "ПолноеНаименование,"),
            "РуководительПокупателя": buyer_head,
        }),
        ("Заголовок", {"ТекстЗаголовка": c.document_title(doc, "АКТ надання послуг\n")}),
        ("ТекстАктаНачало", {
            "ПредставительПоставщика": supplier_agent,
            "ПредставительПокупателя": buyer_agent,
            "ПредставлениеПоставщика": c.describe(supplier, "ПолноеНаименование,"),
            "ПредставлениеПокупателя": c.describe(buyer, "ПолноеНаименование,"),
        }),
    ]
    for row in c.additional_info([
        ("Договір:", c.contract_for_print(doc.get("contract"))),
        ("Угода:", c.document_presentation("Customer Order", doc.get("customer_order"))),
    ]):
        parts.append(("ДопИнформация", row))
    parts.append(("ТекстАктаКонец", {}))

    rows = _services(doc.get("services") or [])
    discounts = _has_discounts(rows)
    head_area, line = ("ШапкаТаблицыСоСкидкой", "СтрокаСоСкидкой") if discounts else ("ШапкаТаблицы", "Строка")
    suffix = _price_suffix(vat, includes)
    parts.append((head_area, {"Цена": "Ціна" + suffix, "Сумма": "Сума" + suffix}))
    total = total_vat = total_discount = 0.0
    for i, r in enumerate(rows, 1):
        params = {"НомерСтроки": i, "Товар": r.title.strip(), "Количество": r.qty, "ЕдиницаЦены": r.uom,
                  "Цена": r.price, "Сумма": r.amount}
        discount = _discount(r) if discounts else 0.0
        if discounts:
            params.update({"Скидка": discount, "СуммаБезСкидки": c.money(r.amount + discount)})
        parts.append((line, params))
        total += r.amount
        total_vat += r.vat
        total_discount += discount
    totals = {"Всего": c.money(total)}
    if discounts:
        totals.update({"ВсегоБезСкидок": c.money(total + total_discount), "ВсегоСкидок": c.money(total_discount)})
    parts.append(("Итого", totals))
    _vat_totals(parts, vat, includes, total, total_vat)
    with_vat = total + (0 if includes else total_vat)
    without_vat = total - (total_vat if includes else 0)
    if vat:
        words = ("Загальна вартість робіт (послуг) склала без ПДВ " + c.amount_in_words(without_vat, currency)
                 + ", ПДВ " + c.amount_in_words(total_vat, currency)
                 + ", загальна вартість робіт (послуг) із ПДВ " + c.amount_in_words(with_vat, currency) + ".")
    else:
        words = "Загальна вартість робіт (послуг) склала " + c.amount_in_words(without_vat, currency) + "."
    parts.append(("СуммаПрописью", {"СуммаПрописью": words}))
    if doc.get("place_of_composition"):
        parts.append(("МестоСоставления", {"МестоСоставления": doc.place_of_composition.strip()}))
    requisites = "ПолноеНаименование,/,КодПоЕДРПОУ,КодПоДРФО,Телефоны,/,ИНН,НомерСвидетельства,/,НомерСчета,Банк,МФО,/,ЮридическийАдрес,/,ИнформацияОСтатусеПлательщикаНалогов,"
    parts.append(("Подписи", {
        "ПредставительПоставщика": supplier_agent,
        "ПредставительПокупателя": buyer_agent,
        "Дата": getdate(doc.posting_date),
        "РеквизитыПоставщика": c.describe(supplier, requisites),
        "РеквизитыПокупателя": c.describe(buyer, requisites),
    }))
    return parts


# ------------------------------------------------------------------ «Рахунок на оплату» / «Замовлення покупця»
def _invoice_order_parts(doc, kind, goods, services):
    """1С `ПечатьСчетаЗаказа(Тип)` (СчетНаОплатуПокупателю / ЗаказПокупателя, макет «СчетЗаказ»): [ЗаголовокСчета2020],
    Заголовок, Поставщик, Покупатель, [ДопИнформация], таблиця товарів і послуг, Итого, ИтогоНДС, СуммаПрописью,
    ПодвалСчета / ПодвалЗаказа. `kind`: "Счет" або "Заказ". Місць і зворотної тари в документах BeeOne немає.
    Організацію постачальника, ПДВ і банківські реквізити може змінити застосунок (хук print_options)."""
    from beeone_app.core.print_options import print_options

    is_invoice = kind == "Счет"
    options = print_options(doc, "sales_invoice_1c" if is_invoice else "customer_order_1c")
    organization = options.organization
    vat = _vat_counted(doc, ("inventory", "services", "works")) and bool(options.vat)
    includes = bool(doc.get("amount_includes_vat"))
    currency = doc.get("currency") or "UAH"
    # рахунок документа — лише своєї організації; інша організація друку — з її основним рахунком
    account = doc.get("bank_account") if organization == doc.organization else None
    if not options.bank:
        account = None
    supplier = c.organization_info(organization, account)
    if not options.bank:
        supplier["ПредставлениеБанковскогоСчета"] = ""
    buyer = c.counterparty_info(doc.counterparty)
    commission = _contract_kind(doc.get("contract")) == "with_commission_agent"
    parts = []
    if is_invoice:
        org_account = (account or frappe.db.get_value("Organization", organization, "main_bank_account")) if options.bank else None
        if org_account and not commission and currency.upper() == "UAH":
            iban, bank = _bank(org_account)
            params = {
                "НазваниеОрганизации": supplier.get("ПолноеНаименование"),
                "ЕДРПОУОрганизации": supplier.get("КодПоЕДРПОУ") or supplier.get("КодПоДРФО"),
                "БанкОрганизации": bank,
                "НомерРасчетногоСчетаОрганизации": iban,
            }
            if getdate(doc.posting_date) > IBAN_TRANSITION_END:
                parts.append(("ЗаголовокСчета2020", params))
            else:
                params["МФОБанкаОрганизации"] = frappe.db.get_value("Bank Account", org_account, "bank") or ""
                parts.append(("ЗаголовокСчета", params))
        title = "Список товарів на комісію" if commission else "Рахунок на оплату"
        supplier_requisites = "НомерСчета,Банк,МФО,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,/,ИнформацияОСтатусеПлательщикаНалогов,"
    else:
        title = "Замовлення покупця"
        supplier_requisites = "ПредставлениеБанковскогоСчета,/,ЮридическийАдрес,Телефоны,/,КодПоЕДРПОУ,КодПоДРФО,ИНН,НомерСвидетельства,/,ИнформацияОСтатусеПлательщикаНалогов,"
    parts.append(("Заголовок", {"ТекстЗаголовка": c.document_title(doc, title)}))
    parts.append(("Поставщик", {
        "ПредставлениеПоставщика": c.describe(supplier, "ПолноеНаименование,"),
        "РеквизитыПоставщика": c.describe(supplier, supplier_requisites),
    }))
    parts.append(("Покупатель", {
        "ПредставлениеПокупателя": c.describe(buyer, "ПолноеНаименование,"),
        "РеквизитыПокупателя": c.describe(buyer, "Телефоны,"),
    }))
    if is_invoice:
        for row in c.additional_info([("Договір:", c.contract_for_print(doc.get("contract")))]):
            parts.append(("ДопИнформация", row))

    rows = _goods_grouped(goods) + _services(services)
    markup = flt(options.get("markup"))
    if markup:
        # друкована націнка товарів (не послуг): сума × (1 + % / 100), ціна = сума / кількість; документ не змінюється
        for r in rows:
            if frappe.db.get_value("Item", r.item, "item_type") not in SERVICE_TYPES:
                r.amount = flt(r.amount * (1 + markup / 100), 2)
                r.price = r.amount / r.qty if r.qty else r.price
    discounts = _has_discounts(rows)
    head_area, line = ("ШапкаСКодом", "СтрокаСКодом") if EXTRA_COLUMN else ("ШапкаТаблицы", "Строка")
    if discounts:
        head_area, line = head_area + "Скидка", line + "Скидка"
    suffix = _price_suffix(vat, includes)
    head_params = {"Цена": "Ціна" + suffix, "Сумма": "Сума" + suffix}
    if EXTRA_COLUMN:
        head_params["Колонка"] = EXTRA_COLUMN
    parts.append((head_area, head_params))
    total = total_vat = total_discount = weight = 0.0
    for i, r in enumerate(rows, 1):
        params = {"НомерСтроки": i, "Товар": r.title.strip() + _variant_suffix(r.variant), "Количество": r.qty,
                  "ЕдиницаЦены": r.uom, "Цена": r.price, "Сумма": r.amount}
        if EXTRA_COLUMN:
            params["КодАртикул"] = _code(r.item)
        discount = _discount(r) if discounts else 0.0
        if discounts:
            params.update({"Скидка": discount, "СуммаБезСкидки": r.amount + discount})
        parts.append((line, params))
        total += r.amount
        total_vat += r.vat
        total_discount += discount
        if not is_invoice:
            weight += _row_weight(r)
    totals = {"Всего": c.money(total)}
    if discounts:
        totals.update({"ВсегоБезСкидок": c.money(total + total_discount), "ВсегоСкидок": c.money(total_discount)})
    parts.append(("ИтогоСкидка" if discounts else "Итого", totals))
    if markup:
        # ТТВ «фіктивна націнка»: «Знижка:» — друкована сума мінус сума документа, «До оплати:» — сума документа
        document_amount = flt(doc.get("document_amount"))
        parts.append(("ИтогоНДС", {"НДС": "Знижка:", "ВсегоНДС": c.money(total - document_amount)}))
        parts.append(("ИтогоНДС", {"НДС": "До оплати:", "ВсегоНДС": c.money(document_amount)}))
    _vat_totals(parts, vat, includes, total, total_vat)
    in_words = total + (0 if includes else total_vat)
    summary = f"Всього найменувань {len(rows)}, на суму {c.money(in_words, currency)}."
    if not is_invoice:
        # ТТВ: доопрацювання бази користувача — рядок ваги замовлення перед підсумком
        summary = f"Вага замовлення: {mxl.format_value(round(weight, 3))} кг\n" + summary
    words = c.amount_in_words(in_words, currency)
    if vat:
        words += "\nУ т.ч. ПДВ: " + c.amount_in_words(total_vat, currency)
    parts.append(("СуммаПрописью", {"ИтоговаяСтрока": summary, "СуммаПрописью": words}))
    if is_invoice:
        parts.append(("ПодвалСчета", {"Выписал": c.person_position_name(employee=doc.get("responsible"))}))
    else:
        parts.append(("ПодвалЗаказа", {
            "ФИОИсполнителя": c.person_position_name(employee=doc.get("responsible")),
            "ФИОЗаказчика": _contact_name(doc.get("contact_person")),
        }))
    return parts


def _split_goods_services(rows):
    goods, services = [], []
    for r in rows or []:
        if not r.get("item"):
            continue  # 1С: «рядок під час друку буде пропущений»
        kind = frappe.db.get_value("Item", r.item, "item_type")
        (services if kind in SERVICE_TYPES else goods).append(r)
    return goods, services


def sales_invoice_parts(doc):
    """«Рахунок на оплату» (СчетНаОплатуПокупателю, `ПечатьСчетаЗаказа("Счет")`): у BeeOne товари й послуги — одна
    таблиця; послуги (тип номенклатури «послуга/робота») ідуть після товарів без групування, як табличка «Услуги»."""
    goods, services = _split_goods_services(doc.get("inventory"))
    return _invoice_order_parts(doc, "Счет", goods, services)


def customer_order_parts(doc):
    """«Замовлення покупця» (ЗаказПокупателя, `ПечатьСчетаЗаказа("Заказ")`): товари — «inventory», послуги — «services»
    (замовлення на продаж, T-2755) або «works» (замовлення-наряд)."""
    goods = [r for r in doc.get("inventory") or [] if r.get("item")]
    services = [r for r in (doc.get("services") or []) + (doc.get("works") or []) if r.get("item")]
    return _invoice_order_parts(doc, "Заказ", goods, services)


FORMS = {
    "sales_shipment": (shipment_parts, NAKLADNA, None),
    "service_act": (service_act_parts, AKT, None),
    "sales_invoice": (sales_invoice_parts, RAKHUNOK, None),
    "customer_order": (customer_order_parts, ZAMOVLENNIA, None),
}
