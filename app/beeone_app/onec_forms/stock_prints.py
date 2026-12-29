# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Форми УТП 1.2.76.1, спільні для документів закупівель і складу (T-3066): «Список серійних номерів»
(`УчетСерийныхНомеров.ПечатьСерийныхНомеров`), «Цінники на товари» (обробка `ПечатьЦенников`), «Етикетки»
(`УправлениеРозничнойТорговлей.НапечататьЭтикеткиИзДокумента`), «1-ТН» переміщення (обробка `ПечатьТТН`) і «Бланк товарного
наповнення, склад відправник / одержувач» (`ПечатьРаскладкиНоменклатурыПоМестамХранения`).

Джерела: `DataProcessors/ПечатьТТН/Forms/Форма/Ext/Module.bsl` (`ЗаполнитьТТН2019/2024`, `ПечатьТТН_ПеремещениеТоваров`),
`DataProcessors/ПечатьЭтикеток/Forms/Форма/Ext/Module.bsl` (`Печать`) і загальний макет «Этикетка».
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
TAG_NAME_LENGTH = 30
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
    organization = frappe.db.get_value("Organization", doc.get("organization"), "full_name") or ""
    title = frappe.db.get_value("Organization", doc.get("organization"), "title") or ""
    if not organization or len(organization) > TAG_NAME_LENGTH:  # the cell of the tag has one line, 62 mm
        organization = title or organization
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
    # the strip of the tags, not one tag, is what has to fit the page
    counts = [part[2] for part in parts if part != "\f"]
    strip = max((mxl.width_mm(sum(_tag_template(n).column_sets[mxl.ZERO_UUID].widths)) for n in counts), default=None)
    css = mxl.page_css(tpl, None, strip)
    reset = ".print-format{padding:0!important;margin:0!important;max-width:none!important;width:auto!important}"
    # a long name of the organization is cut at the edge of its tag, it does not run over the next one
    clip = ".mxl-doc .mxl-c{overflow:hidden;max-width:58mm}"
    return f'<style>{css}{clip}{reset}</style><div class="mxl-doc">{"".join(html)}</div>'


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


def _valid_barcode(code, kind):
    """1С `РаботаСТорговымОборудованием.ПроверитьШтрихКод`: довжина й контрольна цифра EAN-13 / EAN-8."""
    if not code or not code.isdigit() or len(code) != (13 if kind == "ean13" else 8):
        return False
    body, check = code[:-1], int(code[-1])
    total = sum(int(d) * (3 if i % 2 == (1 if kind == "ean13" else 0) else 1) for i, d in enumerate(body))
    return (10 - total % 10) % 10 == check


def _row_unit(row):
    """Одиниця рядка в одиницях довідника «Одиниці виміру» (1С `ЕдиницаИзмерения` регістра штрихкодів)."""
    if row.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", row.uom, "uom")
    return row.get("uom") or frappe.db.get_value("Item", row.item, "stock_uom")


def label_rows(doc):
    """1С `НапечататьЭтикеткиИзДокумента`: рядки «Товары» з внутрішнім з'єднанням з регістром штрихкодів за номенклатурою,
    одиницею, характеристикою й серією (рядок без штрихкоду не потрапляє в друк). Друк (`Печать` форми обробки): тип коду
    EAN-13 / EAN-8 з перевіркою контрольної цифри — інакше «штрихкод не заданий або має невірний формат» і позиція
    пропускається; етикеток — `Количество` рядка (цикл `Для Копий = 1 По Количество` — цілі копії)."""
    out = []
    for r in doc.get("inventory") or []:
        if not r.get("item"):
            continue
        for b in frappe.get_all("Item Barcode", filters={"item": r.item, "uom": _row_unit(r)},
                fields=["barcode", "barcode_type", "item_variant", "batch"], order_by="creation"):
            if (b.item_variant or None) == (r.get("item_variant") or None) and (b.batch or None) == (r.get("batch") or None):
                if b.barcode_type in ("ean13", "ean8") and _valid_barcode(b.barcode, b.barcode_type):
                    out.append(frappe._dict(row=r, barcode=b.barcode, copies=int(flt(r.get("qty")))))
                break
    return out


def label_parts(doc):
    return [("Этикетка", {"row": g.row, "barcode": g.barcode, "copies": g.copies}) for g in label_rows(doc)]


# Налаштування за замовчуванням форми обробки (`ПриОткрытии`): формат «А4», етикетка 38 × 20, 5 колонок × 19 рядків на
# сторінці; висота рядка в 1С (`ВысотаЭтикетки * 2.65`) — умовні одиниці, на А4 вісімнадцять рядків — 14,5 мм.
LABEL_WIDTH_MM, LABEL_HEIGHT_MM = 38, 14.5
LABEL_COLUMNS, LABEL_ROWS_ON_PAGE = 5, 19
LABEL_SHARES = (0.3, 0.5, 0.2)  # найменування, штрихкод, ціна: `ВысотаЭтикетки * 2.65 * 0.3 / 0.5 / 0.2`


