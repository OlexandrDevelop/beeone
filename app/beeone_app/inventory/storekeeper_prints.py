# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Друковані форми робочого місця працівника складу — 1 в 1 з макетів зовнішніх обробок 1С користувача
(docs/склад/робоче-місце-працівника-складу.md): «Складська видаткова» (код 000000002, «Складська накладна») і
«ТТН 2026» (код 000000007). Розмітка — макет 1С (`print_templates/*.mxl`, `beeone_app.core.mxl`), заповнення —
перенесені модулі друку 1С (`ПечатьДокументаВН`, `ПечатьТТНВН`).
"""

import os
import re
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, getdate

from beeone_app.core import mxl

TEMPLATES = os.path.join(os.path.dirname(__file__), "print_templates")
SKLADSKA = "skladska_vydatkova.mxl"
TTN = "ttn_2026.mxl"
DOCTYPE = "Sales Shipment"
MONTHS = ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня",
          "листопада", "грудня")
KG_CODES = ("166",)
TONNE_CODES = ("168",)


_TEMPLATES = {}


def _template(name):
    """Розібраний макет; кеш процесу (макети — файли застосунку, однакові для всіх сайтів)."""
    if name not in _TEMPLATES:
        _TEMPLATES[name] = mxl.parse(os.path.join(TEMPLATES, name))
    return _TEMPLATES[name]


# ------------------------------------------------------------------ 1С helpers
def number_for_print(doc):
    """1С `ОбщегоНазначения.ПолучитьНомерНаПечать`: номер без префікса організації («БМ000000320» → «320»); номер з
    іншим префіксом лишається як є («УО000001401»). Суфікс року BeeOne («-26») — не частина номера 1С."""
    number = doc.get("number") or re.sub(r"-\d{2}$", "", doc.name or "")
    prefix = (frappe.db.get_value("Organization", doc.organization, "document_prefix") or "").strip() if doc.get("organization") else ""
    if prefix and number.startswith(prefix):
        number = number[len(prefix):]
        if number.startswith("-"):
            number = number[1:]
        number = number.lstrip("0")
    return number


def _date_long(value):
    d = getdate(value)
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}"


def document_title(doc, title):
    """1С `СформироватьЗаголовокДокумента`: «<назва> № <номер> від дд ММММ гггг р.»."""
    return f"{title} № {number_for_print(doc)} від {_date_long(doc.posting_date)} р."


def _words_integer(value):
    from beeone_app.company.doctype.currency.currency_words import _integer_words

    return _integer_words(int(value), "masculine")


def number_in_words(value):
    """1С `НРег(ЧислоПрописью(Число, "Л=uk_UK"))`: ціла частина словами і дві цифри дробу («… шість 78»)."""
    d = Decimal(str(flt(value))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole = int(abs(d))
    fraction = int((abs(d) - whole) * 100)
    return f"{_words_integer(whole)} {fraction:02d}".lower()


def number_in_words_whole(value):
    """Те саме без останніх трьох символів (« 00»), як у 1С: `Лев(Прописью, СтрДлина(Прописью) - 3)`."""
    text = number_in_words(value)
    return text[:-3]


def mass_in_words(tonnes):
    """Маса в тоннах словами з тисячними (кілограмами): «нуль цілих двісті десять тисячних», «дві»; 1С друкувала лише
    цілі тонни, і вантаж легший за тонну виходив «нуль» (Baumax, 2026-12-17)."""
    from beeone_app.company.doctype.currency.currency_words import _integer_words

    d = Decimal(str(flt(tonnes))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    whole = int(abs(d))
    thousandths = int((abs(d) - whole) * 1000)
    one = lambda n: n % 10 == 1 and n % 100 != 11  # noqa: E731
    text = _integer_words(whole, "feminine")
    if not thousandths:
        return text
    return (f"{text} {'ціла' if one(whole) else 'цілих'} {_integer_words(thousandths, 'feminine')} "
            f"{'тисячна' if one(thousandths) else 'тисячних'}")


def _title(doctype, name, field="title"):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name or ""


def _counterparty_description(name, with_address=True, with_codes=True):
    """1С `ОписаниеОрганизации(Сведения, "ПолноеНаименование,КодПоЕДРПОУ,КодПоДРФО,ЮридическийАдрес")`."""
    if not name:
        return ""
    row = frappe.db.get_value(
        "Counterparty", name, ["full_name", "counterparty_name", "edrpou", "itn", "legal_address"], as_dict=True
    ) or frappe._dict()
    parts = [row.get("full_name") or row.get("counterparty_name") or name]
    if with_codes:
        if row.get("edrpou"):
            parts.append(f"код за ЄДРПОУ {row.edrpou}")
        if row.get("itn"):
            parts.append(f"код за ДРФО {row.itn}")
    if with_address and row.get("legal_address"):
        parts.append(row.legal_address)
    return ", ".join(p for p in parts if p)


def _organization_description(name):
    if not name:
        return ""
    row = frappe.db.get_value("Organization", name, ["full_name", "title", "edrpou", "rnokpp", "legal_address"], as_dict=True) or frappe._dict()
    parts = [row.get("full_name") or row.get("title") or name]
    if row.get("edrpou"):
        parts.append(f"код за ЄДРПОУ {row.edrpou}")
    elif row.get("rnokpp"):
        parts.append(f"код за ДРФО {row.rnokpp}")
    if row.get("legal_address"):
        parts.append(row.legal_address)
    return ", ".join(p for p in parts if p)


def _order_description(order):
    """1С `ДополнительнаяИнформация(Шапка, "Сделка,")`: «Угода:» — «Замовлення покупця № … від дд.мм.гггг»."""
    if not order:
        return None
    o = frappe.db.get_value("Customer Order", order, ["name", "posting_date", "organization"], as_dict=True)
    if not o:
        return None
    return f"Замовлення покупця № {number_for_print(frappe._dict(o))} від {getdate(o.posting_date).strftime('%d.%m.%Y')}"


def _vehicle(doc):
    if not doc.get("vehicle"):
        return frappe._dict()
    v = frappe.db.get_value("Vehicle", doc.vehicle, "*", as_dict=True) or frappe._dict()
    driver = frappe.db.get_value("Driver", v.driver, ["title", "license_number"], as_dict=True) if v.get("driver") else None
    v.driver_title = (driver or {}).get("title") or ""
    v.license_number = (driver or {}).get("license_number") or ""
    return v


def _item_name(item):
    return frappe.db.get_value("Item", item, "full_name") or frappe.db.get_value("Item", item, "item_name") or item


def _uom_title(row):
    """1С `ЕдиницаИзмерения.Представление`: назва одиниці рядка — загальної (UOM) або одиниці номенклатури."""
    uom = row.get("uom")
    if not uom:
        return ""
    if row.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", uom, "uom_name") or uom
    return _title("UOM", uom, "uom_name")


def _places_title(row):
    """Назва одиниці місць рядка (`places_uom` — одиниця номенклатури), порожня, якщо кількість місць не заповнена."""
    if not row.get("places_uom") or not flt(row.get("places_qty")):
        return ""
    return frappe.db.get_value("Item UOM", row.get("places_uom"), "uom_name") or row.get("places_uom")


def _base_uom_and_weight(row):
    """(загальна одиниця, вага одиниці в кг) рядка; одиниця номенклатури посилається на загальну одиницю. Одиниця без
    своєї ваги — вага нетто номенклатури (`Item.weight`, на базову одиницю) × коефіцієнт одиниці."""
    uom = row.get("uom")
    if row.get("uom_doctype") == "Item UOM":
        r = frappe.db.get_value("Item UOM", uom, ["uom", "weight", "conversion_factor"], as_dict=True) or frappe._dict()
        weight = flt(r.get("weight")) or flt(frappe.db.get_value("Item", row.get("item"), "weight")) * (flt(r.get("conversion_factor")) or 1)
        return r.get("uom"), weight
    weight = flt(frappe.db.get_value("Item UOM", {"item": row.get("item"), "uom": uom}, "weight"))
    if not weight and uom == frappe.db.get_value("Item", row.get("item"), "stock_uom"):
        weight = flt(frappe.db.get_value("Item", row.get("item"), "weight"))
    return uom, weight


# ------------------------------------------------------------------ «Складська видаткова»
def skladska_parts(doc):
    """1С `ПечатьДокументаВН` (дві копії на аркуш, область «ПодписиДоп» з лінією відрізу в кожній копії):
    Заголовок, Поставщик, Покупатель, ДопИнформация (Угода), ШапкаТаблицы, Строка × N, ПодписиДоп. Знижки, коди й
    місця 1С вимикає в модулі (`ЕстьСкидки = Ложь; ВыводитьКоды = Ложь`; місць у BeeOne немає)."""
    from beeone_app.core.print_options import print_options

    # 1С: постачальник — коротка назва; організацію друку може змінити застосунок (хук print_options)
    supplier = print_options(doc, "skladska").organization
    head = {
        "ТекстЗаголовка": document_title(doc, "Складська видаткова"),
        "ПредставлениеПоставщика": _title("Organization", supplier),
        "ПредставлениеПокупателя": _counterparty_description(doc.counterparty, with_address=False, with_codes=False),
    }
    deal = _order_description(doc.get("customer_order"))
    rows = []
    # 1С: товари, згруповані за номенклатурою, одиницею, ціною (перший номер рядка), потім послуги
    groups = {}
    for r in doc.get("inventory") or []:
        key = (r.item, r.get("uom"), flt(r.get("price")))
        if key not in groups:
            groups[key] = {"item": r.item, "uom": r.get("uom"), "uom_doctype": r.get("uom_doctype"), "qty": 0.0,
                           "places": 0.0, "places_uom": _places_title(r)}
            rows.append(groups[key])
        groups[key]["qty"] += flt(r.get("qty"))
        groups[key]["places"] += flt(r.get("places_qty"))
        groups[key]["places_uom"] = groups[key]["places_uom"] or _places_title(r)
    for r in doc.get("services") or []:
        rows.append({"item": r.item, "uom": r.get("uom"), "uom_doctype": r.get("uom_doctype"), "qty": flt(r.get("qty"))})
    with_places = any(r.get("places") for r in rows)
    vehicle = _vehicle(doc)
    signature = {"Автомобиль": f"{vehicle.get('title') or ''} {vehicle.get('driver_title') or ''}"}
    parts = []
    for _copy in (1, 2):
        parts += [("Заголовок", head), ("Поставщик", head), ("Покупатель", head)]
        if deal:
            parts.append(("ДопИнформация", {"НазваниеПараметра": "Угода:", "ЗначениеПараметра": deal}))
        parts.append(("ШапкаТаблицыМест" if with_places else "ШапкаТаблицы", {}))
        for i, r in enumerate(rows, 1):
            values = {
                "НомерСтроки": i,
                "Товар": (_item_name(r["item"]) or "").strip(),
                "Количество": r["qty"],
                "ЕдиницаЦены": _uom_title(r),
            }
            if with_places:
                values["КоличествоМест"] = r["places"] or ""
                values["ЕдиницаМест"] = r["places_uom"]
            parts.append(("СтрокаМест" if with_places else "Строка", values))
        parts.append(("ПодписиДоп", signature))
    return parts


# ------------------------------------------------------------------ «ТТН 2026»
def _mass_t(row):
    """1С: маса рядка в тоннах — кг: кількість; т: кількість × 1000; інакше вага одиниці × кількість (кг)."""
    qty = flt(row.get("qty"))
    if not qty:
        return 0.0
    base, weight = _base_uom_and_weight(row)
    code = frappe.db.get_value("UOM", base, "code") if base else None
    if code in KG_CODES:
        kg = qty
    elif code in TONNE_CODES:
        kg = qty * 1000
    else:
        kg = weight * qty
    return kg / 1000


def _document_description(doc):
    """1С `ПолучитьОписаниеДокумента`: «Видаткова накладна №<номер> від дд.мм.ггггр.»."""
    return f"Видаткова накладна №{number_for_print(doc)} від {getdate(doc.posting_date).strftime('%d.%m.%Y')}р."


def ttn_parts(doc):
    """1С `ПечатьТТНВН`: Шапка, розрив сторінки, ЗаголовокТаблицы, Строка × N, Всего, Подписи,
    ПогрузочныеОперации. Ціни, суми, сума прописом і ПДВ не друкуються для документа без бухобліку; вантажовідправник —
    організація документа або організація друку застосунку (хук print_options)."""
    from beeone_app.core.print_options import print_options

    with_ledger = bool(doc.get("reflect_in_ledger"))
    shipper = print_options(doc, "ttn").organization
    vehicle = _vehicle(doc)
    rows = []
    for r in doc.get("inventory") or []:
        total = flt(r.get("total"))
        vat = flt(r.get("vat_amount")) if doc.get("vat_taxation") != "not_taxable" else 0
        rows.append({"item": r.item, "uom": r.get("uom"), "uom_doctype": r.get("uom_doctype"), "qty": flt(r.get("qty")), "sum": total, "vat": vat,
                     "without_vat": total - vat, "mass": _mass_t(r), "places": flt(r.get("places_qty"))})
    # графа 6 «Кількість місць»: кількість місць рядка (T-3062), а в рядку без неї — кількість, як друкувала 1С
    for r in rows:
        r["shown"] = r["places"] or r["qty"]
    total_qty = sum(r["shown"] for r in rows)
    total_sum = sum(r["sum"] for r in rows)
    total_vat = sum(r["vat"] for r in rows)
    total_mass = sum(r["mass"] for r in rows)
    description = _document_description(doc)
    d = getdate(doc.posting_date)
    head = {
        "НомерДокумента": number_for_print(doc),
        "ДатаДокумента": f'"{d.day:02d}" {MONTHS[d.month - 1]} {d.year} року',
        "ГрузоотправительПредставление": _organization_description(shipper),
        "ГрузополучательПредставление": _counterparty_description(doc.counterparty),
        "МаркаИГосНомерАвтомобиля": f"{vehicle.get('vehicle_model') or ''} {vehicle.get('vehicle_number') or ''}",
        "ФИОВодителя": f"{vehicle.get('driver_title') or ''} {vehicle.get('license_number') or ''}",
        "ДоверенностьЧерезКого": f"{vehicle.get('driver_title') or ''}, водій",
        "ВидПеревозки": "Вантажні",
        "ГосНомерПрицепа": f"{vehicle.get('trailer_model') or ''} {vehicle.get('trailer_number') or ''}",
        "Длина": flt(vehicle.get("vehicle_length")) + flt(vehicle.get("trailer_length")),
        "Ширина": max(flt(vehicle.get("vehicle_width")), flt(vehicle.get("trailer_width"))),
        "Высота": max(flt(vehicle.get("vehicle_height")), flt(vehicle.get("trailer_height"))),
        "МестоХраненияАвтомобиля": vehicle.get("parking_place") or "",
        "МестоСоставления": doc.get("place_of_composition") or "",
        "ПунктПогрузки": doc.get("loading_address") or "",
        "ПунктРазгрузки": doc.get("unloading_address") or "",
        "ОрганизацияПеревозчик": _counterparty_description(vehicle.get("carrier"), with_address=False) if vehicle.get("carrier") else "",
        "КоличествоМестПрописью": number_in_words_whole(total_qty),
        "ИтогоМасса": mass_in_words(total_mass),
        "Масса": total_mass + flt(vehicle.get("vehicle_weight")) + flt(vehicle.get("trailer_weight")),
        "ОтпущеноНаСуммуПрописью": number_in_words(total_sum) if with_ledger else "",
        "СуммаНДС": total_vat if with_ledger else "",
        "ДокументыСопровождения": description,
    }
    parts = [("Шапка", head), "\f", ("ЗаголовокТаблицы", {})]
    for i, r in enumerate(rows, 1):
        parts.append(("Строка", {
            "НомерСтроки": i,
            "ТоварНаименование": _item_name(r["item"]),
            "БазоваяЕдиницаНаименование": _uom_title(r),
            "Количество": r["shown"],
            "Цена": mxl.format_value(r["without_vat"] / r["qty"], "ЧДЦ=2") if (with_ledger and r["qty"]) else "",
            "Сумма": r["sum"] if with_ledger else "",
            "ВидУпаковки": "індивідуальна",
            "ДокументыСопровождения": description,
            "Масса": r["mass"],
        }))
    parts += [
        ("Всего", {"ИтогоКоличество": total_qty, "ИтогоСуммаСНДС": total_sum if with_ledger else "", "ИтогоМасса": total_mass}),
        ("Подписи", {}),
        ("ПогрузочныеОперации", {}),
    ]
    return parts


TTN_PAGE = dict(orientation="landscape", fit_to_width=True, margins_mm=(5, 0, 5, 0))
FORMS = {
    "skladska": (SKLADSKA, skladska_parts, None, "Складська видаткова"),
    "ttn": (TTN, ttn_parts, TTN_PAGE, "ТТН"),
}


def render(doc, form):
    """Повна HTML-сторінка форми (стилі сторінки — з макета 1С / модуля друку)."""
    template_name, build, page, title = FORMS[form]
    tpl = _template(template_name)
    page_obj = mxl.Page(**page) if page else None
    return mxl.render_areas(tpl, build(doc), page=page_obj, title=f"{title} {doc.get('number') or doc.name}")


@frappe.whitelist()
def print_page(name, form="skladska"):
    """Сторінка друку для робочого місця: перевірка права друку, HTML 1 в 1 з макетом 1С, автодрук."""
    if form not in FORMS:
        frappe.throw(f"Невідома форма {form}")
    doc = frappe.get_doc(DOCTYPE, name)
    if not frappe.has_permission(DOCTYPE, "print", doc) and not frappe.has_permission(DOCTYPE, "read", doc):
        frappe.throw("Немає права друку", frappe.PermissionError)
    html = render(doc, form)
    html = html.replace("</body>", "<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300))</script></body>")
    # raw response shown in the browser (not a download): type «download» + Content-Disposition inline
    frappe.response["type"] = "download"
    frappe.response["filecontent"] = html.encode("utf-8")
    frappe.response["filename"] = f"{form}.html"
    frappe.response["display_content_as"] = "inline"
    frappe.response["content_type"] = "text/html"


def storekeeper_print(doc, form="skladska"):
    """Jinja: форма в меню друку видаткової накладної («Складська видаткова», «ТТН 2026») — та сама розмітка, що й
    на сторінці друку робочого місця; рамка друку Frappe без своїх полів."""
    template_name, build, page, _title = FORMS[form]
    tpl = _template(template_name)
    page_obj = mxl.Page(**page) if page else None
    parts = build(doc)
    body = mxl.render_fragment(tpl, parts)
    css = mxl.page_css(tpl, page_obj)
    pdf_opts = mxl.pdf_page_options(page_obj)
    reset = ".print-format{padding:0!important;margin:0!important;max-width:none!important;width:auto!important}"
    return f'<style>{css}{pdf_opts}{reset}</style><div class="mxl-doc">{body}</div>'
