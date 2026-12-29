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
def _invoice_order_parts(doc, kind, goods, services, corrected=False):
    """1С `ПечатьСчетаЗаказа(Тип)` (СчетНаОплатуПокупателю / ЗаказПокупателя, макет «СчетЗаказ»): [ЗаголовокСчета2020],
    Заголовок, Поставщик, Покупатель, [ДопИнформация], таблиця товарів і послуг, Итого, ИтогоНДС, СуммаПрописью,
    ПодвалСчета / ПодвалЗаказа. `kind`: "Счет" або "Заказ". Місць і зворотної тари в документах BeeOne немає.
    Організацію постачальника, ПДВ і банківські реквізити може змінити застосунок (хук print_options).
    `corrected` — `ПечатьСчетаЗаказаКорректировки` («… (з урахуванням коригувань)»): ті самі області макета «СчетЗаказ»;
    рядки замовлення + проведені «Корректировка заказа покупателя» (у BeeOne такого документа немає — рядки лише
    замовлення), заголовок рахунку «Рахунок на оплату по замовленню», без доопрацювань ТТВ (хук, вага, націнка)."""
    from beeone_app.core.print_options import print_options

    is_invoice = kind == "Счет"
    if corrected:
        options = frappe._dict(organization=doc.organization, vat=True, bank=True, weight=False, markup=0)
    else:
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
        if corrected:
            title = "Список товарів на комісію по замовленню" if commission else "Рахунок на оплату по замовленню"
        else:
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
        if not is_invoice and not corrected:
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
    if not is_invoice and not corrected:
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


def sales_invoice_parts(doc):
    """«Рахунок на оплату» (СчетНаОплатуПокупателю, `ПечатьСчетаЗаказа("Счет")`): товари — «inventory», послуги —
    «services» (T-2760), як ТЧ «Товары» і «Услуги» 1С; послуги ідуть після товарів без групування."""
    goods = [r for r in doc.get("inventory") or [] if r.get("item")]
    services = [r for r in doc.get("services") or [] if r.get("item")]
    return _invoice_order_parts(doc, "Счет", goods, services)


def customer_order_parts(doc):
    """«Замовлення покупця» (ЗаказПокупателя, `ПечатьСчетаЗаказа("Заказ")`): товари — «inventory», послуги — «services»
    (замовлення на продаж, T-2755) або «works» (замовлення-наряд)."""
    goods = [r for r in doc.get("inventory") or [] if r.get("item")]
    services = [r for r in (doc.get("services") or []) + (doc.get("works") or []) if r.get("item")]
    return _invoice_order_parts(doc, "Заказ", goods, services)


def customer_order_corrected_parts(doc):
    """«Замовлення покупця (з урахуванням коригувань)» (ЗаказПокупателя, `ПечатьСчетаЗаказаКорректировки("ЗаказКорректировка")`)."""
    goods = [r for r in doc.get("inventory") or [] if r.get("item")]
    services = [r for r in (doc.get("services") or []) + (doc.get("works") or []) if r.get("item")]
    return _invoice_order_parts(doc, "Заказ", goods, services, corrected=True)


def customer_order_invoice_corrected_parts(doc):
    """«Рахунок на оплату (з урахуванням коригувань)» (ЗаказПокупателя, `ПечатьСчетаЗаказаКорректировки("Счет")`)."""
    goods = [r for r in doc.get("inventory") or [] if r.get("item")]
    services = [r for r in (doc.get("services") or []) + (doc.get("works") or []) if r.get("item")]
    return _invoice_order_parts(doc, "Счет", goods, services, corrected=True)


# ------------------------------------------------------------------ «Список серійних номерів»
SERIAL_LIST = "spysok_seriinykh_nomeriv.xml"


