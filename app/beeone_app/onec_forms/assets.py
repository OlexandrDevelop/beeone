# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Основні засоби й МШП як у 1С УТП 1.2.76.1 (T-3068, docs/компанія/друковані-форми-1с.md): ОЗ-1, ОЗ-2, ОЗ-3 за даними
бухобліку й управлінського обліку (ВводВЭксплуатациюОС, ПеремещениеОС, МодернизацияОС, СписаниеОС), МШ-2, МШ-7, МШ-8,
М-11 (ПередачаМалоценкиВЭксплуатацию, СписаниеМалоценкиИзЭксплуатации).

Макети — `Template.xml` загальних макетів і макетів документів конфігурації, заповнення — перенесені процедури
`ПечатьОЗ1`, `ПечатьОЗ2`, `ПечатьОЗ3`, `ПечатьМШ2`, `ПечатьМШ7`, `ПечатьМШ8`, `ПечатьМ11`.

Реквізити, яких у BeeOne немає, лишаються порожніми: склад комісії (`ПолучитьСведенияОКомиссии`: голова й члени комісії
в ОЗ-1, ОЗ-3, МШ-8), «Затверджую» (1С його теж не заповнює), заводський номер і паспорт — з картки майна; «Підстава» й
«Через кого» М-11 (документів BeeOne немає таких реквізитів); `ЧтоНеВыполнено` / `ЧтоИзменилось` / дати модернізації
в ОЗ-2 (документ BeeOne «Модернізація майна» їх не ведe — як порожні реквізити 1С); ОЗ-1 для МШП (1С виводить лише
МНМА та бібліотечні фонди, а «Передача спецодягу в експлуатацію» BeeOne — тільки швидкозношувані предмети, тож форма
порожня «Немає даних»).
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.onec_forms import common as c
from beeone_app.onec_forms.payroll import PAGE_BREAK, c_short

OZ1 = "oz1.xml"
OZ2 = "oz2.xml"
OZ3 = "oz3.xml"
M11 = "m11.xml"
MSH2 = "msh2.xml"
MSH7 = "msh7.xml"
MSH8 = "msh8.xml"
INV_OPYS = "inv_opys.xml"
INV_ZVIRIALN = "inv_zvirialn.xml"
INV18 = "inv18.xml"
INV22 = "inv22.xml"
OZ9 = "oz9.xml"
LANDSCAPE = {"orientation": "landscape"}


# ------------------------------------------------------------------ спільне
def _currency():
    return frappe.db.get_single_value("BeeOne Settings", "accounting_currency") or "UAH"


def _title(doctype, name, field="title"):
    return ((frappe.db.get_value(doctype, name, field) if name else None) or "").strip()


def _short_person(employee):
    """«Прізвище І. О.» працівника (1С: Фамилия + " " + І + "." + " " + О + ".")."""
    if not employee:
        return "", ""
    full = c.person_position_name(employee=employee)
    return c_short(full.split()), _position_of(employee)


def _position_of(employee):
    """1С `РаботникиОрганизаций.СрезПоследних(Дата, Организация, Сотрудник)` → `Должность`."""
    position = frappe.db.get_value("Employee", employee, "position") if employee else None
    return _title("Position", position)


def _chief_accountant(doc):
    from beeone_app.company.responsible import get_responsible

    found = get_responsible(doc.organization, "chief_accountant", doc.posting_date) or {}
    return c_short((found.get("person_name") or "").split())


def _account_titles(asset):
    """(рахунок обліку, рахунок зносу) за групою майна: `ASSET_ACCOUNTS` проводок (Інструкція № 291: 10, 11, 13)."""
    from beeone_app.ledger.postings.assets import asset_accounts

    return asset_accounts(asset)


def _asset(asset):
    return frappe.db.get_value("Fixed Asset", asset, ["title", "full_name", "inventory_number", "serial_number",
        "manufacture_year", "passport", "asset_group"], as_dict=True) or frappe._dict()


def _balance(doc, asset):
    """(первісна вартість, знос) майна в регістрі «Майно» до документа (1С: `СрезПоследних` до моменту документа)."""
    row = frappe.db.sql(
        """select coalesce(sum(cost), 0), coalesce(sum(depreciation), 0) from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date <= %s and not (registrar_type = %s and registrar = %s)""",
        (doc.organization, asset, getdate(doc.posting_date), doc.doctype, doc.name))[0]
    return flt(row[0]), flt(row[1])


def _commissioning_date(doc, asset):
    """1С `СостоянияОС` «Введено в експлуатацію» → `ДатаСостояния`."""
    rows = frappe.get_all("Asset Acquisition Item", filters={"asset": asset, "parenttype": "Asset Acquisition",
        "docstatus": ["<", 2]}, fields=["commissioning_date", "parent"], order_by="creation desc", limit=1)
    return getdate(rows[0].commissioning_date) if rows and rows[0].commissioning_date else None


def _mol(doc, asset):
    """1С `МестонахождениеОС.МОЛ.Код` / `Местонахождение`: матеріально відповідальна особа й підрозділ майна в регістрі."""
    from beeone_app.assets.asset_movements import current_dimensions

    department, responsible = current_dimensions(doc, asset)
    code = frappe.db.get_value("Employee", responsible, "employee_number") if responsible else ""
    return code or "", _title("Business Unit", department), responsible


def _year(asset_row):
    """1С `ДатаВыпуска` (рік випуску) — текстом, без розділювача тисяч."""
    return str(asset_row.get("manufacture_year") or "")


