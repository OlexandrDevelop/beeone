# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Форми УТП 1.2.76.1, спільні для документів закупівель і складу (T-3066): «Список серійних номерів»
(`УчетСерийныхНомеров.ПечатьСерийныхНомеров`), «Цінники на товари» (обробка `ПечатьЦенников`), «Етикетки»
(`УправлениеРозничнойТорговлей.НапечататьЭтикеткиИзДокумента`), «1-ТН» переміщення (обробка `ПечатьТТН`) і «Бланк товарного
наповнення, склад відправник / одержувач» (`ПечатьРаскладкиНоменклатурыПоМестамХранения`).

Чого немає у вивантаженні 1С (тому не перенесено дослівно): код форми обробки `ПечатьТТН` (діалог із реквізитами
перевезення), макет й код форми обробки `ПечатьЭтикеток` (друк штрихкодів — COM-компонента `V8.Barcod.1`).
"""

import copy

import frappe
from frappe.utils import flt, getdate, today

from beeone_app.core import mxl
from beeone_app.onec_forms import common as c
from beeone_app.onec_forms.sales import _item_title, _uom_title, _variant_suffix, blank_parts

SERIAL_LIST = "spysok_seriinykh_nomeriv.xml"
TAG = "tsinnyk.xml"
BLANK_TEMPLATE = "blank_tovarnoho_napovnennia.xml"
TTN = "ttn_2024.xml"
TTN_PAGE = dict(orientation="landscape", fit_to_width=True, margins_mm=(5, 0, 5, 0))


# ------------------------------------------------------------------ Список серійних номерів
def _serial_value(row):
    """Серійний номер рядка: посилання на «Serial Number» або текст (Прибуткова накладна, Оприбуткування)."""
    if row.get("serial_number"):
        return frappe.db.get_value("Serial Number", row.serial_number, "serial_number") or row.serial_number
    return (row.get("serial_text") or "").strip()


def serial_list_parts(doc):
    """1С `ПечатьСерийныхНомеров(Док, "Товары")` (макет «СписокСерийныхНомеров»): Заголовок, ТабШапка, для кожної
    номенклатури (змінилася номенклатура/характеристика) — ТабНоменклатура, далі ТабСерийныйНомер на кожен номер, ТабПодвал.
    Документ без таблиці серійних номерів (Повернення постачальнику) друкує лише шапку й підвал."""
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
            parts.append(("ТабНоменклатура", {"НомСтр": index,
                "ПечНоменклатура": _item_title(r.item) + _variant_suffix(r.get("item_variant")),
                "Количество": flt(r.get("qty")), "ЕдИзм": _uom_title(r)}))
        parts.append(("ТабСерийныйНомер", {"ПечСерийныйНомер": _serial_value(s)}))
    parts.append(("ТабПодвал", {}))
    return parts


# ------------------------------------------------------------------ Цінники на товари
TAG_PARAMS = ("ОрганизацияНаименование", "НоменклатураНаименование", "ХарактеристикаНаименование",
              "НоменклатураСтранаПроисхождения", "Цена", "ДатаПечати", "ЕдиницаНаименование")
TAGS_IN_ROW = 5  # 1С `ПечатьЦенника`: ТекСтолбец = 5 → нова смуга
TAG_ROWS_ON_PAGE = 3  # ТекСтрока = 3 → горизонтальний роздільник сторінок


def _tag_template(count):
    """Макет «Ценник»: ценник — область «Строка|Столбец» (рядки 1–9, колонки 1–3); 1С виводить ценники смугою
    (`Присоединить`), тому колонки ценника розмножені `count` разів, параметри — «<Параметр>_<n>»."""
    name = f"{TAG}#{count}"
    if name in c._CACHE:
        return c._CACHE[name]
    tpl = c.template(TAG)
    new = copy.deepcopy(tpl)
    cs = new.column_sets[mxl.ZERO_UUID]
    widths, formats = list(cs.widths), dict(cs.formats)
    cs.widths = widths[1:4] * count
    cs.formats = {}
    for k in range(count):
        for col in (1, 2, 3):
            cs.formats[3 * k + col - 1] = formats.get(col, formats.get(-1))
    if -1 in formats:
        cs.formats[-1] = formats[-1]
    cs.count = len(cs.widths)
    for row in new.rows.values():
        original = dict(row.cells)
        row.cells = {}
        for k in range(count):
            for col in (1, 2, 3):
                cell = original.get(col)
                if not cell:
                    continue
                cell = copy.deepcopy(cell)
                cell.col = 3 * k + col - 1
                cell.text = {lang: (f"{v}_{k}" if v in TAG_PARAMS else v) for lang, v in cell.text.items()}
                row.cells[cell.col] = cell
    merges = []
    for (left, top, right, bottom) in tpl.merges:
        for k in range(count):
            merges.append((3 * k + left - 1, top, 3 * k + right - 1, bottom))
    new.merges = merges
    c._CACHE[name] = new
    return new


def _price_type(doc):
    unit = doc.get("warehouse") or doc.get("warehouse_to")
    return frappe.db.get_value("Business Unit", unit, "retail_price_type") if unit else None


def _tag_price(doc, item, variant):
    """1С `ПерезаполнитьЦены` (ЗаполнитьЦены = Истина): ціна одиниці зберігання за видом цін (роздрібний вид цін складу
    документа) на дату документа; ціни немає — 0."""
    from beeone_app.sales.doctype.customer_order.pricing import _register_price

    price_type = _price_type(doc)
    if not price_type:
        return 0.0
    return flt(_register_price(price_type, item, variant, str(getdate(doc.posting_date))))


def _distinct_items(doc):
    """1С `ВЫБРАТЬ РАЗЛИЧНЫЕ Номенклатура, ХарактеристикаНоменклатуры` ТЧ «Товары», у порядку номенклатури за найменуванням."""
    seen = {}
    for r in doc.get("inventory") or []:
        if r.get("item"):
            seen.setdefault((r.item, r.get("item_variant")), r)
    return sorted(seen, key=lambda k: (_item_title(k[0]), k[1] or ""))


def price_tag_parts(doc):
    """1С `ПечатьЦенников` документа + `ПечатьЦенника` обробки: по ценнику на номенклатуру з характеристикою
    (`Количество = 1`), п'ять ценників у смузі, три смуги на сторінці."""
    organization = frappe.db.get_value("Organization", doc.get("organization"), "full_name") \
        or frappe.db.get_value("Organization", doc.get("organization"), "title") or ""
    tags = []
    for item, variant in _distinct_items(doc):
        unit = frappe.db.get_value("Item", item, "stock_uom")
        unit_title = (frappe.db.get_value("UOM", unit, "symbol") or frappe.db.get_value("UOM", unit, "uom_name") or unit) if unit else ""
        tags.append({"ОрганизацияНаименование": organization, "НоменклатураНаименование": _item_title(item),
            "ХарактеристикаНаименование": (frappe.db.get_value("Item Variant", variant, "variant_name") or variant or "") if variant else "",
            "НоменклатураСтранаПроисхождения": "", "Цена": c.money(_tag_price(doc, item, variant)),
            "ДатаПечати": c.date_short(today()), "ЕдиницаНаименование": unit_title})
    parts, strips = [], 0
    for start in range(0, len(tags), TAGS_IN_ROW):
        chunk = tags[start:start + TAGS_IN_ROW]
        if strips and strips % TAG_ROWS_ON_PAGE == 0:
            parts.append("\f")
        params = {f"{k}_{n}": v for n, tag in enumerate(chunk) for k, v in tag.items()}
        parts.append(("Строка", params, len(chunk)))
        strips += 1
    return parts