def serial_list_parts(doc):
    """1С `УчетСерийныхНомеров.ПечатьСерийныхНомеров(Док, "Товары")` (загальний макет «СписокСерийныхНомеров»):
    Заголовок, ТабШапка, для кожної номенклатури (змінилася номенклатура/характеристика) — ТабНоменклатура, далі
    ТабСерийныйНомер на кожен серійний номер, ТабПодвал. Порядок — за номером рядка товарів, потім серійних номерів."""
    rows = {r.idx: r for r in doc.get("inventory") or []}
    serials = sorted((s for s in doc.get("serial_numbers") or [] if s.get("inventory_row") in rows),
        key=lambda s: (s.inventory_row, s.idx))
    parts = [("Заголовок", {"ТекстЗаголовок": c.document_title(doc, "")}), ("ТабШапка", {})]
    index, current = 0, None
    for s in serials:
        r = rows[s.inventory_row]
        key = (r.item, r.get("item_variant"))
        if key != current:
            current = key
            index += 1
            parts.append(("ТабНоменклатура", {"НомСтр": index, "ПечНоменклатура": _item_title(r.item) + _variant_suffix(r.get("item_variant")),
                "Количество": flt(r.get("qty")), "ЕдИзм": _uom_title(r)}))
        parts.append(("ТабСерийныйНомер", {"ПечСерийныйНомер": frappe.db.get_value("Serial Number", s.serial_number, "serial_number") or s.serial_number}))
    parts.append(("ТабПодвал", {}))
    return parts


# ------------------------------------------------------------------ «Видаток з / Надходження на роздрібні склади в цінах АТТ»
ATT = "prykhid_vydatok_att.xml"


def _retail_price(unit, item, variant, on_date):
    """Продажна ціна одиниці зберігання за видом цін роздрібного складу (1С `ТоварыВРознице.СуммаПродажная` — продажні
    ціни складу; регістра в BeeOne немає, ціна береться з регістра цін на дату документа)."""
    from beeone_app.sales.doctype.customer_order.pricing import _register_price

    price_type = frappe.db.get_value("Business Unit", unit, "retail_price_type")
    if not price_type:
        return 0.0
    return flt(_register_price(price_type, item, variant, str(getdate(on_date))))


def _att_parts(doc, income):
    """1С `ЗаполнениеДокументов.НапечататьПриходРасходСРозничныхСкладовВЦенахАТТ(Док, Валюта, ЭтоПриход)`: рухи регістра
    «ТоварыВРознице» документа по розничному складу. У BeeOne регістра немає — рух будується з рядків документа:
    склад документа — «роздрібний магазин» (`unit_type = retail_store`), кількість — в одиницях зберігання,
    сума — за видом цін складу. Документ без рухів по роздрібному складу — повідомлення 1С замість форми."""
    from beeone_app.company.responsible import get_responsible

    currency = doc.get("currency") or "UAH"
    text = ("Даним документом не виконане надходження на жоден роздрібний склад!" if income
            else "Даним документом не виконаний видаток з жодного роздрібного складу!")
    unit = doc.get("warehouse")
    lines = {}
    if unit and frappe.db.get_value("Business Unit", unit, "unit_type") == "retail_store":
        for r in doc.get("inventory") or []:
            if not r.get("item"):
                continue
            qty = flt(r.get("qty")) * (flt(r.get("conversion_factor")) or 1)
            g = lines.setdefault((r.item, r.get("item_variant")), frappe._dict(item=r.item, variant=r.get("item_variant"), qty=0.0))
            g.qty += qty
    rows = []
    for g in lines.values():
        g.amount = flt(g.qty * _retail_price(unit, g.item, g.variant, doc.posting_date), 2)
        if g.qty or g.amount:
            rows.append(g)
    rows.sort(key=lambda g: _item_title(g.item))
    if not rows:
        return [("Заголовок", {"ТекстЗаголовка": text})]
    mol = (get_responsible(doc.organization, "storekeeper", doc.posting_date) or {}).get("person_name")
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_presentation(doc.doctype, doc.name)}),
        ("Склад", {"ПредставлениеСклада": (frappe.db.get_value("Business Unit", unit, "title") or unit).strip()
            + (f" (матеріально-відповідальна особа: {mol})" if mol else "")}),
        ("ШапкаТаблицы", {}),
    ]
    total = 0.0
    for i, g in enumerate(rows, 1):
        parts.append(("Строка", {"НомерСтроки": i, "Товар": _item_title(g.item) + _variant_suffix(g.variant),
            "Количество": g.qty, "ЕдиницаИзмерения": _stock_uom_title(g.item),
            "Цена": g.amount / g.qty if g.qty else 0, "СуммаПродажная": g.amount}))
        total += g.amount
    parts.append(("Итого", {"Всего": c.money(total)}))
    parts.append(("СуммаПрописью", {
        "ИтоговаяСтрока": ("Всього прийнято " if income else "Всього відпущено ") + f"{len(rows)} найменувань, на суму {c.money(total, currency)}",
        "СуммаПрописью": c.amount_in_words(total, currency)}))
    parts.append(("Подписи", {"ПринялОтпустил": "Прийняв" if income else "Відпустив"}))
    return parts