def _oz_header(doc, info, accounting):
    """Спільні параметри шапки ОЗ: «Організація» («Управлінський облік» для управлінської форми), ЕДРПОУ, № і дата акта."""
    return {
        "Организация": (info.get("ПолноеНаименование") or "") if accounting else "Управлінський облік",
        "ЕДРПОУ": (info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "") if accounting else "",
        "НомерАкта": c.number_for_print(doc),
        "ДатаАкта": getdate(doc.posting_date),
        "Валюта": _currency(),
        "ГлавныйБухгалтер": _chief_accountant(doc),
    }


def _empty(template_name):
    return [("НетДанных", {})]


# ------------------------------------------------------------------ ОЗ-1: введення в експлуатацію (ВводВЭксплуатациюОС)
def _credit_account(doc, row):
    """1С `СчетУчетаБУВнеоборотногоАктива`: рахунок, з якого введено: капітальні інвестиції (152…), запаси або надлишок."""
    from beeone_app.ledger.postings.purchases import investment_account

    if doc.operation_kind == "from_investments":
        return investment_account(row.asset)
    if doc.operation_kind == "surplus":
        return "719"
    from beeone_app.ledger.resolver import account_for

    return account_for("stock", doc.organization, obj=row.item, warehouse=doc.get("warehouse")).account if row.item else ""


def oz1_acquisition_parts(doc):
    """1С `ПечатьОЗ1` (ВводВЭксплуатациюОС): одна форма ОЗ-1 на кожен основний засіб документа."""
    info = c.organization_info(doc.organization)
    parts = []
    taker, taker_position = _short_person(doc.get("responsible"))
    for row in doc.assets or []:
        asset = _asset(row.asset)
        mol = frappe.db.get_value("Employee", doc.get("responsible"), "employee_number") if doc.get("responsible") else ""
        if parts:
            parts.append(PAGE_BREAK)
        parts.append(("ОЗ1", {
            **_oz_header(doc, info, True),
            "КодМОЛа": mol or "", "ВидОперации": "Введення в експлуатацію",
            "СдалоПодразделение": "", "ПринялоПодразделение": _title("Business Unit", doc.get("department")),
            "СчетДт": _account_titles(row.asset)[0], "СчетКт": _credit_account(doc, row),
            "ПервоначальнаяСтоимость": flt(row.cost), "ИнвентарныйНомер": asset.get("inventory_number") or "",
            "ЗаводскойНомер": asset.get("serial_number") or "", "ГодВыпуска": _year(asset),
            "ДатаВвода": getdate(doc.posting_date), "НомерПаспорта": "",
            "НаименованиеОС": asset.get("full_name") or asset.get("title") or row.asset,
            "ПолучилДолжность": taker_position, "ПолучилФИО": taker, "СдалДолжность": "", "СдалФИО": "",
        }))
    return parts or _empty(OZ1)


# ------------------------------------------------------------------ ОЗ-1: внутрішнє переміщення (ПеремещениеОС)
def _oz1_transfer(doc, accounting):
    """1С `ПечатьОЗ1(ПечатьПоДаннымУпрУчета)` (ПеремещениеОС): «Внутр. переміщення»; управлінська форма — без рахунків."""
    info = c.organization_info(doc.organization)
    parts = []
    for row in doc.assets or []:
        asset = _asset(row.asset)
        cost, _wear = _balance(doc, row.asset)
        mol, place, _resp = _mol(doc, row.asset)
        giver, giver_position = _short_person(row.get("responsible_from"))
        taker, taker_position = _short_person(row.get("responsible_to") or doc.get("responsible_to"))
        account = _account_titles(row.asset)[0]
        params = {
            **_oz_header(doc, info, accounting),
            "КодМОЛа": frappe.db.get_value("Employee", row.get("responsible_from"), "employee_number") or mol,
            "ВидОперации": "Внутр. перемі-\nщення",
            "СдалоПодразделение": _title("Business Unit", row.get("department_from")) or place,
            "ПринялоПодразделение": _title("Business Unit", row.get("department_to") or doc.get("department_to")),
            "ПервоначальнаяСтоимость": cost, "ИнвентарныйНомер": asset.get("inventory_number") or "",
            "ЗаводскойНомер": asset.get("serial_number") or "", "ГодВыпуска": _year(asset),
            "ДатаВвода": _commissioning_date(doc, row.asset), "НомерПаспорта": "",
            "НаименованиеОС": asset.get("full_name") or asset.get("title") or row.asset,
            "ПолучилДолжность": taker_position, "ПолучилФИО": taker, "СдалДолжность": giver_position, "СдалФИО": giver,
        }
        if accounting:
            params.update({"СчетДт": account, "СчетКт": account})
        if parts:
            parts.append(PAGE_BREAK)
        parts.append(("ОЗ1", params))
    return parts or _empty(OZ1)


def oz1_transfer_management_parts(doc):
    return _oz1_transfer(doc, False)


def oz1_transfer_accounting_parts(doc):
    return _oz1_transfer(doc, True)


# ------------------------------------------------------------------ ОЗ-3: списання (СписаниеОС)
DISPOSAL_ACCOUNTS = {"write_off": "976", "free_transfer": "976", "shortage": "947", "sale": "286"}  # Інструкція № 291