def render_labels(doc, form):
    """Етикетки за загальним макетом «Этикетка» (область 4 рядки × 2 колонки: «Номенклатура», «ОбластьШтрихкод» із
    малюнком штрихкоду, «Цена»; праві й нижні границі) і `Печать` форми обробки: A4, колонками по 5, 19 рядків на сторінці.
    Ціна не друкується: документи викликають `НапечататьЭтикеткиИзДокумента` без колонки ціни (`ПечататьЦену = Ложь`)."""
    cells = []
    for _name, p in label_parts(doc):
        row = p["row"]
        series = []
        if row.get("item_variant"):
            series.append(frappe.db.get_value("Item Variant", row.item_variant, "variant_name") or row.item_variant)
        if row.get("batch"):
            series.append(frappe.db.get_value("Item Batch", row.batch, "batch_no") or row.batch)
        title = (frappe.db.get_value("Item", row.item, "item_name") or row.item).strip()
        title = frappe.utils.escape_html(title + (f" ({'; '.join(series)})" if series else ""))
        height = [LABEL_HEIGHT_MM * share for share in LABEL_SHARES]
        for _ in range(p["copies"]):
            cells.append(
                f'<td class="bo-label"><div class="bo-label-title" style="height:{height[0]:.2f}mm">{title}</div>'
                f'<div class="bo-label-code" style="height:{height[1]:.2f}mm">{ean_svg(p["barcode"], height_mm=height[1] - 2.5)}'
                f'<div class="bo-label-digits">{p["barcode"]}</div></div><div style="height:{height[2]:.2f}mm"></div></td>')
    rows = []
    for start in range(0, len(cells), LABEL_COLUMNS):
        chunk = cells[start:start + LABEL_COLUMNS]
        chunk += ['<td class="bo-label bo-label-empty"></td>'] * (LABEL_COLUMNS - len(chunk))
        if rows and len(rows) % LABEL_ROWS_ON_PAGE == 0:
            rows.append('<tr class="bo-page-break"><td colspan="5"></td></tr>')
        rows.append(f"<tr>{''.join(chunk)}</tr>")
    style = (f".bo-labels{{border-collapse:collapse;table-layout:fixed}}.bo-label{{width:{LABEL_WIDTH_MM}mm;height:{LABEL_HEIGHT_MM}mm;"
        "box-sizing:border-box;padding:0 .5mm;overflow:hidden;text-align:center;vertical-align:top;border-right:.5pt solid #000;"
        "border-bottom:.5pt solid #000;font:7pt Arial,sans-serif}.bo-label-title{overflow:hidden;line-height:1.1}"
        ".bo-label-digits{font-size:6pt;line-height:1}.bo-page-break{page-break-after:always;height:0}"
        ".bo-page-break td{border:0;height:0;padding:0}")
    return f'<style>{style}</style><div class="mxl-doc"><table class="bo-labels">{"".join(rows)}</table></div>'


# ------------------------------------------------------------------ 1-ТН (Переміщення товарів)
# Завжди друкується нова форма 1-ТН (ТТН2024, `ЗаполнитьТТН2024`) для будь-якої дати документа: у 1С вибір залежить від
# налаштування `ДатаНачалаИспользованияФормыТТН2024`, у BeeOne налаштування й форми ТТН2019 немає (T-3069).


def ttn_parts(doc):
    """Обробка `ПечатьТТН`, `ПечатьТТН_ПеремещениеТоваров` → `ЗаполнитьТТН2024` (код форми з
    `Forms/Форма/Ext/Module.bsl`): номер «П<номер>»; вантажовідправник, вантажоодержувач — організація документа; рядки
    згруповані за номенклатурою, одиницею й характеристикою (сума кількостей, перший номер рядка), без ціни й суми (у
    `ЗаполнитьТТН2024` для переміщення сума = 0), кількість місць = ціла частина загальної кількості (+1 для дробу) словами,
    сума прописом — нуль. Реквізити перевезення (автомобіль, водій, причіп, перевізник, габарити, маса, пункти) — поля
    діалогу обробки; у «Переміщення запасів» таких полів немає — порожні."""
    from beeone_app.inventory.storekeeper_prints import number_for_print, number_in_words_whole

    rows, groups = [], {}
    for r in doc.get("inventory") or []:
        if not r.get("item"):  # 1С: рядок без номенклатури при друку пропускається
            continue
        key = (r.item, r.get("uom_doctype"), r.get("uom"), r.get("item_variant"), r.get("batch"))
        if key not in groups:
            groups[key] = frappe._dict(row=r, qty=0.0)
            rows.append(groups[key])
        groups[key].qty += flt(r.get("qty"))
    total_qty = sum(g.qty for g in rows)
    places = total_qty if int(total_qty) == total_qty else int(total_qty) + 1
    d = getdate(doc.posting_date)
    organization = c.organization_info(doc.get("organization"), None)
    date_text = f'"{d.day:02d}" {c.MONTHS[d.month - 1]} {d.year} року'
    party = c.describe(organization, "ПолноеНаименование,КодПоЕДРПОУ,КодПоДРФО")
    head = {
        "НомерДокумента": "П" + number_for_print(doc), "ДатаДокумента": date_text,
        "ГрузоотправительПредставление": party, "ГрузополучательПредставление": party,
        "КоличествоМестПрописью": number_in_words_whole(places),
        "ОтпущеноНаСуммуПрописью": c.amount_in_words(0, "UAH"),
    }
    parts = [("Шапка", head), "\f", ("ЗаголовокТаблицы", {})]
    for i, g in enumerate(rows, 1):
        parts.append(("Строка", {"НомерСтроки": i, "ТоварНаименование": _item_title(g.row.item),
            "БазоваяЕдиницаНаименование": _uom_title(g.row), "Количество": g.qty, "Цена": 0, "Сумма": 0}))
    parts += [("Всего", {"ИтогоКоличество": total_qty, "ИтогоСуммаСНДС": 0}), ("Подписи", {}), ("ПогрузочныеОперации", {})]
    return parts


def render_ttn(doc, form):
    return c.render(TTN, ttn_parts(doc), TTN_PAGE)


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
RENDERERS = {"price_tags": render_price_tags, "labels": render_labels, "stock_transfer_ttn": render_ttn}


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