def att_expense_parts(doc):
    """«Видаток з роздрібних складів в цінах АТТ» (РеализацияТоваровУслуг, `ЭтоПриход = Ложь`)."""
    return _att_parts(doc, False)


def att_income_parts(doc):
    """«Надходження на роздрібні склади в цінах АТТ» (ВозвратТоваровОтПокупателя, `ЭтоПриход = Истина`)."""
    return _att_parts(doc, True)


# ------------------------------------------------------------------ «Акт звірки» (АктСверкиВзаиморасчетов, макет «АктСверки»)
AKT_ZVIRKY = "akt_zvirky.xml"
BLANK = "________________"
BLANK_NAME = "_______________________"


def _period_text(date_from, date_to):
    """1С `ПредставлениеПериода(Начало, Конец, "ФП = Истина")` для опису періоду акта: «на дд.мм.рррр» — без початку,
    «за період: …» — з початком (повний місяць/рік — «Місяць рррр р.»)."""
    months = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень",
        "жовтень", "листопад", "грудень"]
    if date_to and not date_from:
        return "на " + c.date_short(date_to)
    if not (date_from and date_to):
        return ""
    a, b = getdate(date_from), getdate(date_to)
    if a == b:
        text = c.date_short(a)
    elif a.year == b.year and a.month == 1 and a.day == 1 and b.month == 12 and b.day == 31:
        text = f"{a.year} р."
    elif (a.year, a.month) == (b.year, b.month) and a.day == 1 and (b + datetime.timedelta(days=1)).day == 1:
        text = f"{months[a.month - 1].capitalize()} {a.year} р."
    else:
        text = f"{c.date_short(a)} - {c.date_short(b)}"
    return "за період: " + text


def _dstu(full_name):
    """1С `ИмяФамилияВФорматеДСТУ("Прізвище Ім'я По батькові")` → «Ім'я ПРІЗВИЩЕ»."""
    names = (full_name or "").split()
    last, first = (names[0] if names else ""), (names[1] if len(names) > 1 else "")
    return (first + " " if first else "") + last.upper()


def _organization_agent(doc):
    """1С `ДанныеПредставителяОрганизации`: керівник/головний бухгалтер — з відповідальних осіб, інакше кадрові дані
    працівника → (посада, ПІБ). Порожнє — рядки підкреслень."""
    from beeone_app.company.responsible import get_responsible

    employee, position, name = doc.get("signed_by"), "", ""
    if employee:
        for kind in ("head", "chief_accountant"):
            found = get_responsible(doc.organization, kind, doc.posting_date)
            if found and found.get("employee") == employee:
                position, name = found.get("position_name") or "", found.get("person_name") or ""
                break
        else:
            row = frappe.db.get_value("Employee", employee, ["title", "individual", "position"], as_dict=True) or frappe._dict()
            name = (frappe.db.get_value("Individual", row.individual, "full_name") if row.get("individual") else "") or row.get("title") or ""
            link = frappe.get_meta("Employee").get_field("position").options
            position = (frappe.db.get_value(link, row.position, "title") or row.position or "") if row.get("position") and link else ""
    return (position or BLANK).strip(), (name or BLANK_NAME).strip()


def _counterparty_agent(counterparty):
    """1С `ДанныеПредставителяКонтрагента`: представник контрагента — контактна особа з роллю «директор»."""
    rows = frappe.get_all("Contact Person", filters={"counterparty": counterparty, "contact_role": "director",
        "deletion_mark": 0}, fields=["contact_name", "position"], order_by="is_main desc, creation asc", limit=1)
    row = rows[0] if rows else frappe._dict()
    return (row.get("position") or BLANK).strip(), (row.get("contact_name") or BLANK_NAME).strip()