def _oz3(doc, accounting):
    """1С `ПечатьОЗ3(ПечатьПоДаннымУпрУчета)` (СписаниеОС): «Списання», залишкова вартість, знос, причина списання."""
    info = c.organization_info(doc.organization)
    parts = []
    for row in doc.assets or []:
        asset = _asset(row.asset)
        cost, wear = flt(row.cost), flt(row.depreciation_before) + flt(row.final_depreciation)
        if not cost:  # чернетка: вартість і знос з регістра до документа
            cost, wear = _balance(doc, row.asset)
        residual = flt(row.residual_value) or cost - wear  # як СМ-2/СМ-3 проводок (postings/assets.py `_residual`)
        _mol_code, place, _resp = _mol(doc, row.asset)
        cost_account, wear_account = _account_titles(row.asset)
        params = {
            **_oz_header(doc, info, accounting),
            "ВидОперации": "Списання", "СдалоПодразделение": _title("Business Unit", row.get("department")) or place,
            "ОстаточнаяСтоимость": residual, "Амортизация": wear,
            "ИнвентарныйНомер": asset.get("inventory_number") or "", "ЗаводскойНомер": asset.get("serial_number") or "",
            "ГодВыпуска": _year(asset), "ДатаВвода": _commissioning_date(doc, row.asset),
            "НаименованиеОС": asset.get("full_name") or asset.get("title") or row.asset,
            "ПричинаСписания": doc.get("reason") or "", "КодПричины": "",
        }
        if accounting:
            params.update({"СчетДт": DISPOSAL_ACCOUNTS.get(doc.operation_kind, "976"), "СчетКт": cost_account,
                "КодСчетаИАналитикиПоАмортизации": wear_account or ""})
        if parts:
            parts.append(PAGE_BREAK)
        parts.append(("ОЗ3", params))
    return parts or _empty(OZ3)


def oz3_management_parts(doc):
    return _oz3(doc, False)


def oz3_accounting_parts(doc):
    return _oz3(doc, True)


# ------------------------------------------------------------------ ОЗ-2: модернізація (МодернизацияОС)
def _oz2(doc, accounting):
    """1С `ПечатьОЗ2(ПечатьПоДаннымУпрУчета)` (МодернизацияОС): сума модернізації (ремонт — окремо в 1С за `ВидУлучшения`;
    «Модернізація майна» BeeOne лише збільшує вартість), рахунок обліку, підрозділ."""
    info = c.organization_info(doc.organization)
    asset = _asset(doc.asset)
    mol, place, responsible = _mol(doc, doc.asset)
    cost_account, _wear = _account_titles(doc.asset)
    taker, taker_position = _short_person(responsible)
    params = {
        "Организация": (info.get("ПолноеНаименование") or "") if accounting else "Управлінський облік",
        "ЕДРПОУ": (info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "") if accounting else "",
        "НомерАкта": c.number_for_print(doc), "ДатаАкта": getdate(doc.posting_date),
        "ВидОперации": "Модернізація", "КодМОЛа": mol, "Подразделение": place,
        "СуммаМодернизацииИРемонта": flt(doc.amount), "СуммаМодернизации": flt(doc.amount), "СуммаРемонта": 0,
        "ИнвентарныйНомер": asset.get("inventory_number") or "", "ЗаводскойНомер": asset.get("serial_number") or "",
        "ОсновноеСредствоНаименование": asset.get("full_name") or asset.get("title") or doc.asset,
        "ПринялДолжность": taker_position, "Принял": taker, "СдалДолжность": "", "Сдал": "",
    }
    if accounting:
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account

        params.update({"СчетДт": cost_account, "СчетКт": investment_account(doc.asset),
            "ГлавныйБухгалтер": _chief_accountant(doc)})
    return [("ОЗ2", params)]


def oz2_management_parts(doc):
    return _oz2(doc, False)


def oz2_accounting_parts(doc):
    return _oz2(doc, True)


# ------------------------------------------------------------------ МШП: МШ-2, МШ-7, М-11 (ПередачаМалоценкиВЭксплуатацию)
def _items(doc):
    return [r for r in (doc.get("items") or []) if r.item]


def _item_data(row):
    """1С `Номенклатура.НаименованиеПолное`, `.Код`, базова одиниця (назва і код)."""
    from beeone_app.onec_forms.sales import _item_title

    item = frappe.db.get_value("Item", row.item, ["item_code", "stock_uom"], as_dict=True) or frappe._dict()
    uom = row.get("uom") or item.get("stock_uom")
    return {"МатериалНаименование": _item_title(row.item), "НоменклатурныйНомер": item.get("item_code") or row.item,
        "ЕдиницаИзмеренияКод": frappe.db.get_value("UOM", uom, "code") if uom else "",
        "ЕдиницаИзмеренияНаименование": (frappe.db.get_value("UOM", uom, "symbol") or frappe.db.get_value("UOM", uom, "uom_name")
            or uom or "") if uom else ""}


def _recipient(doc):
    """Отримувач МШП: працівник (прізвище, ім'я, по батькові; ПІБ скорочено; табельний номер, посада) або підрозділ."""
    if doc.get("employee") and (doc.get("recipient_type") in (None, "employee") or doc.doctype != "Special Wear Issue"):
        full = c.person_position_name(employee=doc.employee)
        number = frappe.db.get_value("Employee", doc.employee, "employee_number") or ""
        return {"name": full, "short": c_short(full.split()), "number": number, "position": _position_of(doc.employee)}
    name = _title("Business Unit", doc.get("department"))
    return {"name": name, "short": name, "number": "", "position": ""}