def render_price_tags(doc, form):
    """HTML ценників: кожна смуга — таблиця з `n` ценників у своєму макеті (`_tag_template(n)`)."""
    parts = form_parts(doc, form)
    html, row = [], []

    def flush():
        nonlocal html, row
        if row:
            count = row[0][2]
            html.append(mxl.render_fragment(_tag_template(count), [(name, params) for name, params, _n in row]))
            row = []

    for part in parts:
        if part == "\f":
            flush()
            html.append('<div class="mxl-page-break"></div>')
        else:
            flush()
            row.append(part)
    flush()
    tpl = c.template(TAG)
    css = mxl.page_css(tpl, None)
    reset = ".print-format{padding:0!important;margin:0!important;max-width:none!important;width:auto!important}"
    return f'<style>{css}{reset}</style><div class="mxl-doc">{"".join(html)}</div>'


def form_parts(doc, form):
    return {"price_tags": price_tag_parts, "labels": label_parts}[form](doc)


# ------------------------------------------------------------------ Етикетки
_EAN_L = ("0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011")
_EAN_G = ("0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111")
_EAN_R = ("1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100")
_EAN_FIRST = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")


def ean_modules(code):
    """Модулі (0/1) штрихкоду EAN-13 / EAN-8 (1С друкує етикетки лише для цих типів, довідка обробки «Печать этикеток»)."""
    if len(code) == 13:
        pattern = _EAN_FIRST[int(code[0])]
        left = "".join((_EAN_L if kind == "L" else _EAN_G)[int(d)] for kind, d in zip(pattern, code[1:7], strict=True))
        right = "".join(_EAN_R[int(d)] for d in code[7:])
    else:
        left = "".join(_EAN_L[int(d)] for d in code[:4])
        right = "".join(_EAN_R[int(d)] for d in code[4:])
    return "101" + left + "01010" + right + "101"