def reconciliation_act_parts(doc):
    """1С `ПечатьАктаСверки`: Заголовок, ШапкаТаблицы, НачОстатки, рядки «Обороты» (по даних організації ліворуч і по даних
    контрагента праворуч, коротший список доповнюється порожніми), ОборотыИтог, КонОстатки, Подвал. Колонки контрагента
    заповнені, лише якщо звірку погоджено (є дані контрагента). Розбиття за договорами — реквізиту в BeeOne немає."""
    currency = doc.get("currency") or "UAH"
    org = c.organization_info(doc.organization)
    buyer = c.counterparty_info(doc.counterparty)
    org_name = (org.get("ПолноеНаименование") or doc.organization or "").strip()
    cp_name = (buyer.get("ПолноеНаименование") or doc.counterparty or "").strip()
    # НаименованиеДСТУ — найменування організації/контрагента для документів (повне; окремого реквізиту немає)
    org_dstu, cp_dstu = org_name, cp_name
    agreed = bool(doc.get("their_records"))

    title = "взаємних розрахунків по стану " + _period_text(doc.get("period_from"), doc.get("period_to")) + "\nміж " + org_dstu + "\nі " + cp_dstu
    contract = c.contract_for_print(doc.get("contract"))
    if contract:
        title += "\nза договором " + contract.strip()
    org_position, org_agent = _organization_agent(doc)
    cp_position, cp_agent = _counterparty_agent(doc.counterparty)
    intro = ("Ми, що нижче підписалися, " + org_position + " " + org_name + " " + org_agent + ", з одного боку, "
        + "і " + cp_position + " " + cp_name + " " + cp_agent + ", з іншого боку, "
        + "склали даний акт звірки у тому, що стан взаємних розрахунків за даними обліку наступний:")
    parts = [("Заголовок", {"ТекстЗаголовка": title, "СтрЗаголовокТаблица": intro, "НазваниеОрганизации": org_dstu,
        "ВалютаДокумента": c.currency_short(currency), "НаименованиеКонтрагента": cp_dstu}), ("ШапкаТаблицы", {})]

    opening = flt(doc.get("our_opening"))
    ours, theirs = list(doc.get("our_records") or []), list(doc.get("their_records") or [])
    our_dt = sum(flt(r.our_debit) for r in ours)
    our_kt = sum(flt(r.our_credit) for r in ours)
    their_dt = sum(flt(r.their_debit) for r in theirs)
    their_kt = sum(flt(r.their_credit) for r in theirs)
    closing = opening + our_dt - our_kt
    closing_their = -opening + their_dt - their_kt
    parts.append(("НачОстатки", {"СуммаНачальныйОстатокДт": opening if opening > 0 else 0,
        "СуммаНачальныйОстатокКт": -opening if opening < 0 else 0}))
    if ours or theirs:
        for i in range(max(len(ours), len(theirs))):
            row = {}
            if i < len(ours):
                o = ours[i]
                row.update({"ДатаДокумента": o.operation_date, "РегистраторПредставление": o.description or o.document or "",
                    "СуммаОборотДт": flt(o.our_debit), "СуммаОборотКт": flt(o.our_credit)})
            if i < len(theirs):
                t = theirs[i]
                row.update({"ДатаДокументаКонтр": t.operation_date, "РегистраторПредставлениеКонтр": t.description or "",
                    "СуммаОборотДтКонтр": flt(t.their_debit), "СуммаОборотКтКонтр": flt(t.their_credit)})
            parts.append(("Обороты", row))
        total = {"СуммаОборотДт": our_dt, "СуммаОборотКт": our_kt}
        if agreed:
            total.update({"СуммаОборотДтКонтр": their_dt, "СуммаОборотКтКонтр": their_kt})
        parts.append(("ОборотыИтог", total))
    end = {"СуммаКонечныйОстатокДт": closing if closing > 0 else 0, "СуммаКонечныйОстатокКт": -closing if closing < 0 else 0}
    if agreed:
        end.update({"СуммаКонечныйОстатокДтКонтр": closing_their if closing_their > 0 else 0,
            "СуммаКонечныйОстатокКтКонтр": -closing_their if closing_their < 0 else 0})
    parts.append(("КонОстатки", end))

    def number(value):
        return mxl.format_value(flt(value), "ЧЦ=21;ЧДЦ=2")

    def result(balance, positive_org):
        """Підсумок звірки: `positive_org` — знак залишку, при якому заборгованість на користь організації."""
        if not doc.get("period_to"):
            return "<не зазначено дату звірки>"
        if not doc.get("counterparty"):
            return "<не зазначений контрагент>"
        on = c.date_short(doc.period_to)
        if not balance:
            return f"на {on} заборгованість відсутня."
        in_favor = org_name if (balance > 0) == positive_org else cp_name
        return f"на {on} заборгованість на користь  {in_favor} {number(abs(balance))} {c.currency_short(currency)}"

    footer = {"РезультатыСверки": result(closing, True), "НазваниеОрганизации": org_name, "НаименованиеКонтрагента": cp_name,
        "Должность": org_position, "ДолжностьК": cp_position,
        "ФИОПредставителя": "(" + _dstu(org_agent) + ")", "ФИОПредставителяК": "(" + _dstu(cp_agent) + ")"}
    if agreed:
        footer["ПоДаннымКонтрагента"] = "За даними " + cp_name
        footer["РезультатыСверкиК"] = result(closing_their, False)
        if closing + closing_their:
            footer["ИтогСверки"] = ("\nВ результаті звірки виявлена розбіжність інформації про стан розрахунків у розмірі "
                + number(abs(closing + closing_their)) + " " + c.currency_short(currency) + "\n ")
    parts.append(("Подвал", footer))
    return parts