def _wear_header(doc, info):
    return {"ПредставлениеОрганизации": info.get("ПолноеНаименование") or "",
        "КодПоЕДРПОУ": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "",
        "НомерДокумента": c.number_for_print(doc), "ДатаДокумента": getdate(doc.posting_date),
        "Подразделение": _title("Business Unit", doc.get("department"))}


def msh2_parts(doc):
    """1С `ПечатьМШ2` (ПередачаМалоценкиВЭксплуатацию): особова картка видачі — шапка отримувача, рядки без вартості."""
    info = c.organization_info(doc.organization)
    who = _recipient(doc)
    parts = [("Шапка", {"ПредставлениеОрганизации": info.get("ПолноеНаименование") or "",
        "КодПоЕДРПОУ": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "", "Сотрудник": who["name"],
        "Должность": who["position"], "ПредставлениеПодразделения": _title("Business Unit", doc.get("department")),
        "ТабельныйНомер": who["number"]})]
    for row in _items(doc):
        data = _item_data(row)
        parts.append(("Строка", {"МатериалНаименование": data["МатериалНаименование"].strip(),
            "НоменклатурныйНомер": data["НоменклатурныйНомер"], "ДатаДокумента": getdate(doc.posting_date),
            "Количество": flt(row.quantity), "СрокСлужбы": doc.get("useful_life_months") or ""}))
    return parts if _items(doc) else _empty(MSH2)


def msh7_parts(doc):
    """1С `ПечатьМШ7` (ПередачаМалоценкиВЭксплуатацию): відомість обліку видачі, за номенклатурою й працівником."""
    info = c.organization_info(doc.organization)
    who = _recipient(doc)
    head = _wear_header(doc, info)
    head["КодОперации"] = "Передача в эксплуатацію"
    parts = [("Шапка", head)]
    for n, row in enumerate(_items(doc), 1):
        data = _item_data(row)
        parts.append(("Строка", {"НомерПП": n, "Сотрудник": who["name"], "ТабельныйНомер": who["number"],
            **{k: data[k] for k in ("МатериалНаименование", "НоменклатурныйНомер", "ЕдиницаИзмеренияКод",
                "ЕдиницаИзмеренияНаименование")}, "Количество": flt(row.quantity),
            "ДатаДокумента": getdate(doc.posting_date), "СрокСлужбы": doc.get("useful_life_months") or ""}))
    parts.append(("Подвал", {"МОЛ": _short_person(doc.get("responsible"))[0] if doc.get("responsible") else ""}))
    return parts if _items(doc) else _empty(MSH7)


def _m11(doc, who, rows, title_code, posted):
    """1С `ПечатьМ11`: вимога-накладна на одного отримувача; ціна й вартість — лише в проведеного документа."""
    info = c.organization_info(doc.organization)
    parts = [("Шапка", {"ПредставлениеОрганизации": info.get("ПолноеНаименование") or "",
        "КодПоЕДРПОУ": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "",
        "НомерДокумента": c.number_for_print(doc), "ДатаДокумента": getdate(doc.posting_date),
        "КодОперации": title_code, "Основание": "", "Кому": who["name"], "ЧерезКого": "", "Валюта": _currency()}),
        ("Номера", {})]
    total_qty, total = 0.0, 0.0
    account = doc.get("expense_account") or ""
    for data, qty, cost in rows:
        params = {**{k: data[k] for k in ("МатериалНаименование", "НоменклатурныйНомер", "ЕдиницаИзмеренияКод",
            "ЕдиницаИзмеренияНаименование")}, "СчетПередачи": account, "Количество": qty}
        if posted and qty:
            params.update({"Цена": round(cost / qty, 2), "Стоимость": cost})
            total += cost
        total_qty += qty
        parts.append(("Строка", params))
    footer = {"ИтогоКоличествоПрописью": mxl_words(len(rows)), "ОтпускРазрешил": "",
        "ГлавныйБухгалтер": _chief_accountant(doc), "Отпустил": "", "Получил": who["short"]}
    if posted:
        footer["ИтогоСуммаПрописью"] = c.amount_in_words(total, _currency())
    parts.append(("Подвал", footer))
    return parts


def mxl_words(number):
    """1С `ЧислоПрописью(N, "Л=uk_UA;НП=Ложь;НД=Ложь")`: кількість найменувань словами («один», «два», …)."""
    words = ["нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять", "десять", "одинадцять",
        "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять", "шістнадцять", "сімнадцять", "вісімнадцять",
        "дев'ятнадцять", "двадцять"]
    return words[number] if number < len(words) else str(number)


def m11_issue_parts(doc):
    """1С `ПечатьМ11` (ПередачаМалоценкиВЭксплуатацию): «Передача в експлуатацію»."""
    posted = int(doc.docstatus or 0) == 1
    rows = [(_item_data(r), flt(r.quantity), flt(r.cost)) for r in _items(doc)]
    if not rows:
        return _empty(M11)
    return _m11(doc, _recipient(doc), rows, "Передача в експлуатацію", posted)