def ean_svg(code, module_mm=0.33, height_mm=14):
    bars = ean_modules(code)
    rects = "".join(f'<rect x="{i}" y="0" width="1" height="{height_mm / module_mm:.1f}"/>'
        for i, ch in enumerate(bars) if ch == "1")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{len(bars) * module_mm:.2f}mm" height="{height_mm}mm" '
            f'viewBox="0 0 {len(bars)} {height_mm / module_mm:.1f}" preserveAspectRatio="none" shape-rendering="crispEdges">{rects}</svg>')


def label_rows(doc):
    """1С `НапечататьЭтикеткиИзДокумента`: рядки «Товары» з внутрішнім з'єднанням зі штрихкодами за номенклатурою і
    характеристикою; штрихкоди — EAN-13 / EAN-8. Рядок без штрихкоду пропускається. Кількість етикеток — кількість у
    рядку документа (округлена вгору)."""
    out = []
    for r in doc.get("inventory") or []:
        if not r.get("item"):
            continue
        found = frappe.get_all("Item Barcode", filters={"item": r.item, "barcode_type": ["in", ["ean13", "ean8"]]},
            fields=["barcode", "item_variant"], order_by="creation")
        found.sort(key=lambda b: (b.item_variant or "") != (r.get("item_variant") or ""))
        found = [b for b in found if not b.item_variant or b.item_variant == r.get("item_variant")]
        if found:
            out.append(frappe._dict(row=r, barcode=found[0].barcode, copies=int(-(-flt(r.get("qty")) // 1)) or 1))
    return out


def label_parts(doc):
    return [("Этикетка", {"row": g.row, "barcode": g.barcode, "copies": g.copies}) for g in label_rows(doc)]


def render_labels(doc, form):
    """Етикетка: найменування (+ характеристика), штрихкод EAN і його цифри. Макета етикетки у вивантаженні 1С немає
    (формується COM-компонентою друку штрихкодів), тому розмітка — проста: 60 × 30 мм."""
    cells = []
    for _name, p in label_parts(doc):
        title = frappe.utils.escape_html(_item_title(p["row"].item) + _variant_suffix(p["row"].get("item_variant")))
        for _ in range(p["copies"]):
            cells.append(f'<div class="bo-label"><div class="bo-label-title">{title}</div>'
                f'{ean_svg(p["barcode"])}<div class="bo-label-code">{p["barcode"]}</div></div>')
    style = (".bo-label{display:inline-block;width:60mm;height:30mm;box-sizing:border-box;padding:1.5mm;overflow:hidden;"
        "border:1px dashed #999;text-align:center;font:8pt Arial,sans-serif;page-break-inside:avoid}"
        ".bo-label-title{height:8mm;overflow:hidden;font-weight:bold}.bo-label-code{letter-spacing:1px}")
    return f'<style>{style}</style><div class="mxl-doc">{"".join(cells)}</div>'


# ------------------------------------------------------------------ 1-ТН (Переміщення товарів)
def _unit_title(unit):
    return ((frappe.db.get_value("Business Unit", unit, "title") if unit else None) or unit or "").strip()


def _unit_address(unit):
    """Пункт завантаження / розвантаження: склад і його адреса."""
    if not unit:
        return ""
    address = (frappe.db.get_value("Business Unit", unit, "address") or "").strip()
    return ", ".join(p for p in (_unit_title(unit), address) if p)


def ttn_parts(doc):
    """Обробка `ПечатьТТН` (макет ТТН2024): Шапка, розрив сторінки, ЗаголовокТаблицы, Строка × N, Всего, Подписи,
    ПогрузочныеОперации. Код форми обробки (діалог перевезення) у вивантаженні відсутній: вантажовідправник і одержувач —
    організація документа, пункти — склади відправник і одержувач, реквізити перевезення порожні для заповнення від руки;
    ціна й сума — роздрібні (рядки «Переміщення» з роздрібною ціною)."""
    from beeone_app.inventory.storekeeper_prints import (
        _mass_t,
        _organization_description,
        number_for_print,
        number_in_words,
        number_in_words_whole,
    )

    rows = []
    for r in doc.get("inventory") or []:
        if not r.get("item"):
            continue
        rows.append({"row": r, "item": r.item, "qty": flt(r.get("qty")), "price": flt(r.get("retail_price")),
            "sum": flt(r.get("retail_amount")) or flt(r.get("retail_price")) * flt(r.get("qty")), "mass": _mass_t(r)})
    total_qty = sum(r["qty"] for r in rows)
    total_sum = sum(r["sum"] for r in rows)
    total_mass = sum(r["mass"] for r in rows)
    d = getdate(doc.posting_date)
    organization = _organization_description(doc.get("organization"))
    description = f"Переміщення товарів №{number_for_print(doc)} від {d.strftime('%d.%m.%Y')}р."
    head = {
        "НомерДокумента": number_for_print(doc),
        "ДатаДокумента": f'"{d.day:02d}" {c.MONTHS[d.month - 1]} {d.year} року',
        "ГрузоотправительПредставление": organization,
        "ГрузополучательПредставление": organization,
        "ПунктПогрузки": _unit_address(doc.get("warehouse_from")),
        "ПунктРазгрузки": _unit_address(doc.get("warehouse_to")),
        "КоличествоМестПрописью": number_in_words_whole(total_qty),
        "ВидПеревозки": "Вантажні",
        "Масса": total_mass,
        "ОтпущеноНаСуммуПрописью": number_in_words(total_sum) if total_sum else "",
        "СуммаНДС": "",
    }
    parts = [("Шапка", head), "\f", ("ЗаголовокТаблицы", {})]
    for i, r in enumerate(rows, 1):
        parts.append(("Строка", {"НомерСтроки": i, "ТоварНаименование": _item_title(r["item"]),
            "БазоваяЕдиницаНаименование": _uom_title(r["row"]), "Количество": r["qty"],
            "Цена": r["price"] or "", "Сумма": r["sum"] or "", "ВидУпаковки": "індивідуальна",
            "ДокументыСопровождения": description, "Масса": r["mass"]}))
    parts += [("Всего", {"ИтогоКоличество": total_qty, "ИтогоСуммаСНДС": total_sum or "", "ИтогоМасса": total_mass}),
        ("Подписи", {}), ("ПогрузочныеОперации", {})]
    return parts


# ------------------------------------------------------------------ Бланк товарного наповнення, склад відправник / одержувач
def _blank_for(doc, sender):
    """`НапечататьИзДокумента(Док, "БланкОтправитель" / "БланкПолучатель")`: склад — склад-відправник / склад-одержувач
    (`СкладОтправитель` / `СкладПолучатель`), місце зберігання рядка — комірка відправника / одержувача."""
    unit = doc.get("warehouse_from" if sender else "warehouse_to")
    bin_field = "bin_from" if sender else "bin_to"
    proxy = frappe._dict(doc.as_dict())
    proxy.doctype, proxy.name, proxy.warehouse = doc.doctype, doc.name, unit
    proxy.inventory = [frappe._dict({**r.as_dict(), "bin": r.get(bin_field)}) for r in doc.get("inventory") or []]
    return blank_parts(proxy)


def blank_sender_parts(doc):
    return _blank_for(doc, True)


def blank_receiver_parts(doc):
    return _blank_for(doc, False)


FORMS = {
    "price_tags": (price_tag_parts, TAG, None),
    "serial_list_stock": (serial_list_parts, SERIAL_LIST, None),
    "stock_transfer_ttn": (ttn_parts, TTN, TTN_PAGE),
    "stock_transfer_blank_sender": (blank_sender_parts, BLANK_TEMPLATE, None),
    "stock_transfer_blank_receiver": (blank_receiver_parts, BLANK_TEMPLATE, None),
}


# форми з власним малюванням (`onec_forms.renderers`): ценники — смуги з макета «Ценник», етикетки — без макета 1С
RENDERERS = {"price_tags": render_price_tags, "labels": render_labels}


def print_main_formats():
    """Основна форма документів закупівель і складу (хук `print_main_formats`, меню «Друк» відкриває її першою): нові
    форми «… (1С)» T-3066 не повинні випереджати основну форму за назвою (`company/printing.py: main_format`)."""
    return {
        "Purchase Receipt": "Прибуткова накладна (1С)",
        "Supplier Order": "Замовлення постачальнику (1С)",
        "Supplier Return": "Повернення постачальнику (1С)",
        "Stock Transfer": "Переміщення товарів (1С)",
        "Stock Surplus": "Оприбуткування товарів (1С)",
        "Stock Write-off": "Списання товарів (1С)",
        "Stock Count": "Акт інвентаризації товарів на складі (1С)",
    }