# ------------------------------------------------------------------ «Бланк товарного наповнення»
BLANK_TEMPLATE = "blank_tovarnoho_napovnennia.xml"
# Налаштування за замовчуванням обробки `ПечатьРаскладкиНоменклатурыПоМестамХранения` (`ЗаполнитьПостроительОтчета`):
# групування «Склад відвантаження → Місце зберігання (родитель) → Номенклатура», поля «після номенклатури»:
# Кількість, Од. вим., Місце зберігання, Вільний залишок (колонка складу), Вага. (джерело-колонка макета, назва)
BLANK_FIELDS = [(4, "Кількість"), (4, "Од. вим."), (4, "Місце зберігання"), (5, "Вільний залишок"), (4, "Вага")]
BLANK_WEIGHT_UNIT = "кг"


def _blank_template():
    """Макет «Макет» обробки: колонки «ДопПоле» розмножені під поля друку (1С виводить область `Шапка|ДопПоле` /
    `Список|ДопПоле` по разу на поле), параметри колонок перейменовані на «ДопПоле_<n>» / «ЗначениеДопПоля_<n>»."""
    import copy

    tpl = c.template(BLANK_TEMPLATE)
    if getattr(tpl, "derived", False):
        return tpl
    new = copy.deepcopy(tpl)
    cs = new.column_sets[mxl.ZERO_UUID]
    widths, formats = list(cs.widths), dict(cs.formats)
    cs.widths = widths[:4] + [widths[src] for src, _name in BLANK_FIELDS]
    cs.formats = {k: v for k, v in formats.items() if k < 4}
    cs.count = len(cs.widths)
    for j, (src, _name) in enumerate(BLANK_FIELDS):
        cs.formats[4 + j] = formats.get(src)
    for row in new.rows.values():
        original = dict(row.cells)
        for col in (4, 5):
            row.cells.pop(col, None)
        for j, (src, _name) in enumerate(BLANK_FIELDS):
            cell = original.get(src)
            if cell:
                cell = copy.deepcopy(cell)
                cell.col = 4 + j
                cell.text = {k: (f"{v}_{j}" if v in ("ДопПоле", "ЗначениеДопПоля") else v) for k, v in cell.text.items()}
                row.cells[4 + j] = cell
    new.merges = [(l, t, (cs.count - 1 if r == 5 else r), b) for (l, t, r, b) in new.merges]
    new.derived = True
    c._CACHE[BLANK_TEMPLATE] = new
    return new


def _free_stock(doc, item, variant):
    """1С «Вільний залишок» = залишок на складі − товари до передачі (`ТоварыНаСкладах`, `ТоварыКПередачеСоСкладов`) без
    рухів самого документа (1С додає їх назад для проведеного документа). Резервів по документах у BeeOne окремого
    регістра немає."""
    def balance(register):
        rows = frappe.get_all(register, filters={"warehouse": doc.warehouse, "item": item, "registrar": ["!=", doc.name]},
            fields=["direction", "qty"])
        return sum(flt(r.qty) if r.direction == "receipt" else -flt(r.qty) for r in rows)

    return round(balance("Stock In Warehouses") - balance("Stock To Ship"), 3)