# ------------------------------------------------------------------ МШП: МШ-8, МШ-7, М-11 (СписаниеМалоценкиИзЭксплуатации)
def _writeoff_lots(doc):
    """Рядки списання: номенклатура, дата надходження в експлуатацію, строк служби, кількість і вартість (з розподілу
    партій проведеного документа; 1С — оборот рахунку «Малоцінні активи в експлуатації» `Хозрасчетный.ОборотыДтКт`)."""
    lots = []
    for a in doc.get("allocations") or []:
        in_use = frappe.db.get_value("Special Wear In Use", {"issue_line": a.issue_line, "direction": "receipt"},
            ["posting_date", "useful_life_months"], as_dict=True) or frappe._dict()
        lots.append((a.item, flt(a.quantity), flt(a.cost), in_use.get("posting_date"), in_use.get("useful_life_months")))
    if lots:
        return lots
    return [(r.item, flt(r.quantity), 0.0, None, None) for r in _items(doc)]


def msh8_parts(doc):
    """1С `ПечатьМШ8` (СписаниеМалоценкиИзЭксплуатации): акт на списання; «Металобрухт» — склад комісії порожній."""
    info = c.organization_info(doc.organization)
    posted = int(doc.docstatus or 0) == 1
    lots = _writeoff_lots(doc)
    if not lots:
        return _empty(MSH8)
    head = _wear_header(doc, info)
    head.update({"КодОперации": "Списання", "Валюта": _currency()})
    parts = [("Шапка", head)]
    total_qty = 0.0
    for item, qty, cost, date, life in lots:
        data = _item_data(frappe._dict(item=item, uom=None))
        params = {**{k: data[k] for k in ("МатериалНаименование", "НоменклатурныйНомер", "ЕдиницаИзмеренияКод",
            "ЕдиницаИзмеренияНаименование")}, "СчетПередачи": "", "ДатаПоступления": getdate(date) if date else None,
            "СрокСлужбы": life or "", "Количество": qty}
        if posted and qty:
            params.update({"Цена": round(cost / qty, 2), "Стоимость": cost})
        total_qty += qty
        parts.append(("Строка", params))
    parts.append(("Подвал", {"ИтогоКоличествоПрописью": mxl_words(int(total_qty)) if total_qty == int(total_qty)
        else str(total_qty)}))
    parts.append(("Металлолом", {"Валюта": _currency()}))
    return parts


def msh7_writeoff_parts(doc):
    """1С `ПечатьМШ7` (СписаниеМалоценкиИзЭксплуатации): відомість обліку за працівником, що здає."""
    info = c.organization_info(doc.organization)
    who = _recipient(doc)
    lots = _writeoff_lots(doc)
    if not lots:
        return _empty(MSH7)
    head = _wear_header(doc, info)
    head["КодОперации"] = "Списання"
    parts = [("Шапка", head)]
    for n, (item, qty, _cost, date, life) in enumerate(lots, 1):
        data = _item_data(frappe._dict(item=item, uom=None))
        parts.append(("Строка", {"НомерПП": n, "Сотрудник": who["name"], "ТабельныйНомер": who["number"],
            **{k: data[k] for k in ("МатериалНаименование", "НоменклатурныйНомер", "ЕдиницаИзмеренияКод",
                "ЕдиницаИзмеренияНаименование")}, "Количество": qty,
            "ДатаДокумента": getdate(date) if date else getdate(doc.posting_date), "СрокСлужбы": life or ""}))
    parts.append(("Подвал", {"МОЛ": ""}))
    return parts


def m11_writeoff_parts(doc):
    """1С `ПечатьМ11` (СписаниеМалоценкиИзЭксплуатации): «Списання» з відпуском із експлуатації."""
    posted = int(doc.docstatus or 0) == 1
    rows = []
    for item, qty, cost, _date, _life in _writeoff_lots(doc):
        rows.append((_item_data(frappe._dict(item=item, uom=None)), qty, cost))
    if not rows:
        return _empty(M11)
    return _m11(doc, _recipient(doc), rows, "Списання", posted)


def oz3_writeoff_parts(doc):
    """1С `ПечатьОЗ3` (СписаниеМалоценкиИзЭксплуатации): виводить лише МНМА й бібліотечні фонди; «Списання спецодягу»
    BeeOne — швидкозношувані предмети, тож форма порожня («Немає даних»), як у 1С при відсутності таких рядків."""
    return _empty(OZ3)


def oz1_issue_parts(doc):
    """1С `ПечатьОЗ1` (ПередачаМалоценкиВЭксплуатацию): лише МНМА й бібліотечні фонди — у спецодязі BeeOne їх немає."""
    return _empty(OZ1)


# ------------------------------------------------------------------ Інвентаризація ОС (ИнвентаризацияОС)
_UNITS = ["нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять", "десять", "одинадцять",
    "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять", "шістнадцять", "сімнадцять", "вісімнадцять", "дев'ятнадцять"]
_TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев'яносто"]
_HUNDREDS = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот", "вісімсот", "дев'ятсот"]


def number_words(number):
    """1С `ЧислоПрописью(N, "Л=uk_UA;НП=Ложь;НД=Ложь")` для 0…999 (чоловічий рід; «одна/дві» не потрібні)."""
    n = int(number)
    if n < 20:
        return _UNITS[n]
    if n < 100:
        return (_TENS[n // 10] + (" " + _UNITS[n % 10] if n % 10 else "")).strip()
    if n < 1000:
        rest = number_words(n % 100) if n % 100 else ""
        return (_HUNDREDS[n // 100] + (" " + rest if rest else "")).strip()
    return str(n)


def _count_rows(doc):
    """Рядки інвентаризації: наявність за обліком / фактична (0 або 1, як `НаличиеПо…` 1С), вартість за обліком — з регістра
    «Майно» до документа, фактична — вартість, якщо засіб є в наявності, знос, МОЛ."""
    rows = []
    for n, row in enumerate(doc.get("assets") or [], 1):
        asset = _asset(row.asset)
        cost, wear = _balance(doc, row.asset)
        in_account, actual = int(flt(row.accounting_qty)), int(flt(row.actual_qty))
        accounting_cost = cost if in_account else 0.0
        actual_cost = (cost or flt(row.residual_value)) if actual else 0.0
        mol_code, place, responsible = _mol(doc, row.asset)
        holder = row.get("responsible") or responsible
        rows.append(frappe._dict(
            number=n, asset=row.asset, name=asset.get("full_name") or asset.get("title") or row.asset,
            year=_year(asset), serial=asset.get("serial_number") or "", inventory=asset.get("inventory_number") or "",
            in_account=in_account, actual=actual, accounting_cost=accounting_cost, actual_cost=actual_cost,
            wear=wear if in_account else 0.0, residual=(accounting_cost - wear) if in_account else 0.0,
            mol=holder, account=_account_titles(row.asset)[0], life=frappe.db.get_value("Asset Depreciation Params",
                {"organization": doc.organization, "asset": row.asset}, "useful_life_months") or ""))
    return rows


def _inv_header(doc, info):
    """Спільні параметри шапки інвентаризації; дати інвентаризації й документ-підстава — `basis` (реквізитів дат у BeeOne немає)."""
    return {"Организация": c.describe(info), "ОрганизацияКодПоОКПО": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "",
        "Подразделение": _title("Business Unit", doc.get("department")), "НомерДокумента": c.number_for_print(doc),
        "ДатаДокумента": getdate(doc.posting_date), "ДокументОснованиеНомер": doc.get("basis") or "",
        "ДокументОснованиеДата": None, "ДатаНачалаИнвентаризации": None, "ДатаОкончанияИнвентаризации": None}


def _commission_chair(doc):
    """1С `ПолучитьСведенияОКомиссии`: у BeeOne — лише голова комісії (`commission_head`); члени комісії не ведуться."""
    if not doc.get("commission_head"):
        return {"position": "", "name": ""}
    short, position = _short_person(doc.commission_head)
    return {"position": position, "name": short}


def _signatures(doc, area, chair_title, members_title, with_position=True):
    """«Підпис»: голова + три члени комісії (порожні рядки — члени комісії в BeeOne не ведуться)."""
    chair = _commission_chair(doc)
    parts = [(area, {"ЗаголовокРазделаПодписей": chair_title, "Должность": chair["position"],
        "РасшифровкаПодписи": chair["name"]})]
    for i in range(3):
        parts.append((area, {"ЗаголовокРазделаПодписей": members_title if i == 0 else "", "Должность": "",
            "РасшифровкаПодписи": ""}))
    return parts


def _mol_name(employee):
    return _short_person(employee)


def inventory_listing_parts(doc):
    """1С `ПечатьИнвентаризационнаяОпись`: опис на кожного МОЛ — шапка, таблиця (з підсумками по аркушах), підсумки прописом,
    підписи комісії, «Дно» з МОЛ."""
    from beeone_app.onec_forms.payroll import _rows_per_page

    info = c.organization_info(doc.organization)
    rows = _count_rows(doc)
    currency = _currency()
    tpl = c.template(INV_OPYS)
    per_page = _rows_per_page(tpl, "СтрокаТаблицы", ("ЗаголовокТаблицы", "НумерацияКолонокТаблицы", "ИтогоПоСтранице", "Итоги"),
        landscape=True, margins=(0, 10, 0, 0))
    by_mol = {}
    for r in rows:
        by_mol.setdefault(r.mol, []).append(r)
    parts = []
    for mol, items in by_mol.items():
        if parts:
            parts.append(PAGE_BREAK)
        short, position = _mol_name(mol)
        accounts = []
        for r in items:
            if r.account not in accounts:
                accounts.append(r.account)
        parts.append(("Шапка", {**_inv_header(doc, info), "СписокСчетов": ", ".join(accounts), "Должность": position,
            "РасшифровкаПодписи": short}))
        parts += [PAGE_BREAK, ("ЗаголовокТаблицы", {}), ("НумерацияКолонокТаблицы", {})]
        totals = []
        page = dict(f=0, ff=0.0, a=0, aa=0.0, w=0.0, b=0.0)
        for n, r in enumerate(items, 1):
            if n > 1 and (n - 1) % per_page == 0:
                totals.append(page)
                parts += [("ИтогоПоСтранице", _page_totals(page)), PAGE_BREAK, ("НумерацияКолонокТаблицы", {})]
                page = dict(f=0, ff=0.0, a=0, aa=0.0, w=0.0, b=0.0)
            parts.append(("СтрокаТаблицы", {"НомерСтроки": n, "ОсновноеСредствоНаименованиеПолное": r.name,
                "ДатаВыпуска": r.year, "ИнвентарныйНомер": r.inventory, "ЗаводскойНомер": r.serial, "НомерПаспорта": "",
                "НаличиеФактическое": r.actual, "СтоимостьФактическая": r.actual_cost, "НаличиеПоДаннымУчета": r.in_account,
                "СтоимостьПоДаннымУчета": r.accounting_cost, "НакопленнаяАмортизация": r.wear,
                "БалансоваяСтоимость": r.accounting_cost - r.wear, "СрокПолезногоИспользования": r.life}))
            page["f"] += r.actual
            page["ff"] += r.actual_cost
            page["a"] += r.in_account
            page["aa"] += r.accounting_cost
            page["w"] += r.wear
            page["b"] += r.accounting_cost - r.wear
        totals.append(page)
        sums = {key: sum(t[key] for t in totals) for key in page}
        parts.append(("ИтогоПоСтранице", _page_totals(sums)))
        parts.append(("Итоги", {"КоличествоПорядковыхНомеровПрописью": number_words(len(items)),
            "КоличествоФактическоеПрописью": number_words(sums["f"]),
            "СтоимостьФактическаяПрописью": c.amount_in_words(sums["ff"], currency),
            "КоличествоПрописью": number_words(sums["a"]), "СуммаПрописью": c.amount_in_words(sums["aa"], currency)}))
        parts += _signatures(doc, "Подпись", "Голова комісії", "Члени комісії")
        parts.append(("Дно", {"ПорядковыйНомер": len(items), "Должность": position, "РасшифровкаПодписи": short}))
    return parts or [("Шапка", _inv_header(doc, info))]


def _page_totals(t):
    return {"ИтогНаличиеФактическое": t["f"], "ИтогСтоимостьФактическая": t["ff"], "ИтогНаличиеПоДаннымУчета": t["a"],
        "ИтогСтоимостьПоДаннымУчета": t["aa"], "ИтогНакопленнаяАмортизация": t["w"], "ИтогБалансоваяСтоимость": t["b"]}


def _differences(r):
    """1С: різниця за наявністю й вартістю → надлишок / нестача."""
    qty, cost = r.actual - r.in_account, r.actual_cost - r.accounting_cost
    return {"ИзлишекКоличество": qty if qty > 0 else 0, "ИзлишекСтоимость": cost if cost > 0 else 0,
        "НедостачаКоличество": -qty if qty < 0 else 0, "НедостачаСтоимость": -cost if cost < 0 else 0}


def _chief_signature(doc):
    return ("ПодписьГлавногоБухгалтера", {"РасшифровкаПодписи": _chief_accountant(doc)})


def _foot_totals(rows):
    total = {"ИтогИзлишекКоличество": 0, "ИтогИзлишекСтоимость": 0.0, "ИтогНедостачаКоличество": 0,
        "ИтогНедостачаСтоимость": 0.0}
    for r in rows:
        d = _differences(r)
        for key in total:
            total[key] += d[key.replace("Итог", "")]
    return total


def reconciliation_parts(doc):
    """1С `ПечатьСличительнаяВедомость` (Звіряльна відомість): рядок на засіб з МОЛ, надлишок / нестача, підсумки, головбух, комісія."""
    info = c.organization_info(doc.organization)
    rows = _count_rows(doc)
    parts = [("Шапка", {**_inv_header(doc, info)}), ("ЗаголовокТаблицы", {}), ("НумерацияКолонокТаблицы", {})]
    for r in rows:
        parts.append(("СтрокаТаблицы", {"НомерСтроки": r.number, "ОсновноеСредствоНаименованиеПолное": r.name,
            "ДатаВыпуска": r.year, "ФИО": _mol_name(r.mol)[0], "ИнвентарныйНомер": r.inventory, "ЗаводскойНомер": r.serial,
            "НомерПаспорта": "", **_differences(r)}))
    parts.append(("ПодвалТаблицы", _foot_totals(rows)))
    parts.append(_chief_signature(doc))
    chair = _commission_chair(doc)
    parts.append(("Подпись", {"ЗаголовокРазделаПодписей": "Голова інвентаризаційної комісії", "РасшифровкаПодписи": chair["name"]}))
    for i in range(3):
        parts.append(("Подпись", {"ЗаголовокРазделаПодписей": "Члени інвентаризаційної комісії" if i == 0 else "",
            "РасшифровкаПодписи": ""}))
    parts.append(("Дно", {}))
    return parts


def reconciliation_old_parts(doc):
    """1С `ПечатьИНВ18` («(застар.) Порівнювальна відомість», ІНВ-18): секції МОЛ, таблиця з надлишком / нестачею, підписи МОЛ."""
    info = c.organization_info(doc.organization)
    rows = _count_rows(doc)
    holders = []
    for r in rows:
        if r.mol not in holders:
            holders.append(r.mol)
    parts = [("Шапка", {**_inv_header(doc, info), "ВидОперации": "", "ДатаОкончанияИнвентаризацииЛокальныйФормат": ""})]
    for i in range(max(2, len(holders))):
        short, position = _mol_name(holders[i]) if i < len(holders) else ("", "")
        parts.append(("СекцияМОЛ", {"Должность": position, "ФИО": short}))
    parts += [("СтрокаНадТаблицей", {}), ("ЗаголовокТаблицы", {})]
    for r in rows:
        parts.append(("СтрокаТаблицы", {"НомерСтроки": r.number, "ОсновноеСредствоНаименованиеПолное": r.name,
            "ДатаВыпуска": r.year, "ИнвентарныйНомер": r.inventory, "ЗаводскойНомер": r.serial, "НомерПаспорта": "",
            **_differences(r)}))
    parts.append(("ПодвалТаблицы", _foot_totals(rows)))
    parts.append(_chief_signature(doc))
    parts.append(("ШапкаПодписейМОЛ", {}))
    for i in range(max(2, len(holders))):
        short, position = _mol_name(holders[i]) if i < len(holders) else ("", "")
        parts.append(("Подпись", {"ЗаголовокРазделаПодписей": "Матеріально відповідальна(і) особа(и)" if i == 0 else "",
            "Должность": position, "РасшифровкаПодписи": short}))
    return parts


def inventory_order_parts(doc):
    """1С `ПечатьИНВ22` («Наказ», ІНВ-22): наказ про проведення інвентаризації; № і дата — документа-підстави."""
    info = c.organization_info(doc.organization)
    head = _inv_header(doc, info)
    head["НомерДокумента"] = doc.get("basis") or ""
    head["ДатаДокумента"] = None
    parts = [("Шапка", head)]
    parts += _signatures(doc, "Подпись", "Голова комісії", "Члени комісії")
    parts.append(("Подвал", {"ДатаНачалаИнвентаризации": "", "ДатаОкончанияИнвентаризации": "", "ПричинаПроведенияИнвентаризации": ""}))
    return parts


def _oz9(doc, accounting):
    """1С `ПечатьОЗ9`: опис засобів, знятих з обліку на дату інвентаризації (документ-підстава, причина, дата списання)."""
    info = c.organization_info(doc.organization)
    parts = [("Шапка", {"Организация": (info.get("ПолноеНаименование") or "") if accounting else "Управлінський облік",
        "ЕДРПОУ": (info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "") if accounting else "",
        "Подразделение": _title("Business Unit", doc.get("department"))}), ("Номера", {})]
    for r in _count_rows(doc):
        disposal = frappe.db.sql(
            """select d.name, d.number, d.posting_date, d.reason from "tabAsset Disposal" d
            join "tabAsset Disposal Item" i on i.parent = d.name where d.docstatus = 1 and i.asset = %s
            and d.organization = %s and d.posting_date <= %s order by d.posting_date desc limit 1""",
            (r.asset, doc.organization, getdate(doc.posting_date)), as_dict=True)
        gone = disposal[0] if disposal else None
        first = frappe.db.sql(
            """select a.number, a.posting_date from "tabAsset Acquisition" a join "tabAsset Acquisition Item" i
            on i.parent = a.name where a.docstatus = 1 and i.asset = %s and a.organization = %s
            order by a.posting_date limit 1""", (r.asset, doc.organization), as_dict=True)
        cost = _balance(doc, r.asset)[0] if not gone else flt(frappe.db.get_value(
            "Asset Disposal Item", {"parent": gone.name, "asset": r.asset}, "cost"))
        parts.append(("Строка", {"НомерДок": first[0].number if first else "", "ДатаДок": first[0].posting_date if first else None,
            "ИнвентарныйНомер": r.inventory, "НаименованиеОС": r.name, "БалансоваяСтоимость": cost,
            "НомерСписания": gone.number if gone else "", "ДатаСписания": gone.posting_date if gone else None,
            "ПричинаСписания": (gone.reason or "") if gone else ""}))
    return parts


def oz9_management_parts(doc):
    return _oz9(doc, False)


def oz9_accounting_parts(doc):
    return _oz9(doc, True)


FORMS = {
    "asset_acquisition_oz1": (oz1_acquisition_parts, OZ1, None),
    "asset_transfer_oz1_management": (oz1_transfer_management_parts, OZ1, None),
    "asset_transfer_oz1_accounting": (oz1_transfer_accounting_parts, OZ1, None),
    "asset_disposal_oz3_management": (oz3_management_parts, OZ3, None),
    "asset_disposal_oz3_accounting": (oz3_accounting_parts, OZ3, None),
    "asset_modernization_oz2_management": (oz2_management_parts, OZ2, None),
    "asset_modernization_oz2_accounting": (oz2_accounting_parts, OZ2, None),
    "special_wear_issue_msh2": (msh2_parts, MSH2, LANDSCAPE),
    "special_wear_issue_msh7": (msh7_parts, MSH7, LANDSCAPE),
    "special_wear_issue_m11": (m11_issue_parts, M11, LANDSCAPE),
    "special_wear_issue_oz1": (oz1_issue_parts, OZ1, None),
    "special_wear_writeoff_msh8": (msh8_parts, MSH8, LANDSCAPE),
    "special_wear_writeoff_msh7": (msh7_writeoff_parts, MSH7, LANDSCAPE),
    "special_wear_writeoff_m11": (m11_writeoff_parts, M11, LANDSCAPE),
    "special_wear_writeoff_oz3": (oz3_writeoff_parts, OZ3, None),
    "asset_count_listing": (inventory_listing_parts, INV_OPYS, {"orientation": "landscape", "margins_mm": (0.0, 10.0, 0.0, 0.0)}),
    "asset_count_reconciliation": (reconciliation_parts, INV_ZVIRIALN, {"orientation": "landscape", "margins_mm": (0.0, 10.0, 0.0, 0.0)}),
    "asset_count_reconciliation_old": (reconciliation_old_parts, INV18, {"orientation": "landscape", "margins_mm": (0.0, 10.0, 0.0, 0.0)}),
    "asset_count_order": (inventory_order_parts, INV22, {"orientation": "landscape", "margins_mm": (20.0, 10.0, 0.0, 0.0)}),
    "asset_count_oz9_management": (oz9_management_parts, OZ9, None),
    "asset_count_oz9_accounting": (oz9_accounting_parts, OZ9, None),
}