def blank_parts(doc):
    """1С `Обработка.ПечатьРаскладкиНоменклатурыПоМестамХранения.Печать` з налаштуваннями за замовчуванням: Заголовок
    (документ, склад), ВремяПечати, Шапка, групи «Склад» і «Місце зберігання» (`СписокГруппа`), рядки номенклатури
    (`Список`: № рядка, найменування, поля) і ИтогоВес. Місце зберігання — комірка рядка документа (`bin`), група місця —
    сама комірка (рівень 1 мiсць); рядок на кожну пару «номенклатура + одиниця»."""
    _blank_template()
    unit = doc.get("warehouse")
    unit_title = ((frappe.db.get_value("Business Unit", unit, "title") or unit or "") if unit else "").strip()
    parts = [
        ("Заголовок", {"ТекстЗаголовка": c.document_presentation(doc.doctype, doc.name).strip(), "Склад": unit_title}),
        ("ВремяПечати", {"ВремяПечати": "Дата та час друку: " + frappe.utils.format_datetime(frappe.utils.now_datetime(), "dd.MM.yyyy HH:mm:ss")
            + ". Користувач: " + (frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user)}),
    ]
    head = {f"ДопПоле_{j}": name for j, (_src, name) in enumerate(BLANK_FIELDS)}
    head["ДопПоле_3"] = unit_title + "\nВільний залишок" if unit_title else "Вільний залишок"
    parts.append(("Шапка", head))

    groups = {}
    for r in doc.get("inventory") or []:
        if not r.get("item"):
            continue
        bin_title = ""
        if r.get("bin"):
            bin_title = (frappe.db.get_value("Storage Bin", r.bin, "title") or r.bin).strip()
        key = (bin_title, r.item, r.get("item_variant"), r.get("uom"))
        if key not in groups:
            groups[key] = frappe._dict(bin=bin_title, item=r.item, variant=r.get("item_variant"), uom=_uom_title(r), qty=0.0,
                weight=0.0, unit_weight=0.0)
            groups[key].row = r
        g = groups[key]
        g.qty += flt(r.get("qty"))
    total_weight, weight_missing = 0.0, False
    parts.append(("СписокГруппа", {"Измерение": unit_title, **{f"ЗначениеДопПоля_{j}": "" for j in range(len(BLANK_FIELDS))}}))
    number, current_bin = 0, object()
    for key in sorted(groups, key=lambda k: (k[0], _item_title(k[1]))):
        g = groups[key]
        if g.bin and g.bin != current_bin:  # no empty row for the items without a storage place
            current_bin = g.bin
            parts.append(("СписокГруппа", {"Измерение": g.bin, **{f"ЗначениеДопПоля_{j}": "" for j in range(len(BLANK_FIELDS))}}))
        number += 1
        weight = _row_weight(frappe._dict(uom_row=g.row, qty=g.qty))
        if weight:
            total_weight += weight
        else:
            weight_missing = True
        values = [g.qty, g.uom, g.bin, _free_stock(doc, g.item, g.variant) if unit else 0.0, round(weight, 3)]
        row = {"НомерСтроки": number, "Измерение": (frappe.db.get_value("Item", g.item, "item_name") or g.item).strip()}
        row.update({f"ЗначениеДопПоля_{j}": v for j, v in enumerate(values)})
        parts.append(("Список", row))
    parts.append(("ИтогоВес", {"ИтогВес": f"Загальна вага товарів: {mxl.format_value(round(total_weight, 3))} {BLANK_WEIGHT_UNIT}."
        + (" Вага введена не для всіх товарів." if weight_missing else "")}))
    return parts


FORMS = {
    "sales_shipment": (shipment_parts, NAKLADNA, None),
    "service_act": (service_act_parts, AKT, None),
    "sales_invoice": (sales_invoice_parts, RAKHUNOK, None),
    "customer_order": (customer_order_parts, ZAMOVLENNIA, None),
    "customer_order_corrected": (customer_order_corrected_parts, ZAMOVLENNIA, None),
    "customer_order_invoice_corrected": (customer_order_invoice_corrected_parts, RAKHUNOK, None),
    "serial_list": (serial_list_parts, SERIAL_LIST, None),
    "att_expense": (att_expense_parts, ATT, None),
    "att_income": (att_income_parts, ATT, None),
    "reconciliation_act": (reconciliation_act_parts, AKT_ZVIRKY, None),
    "blank": (blank_parts, BLANK_TEMPLATE, None),
}
