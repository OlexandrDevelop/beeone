# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Кадри й зарплата як у 1С УТП 1.2.76.1 (T-3068, docs/компанія/друковані-форми-1с.md): накази П-1, П-5, П-4, П-8
(ПриемНаРаботуВОрганизацию, КадровоеПеремещениеОрганизаций, УвольнениеИзОрганизаций), відпустка П-3, П-6 і «Розрахунок
середньої» (НачислениеОтпускаРаботникамОрганизаций), відомості й розрахункові листи.

Макети — `Template.xml` конфігурації (ref/1c-utp-1.2.76.1), читає `core/mxl.py`; заповнення — перенесені процедури
`Печать…` модулів об'єктів. Реквізити, яких у BeeOne немає, лишаються порожніми (як у 1С при порожньому довіднику):
категорія посади (`Должность.Категория`), ставка в іноземній валюті (`ВалютаТарифнойСтавки`), трудовий договір
(`ДатаДоговора`, `ДатаОкончания`), випробувальний термін, `ВидЗанятости` у П-1 від 09.10.1995 (його 1С теж не
вибирає запитом), стаття закону основи звільнення (`ОснованиеУвольнения.СтатьяЗакона`), надбавки за вечірні/нічні
години (їх BeeOne рахує окремим видом).
"""

import frappe
from frappe.utils import add_days, flt, getdate

from beeone_app.core import mxl
from beeone_app.onec_forms import common as c

P1_2008 = "p1_2008.xml"
P1_1995 = "p1_1995.xml"
P5_1995 = "p5_1995.xml"
P4_2008 = "p4_2008.xml"
P8_1995 = "p8_1995.xml"
PAGE_BREAK = ("\f", {})


# ------------------------------------------------------------------ спільне
def _rows_of_kind(doc, kind):
    if doc.operation_kind != kind:
        frappe.throw(f"Ця форма друкується лише для виду операції «{ {'hire': 'Прийом', 'transfer': 'Переведення', 'dismissal': 'Звільнення'}[kind] }»")
    return list(doc.employees or [])


def _title(doctype, name, field="title"):
    return ((frappe.db.get_value(doctype, name, field) if name else None) or "").strip()


def dstu_name(full_name):
    """1С `ОбщегоНазначения.ИмяФамилияВФорматеДСТУ`: «Ім'я ПРІЗВИЩЕ»."""
    parts = (full_name or "").split()
    last, first = (parts[0] if parts else ""), (parts[1] if len(parts) > 1 else "")
    return (first + " " if first else "") + (last.upper() if last else "")


def _head(doc):
    """Керівник на дату документа (`ОтветственныеЛицаОрганизаций`, «Руководитель»): ПІБ повністю і з ініціалами."""
    from beeone_app.company.responsible import get_responsible

    found = get_responsible(doc.organization, "head", doc.posting_date) or {}
    full = (found.get("person_name") or "").strip()
    if not full and found.get("employee"):
        full = c.person_position_name(employee=found["employee"])
    parts = full.split()
    short = c_short(parts)
    return {"position": found.get("position_name") or "", "full": full, "short": short}


def c_short(parts):
    """«Прізвище І. О.» (1С: Фамилия + " " + І + "." + " " + О + ".")."""
    if not parts:
        return ""
    text = parts[0]
    if len(parts) > 1 and parts[1]:
        text += f" {parts[1][0]}."
    if len(parts) > 2 and parts[2]:
        text += f" {parts[2][0]}."
    return text


def _person(employee):
    """Employee → {код, ПІБ} (1С `Сотрудник.Код`, `ФИОФизЛиц`)."""
    e = frappe.db.get_value("Employee", employee, ["employee_number", "title", "individual", "employment_type"],
        as_dict=True) or frappe._dict()
    full = c.person_position_name(employee=employee) or e.get("title") or employee
    return {"number": e.get("employee_number") or "", "name": full, "employment_type": e.get("employment_type")}


def _header(doc, info):
    return {"НомерДок": c.number_for_print(doc), "ДатаДок": getdate(doc.posting_date),
        "ЕДРПОУ": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or ""}


def _salary_kinds(doc, employee):
    """Рядки «Начисления» документа працівника (BeeOne: `earnings`) із видом: [(вид, сума, відсоток, спосіб)]."""
    out = []
    for e in doc.get("earnings") or []:
        if e.employee != employee:
            continue
        kind = frappe.db.get_value("Earning Deduction Kind", e.earning_kind, ["title", "calc_method"], as_dict=True) or {}
        out.append((kind.get("title") or "", flt(e.amount), flt(e.percent), kind.get("calc_method") or ""))
    return out


def _salary(doc, row):
    """Оклад із рядка працівника (1С — `Показатель1` вида «Оклад»), інакше з рядків нарахувань."""
    if flt(row.salary_amount):
        return flt(row.salary_amount)
    for _t, amount, _p, method in _salary_kinds(doc, row.employee):
        if method in ("salary", "hourly") and amount:
            return amount
    return 0.0


def _salary_title(doc, row):
    for title, _a, _p, method in _salary_kinds(doc, row.employee):
        if method in ("salary", "hourly"):
            return title
    return ""


def _previous_salary(employee, on_date):
    """1С `ПлановыеНачисленияРаботниковОрганизаций.СрезПоследних(Дата, Сотрудник…)` → `Показатель1` окладу."""
    rows = frappe.get_all("Planned Earnings", filters={"employee": employee, "is_active": 1, "period": ["<=", on_date]},
        fields=["earning_kind", "amount"], order_by="period desc, creation desc")
    for r in rows:
        if frappe.db.get_value("Earning Deduction Kind", r.earning_kind, "calc_method") in ("salary", "hourly"):
            return flt(r.amount)
    return 0.0


def _digits(value, length, leading_zeros=False):
    """1С `РазложитьЧислоВСтроку(Число, Длина, ЛидирующиеНули)`: рядок із `length` знаків (пробіли зліва / нулі)."""
    text = str(int(value))
    text = text[-length:] if len(text) > length else text
    return text.rjust(length, "0" if leading_zeros else " ")


def _money_cells(params, prefix, value, units, kopecks_prefix=None):
    """«Гривни1..N» + «Копейки1..2» (1С: Цел(Сумма), Цел((Сумма − Гривны) × 100))."""
    hryvnias = int(value)
    kopecks = int(round((flt(value) - hryvnias) * 100))
    s_h, s_k = _digits(hryvnias, units), _digits(kopecks, 2, True)
    for i in range(units):
        params[f"{prefix}{i + 1}"] = s_h[i]
    for i in range(2):
        params[f"{kopecks_prefix or prefix.replace('Гривны', 'Копейки')}{i + 1}"] = s_k[i]


# ------------------------------------------------------------------ П-1 (від 09.10.1995)
def p1_1995_parts(doc):
    """1С `ПечатьП109101995` (ПриемНаРаботуВОрганизацию)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    parts = []
    for row in _rows_of_kind(doc, "hire"):
        if parts:
            parts.append(PAGE_BREAK)
        person = _person(row.employee)
        salary = _salary(doc, row)
        params = {
            **_header(doc, info),
            "НазваниеОрганизации": info.get("ПолноеНаименование") or "",
            "ФИОРуководителя": head["short"],
            "Работник": person["name"],
            "ТабельныйНомер": person["number"],
            "ДатаПриема": getdate(row.effective_date) if row.effective_date else None,
            "Подразделение": _title("Business Unit", row.department),
            "Категория": "",
            "Должность": _title("Position", row.position),
            "ОкладСпособРасчета": _salary_title(doc, row),
            "ОкладТарифнаяСтавка": mxl.format_value(flt(salary)),  # 1С: "" + Число
            "ИспытательныйСрок": "Без строку випробування",
            "ИспытательныйСрокОкончание": "",
            "ТипТрудовогоДоговора": "безстроковий",
            "ТрудовойДоговор": "",
            "ВидНадбавки": "",
            "РазмерНадбавки": "",
        }
        parts.append(("Форма", params))
    return parts


# ------------------------------------------------------------------ П-1 (2008)
def p1_2008_parts(doc):
    """1С `ПечатьП1` (ПриемНаРаботуВОрганизацию, форма П-1 з наказу Держкомстату від 05.12.2008 № 489)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    parts = []
    for row in _rows_of_kind(doc, "hire"):
        if parts:
            parts.append(PAGE_BREAK)
        person = _person(row.employee)
        params = {
            **_header(doc, info),
            "НазваниеОрганизации": (info.get("ПолноеНаименование") or "").upper(),
            "ФИОРуководителя": dstu_name(head["full"]),
            "Работник": person["name"],
            "ТабельныйНомер": person["number"],
            "ДатаПриема": getdate(row.effective_date) if row.effective_date else None,
            "Подразделение": _title("Business Unit", row.department),
            "Должность": _title("Position", row.position),
            "ФлагОсновная": person["employment_type"] == "main" or row.employment_type == "main",
            "ФлагКонтракт": False,
        }
        _money_cells(params, "Гривны", _salary(doc, row), 6, "Копейки")
        hours = _week_hours(row.work_schedule)
        if hours:
            params.update({"ФлагДлительность": True, "ДлительностьЧасы": int(hours),
                "ДлительностьМинуты": f"{int(round((hours - int(hours)) * 60)):02d}"})
        # доплата фіксованою сумою і надбавки відсотком (1С: СформироватьЗапросДоплаты / СформироватьЗапросНадбавки)
        fixed = [a for _t, a, _p, m in _salary_kinds(doc, row.employee) if m in ("fixed", "manual") and a]
        if fixed:
            _money_cells(params, "ДоплатаГривны", fixed[0], 5, "ДоплатаКопейки")
        n = 0
        for title, _a, percent, method in _salary_kinds(doc, row.employee):
            if method != "percent_of_base":
                continue
            n += 1
            digits = _digits(percent, 3)
            for i in range(3):
                params[f"Надбавка{n}{i + 1}"] = digits[i]
            position = title.find(" за")
            params[f"Надбавка{n}"] = title[position + 4:] if position >= 0 else title
            if n == 4:
                break
        parts.append(("Форма", params))
    return parts


def _week_hours(schedule):
    """1С `ГрафикРаботы.ДлительностьРабочейНедели`: сума годин робочих днів тижня графіка."""
    if not schedule:
        return 0.0
    return sum(flt(h) for h in frappe.get_all("Work Schedule Weekday", filters={"parent": schedule}, pluck="hours"))


# ------------------------------------------------------------------ П-5 (від 09.10.1995)
def p5_1995_parts(doc):
    """1С `ПечатьП5` (КадровоеПеремещениеОрганизаций)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    from beeone_app.payroll.employee_history import state_on

    parts = []
    for row in _rows_of_kind(doc, "transfer"):
        if parts:
            parts.append(PAGE_BREAK)
        person = _person(row.employee)
        start = getdate(row.effective_date) if row.effective_date else getdate(doc.posting_date)
        before = state_on(row.employee, add_days(start, -1)) or {}
        history = frappe.get_all("Employee History", filters={"employee": row.employee, "period": ["<", start]},
            fields=["period"], order_by="period desc", limit=1)
        params = {
            **_header(doc, info),
            "НазваниеОрганизации": info.get("ПолноеНаименование") or "",
            "ФИОРуководителя": head["short"],
            "Работник": person["name"],
            "ТабельныйНомер": person["number"],
            "ДатаНачала": start,
            "ДатаОкончания": None,
            "НовоеПодразделение": _title("Business Unit", row.department),
            "НоваяДолжность": _title("Position", row.position),
            "НоваяКатегория": "",
            "ПрежнееПодразделение": _title("Business Unit", before.get("department")),
            "ПрежняяДолжность": _title("Position", before.get("position")),
            "ПрежняяКатегория": "",
            "ДатаПред": getdate(history[0].period) if history else None,
            "ОкладТарифнаяСтавка": _salary(doc, row),
            "ПрежнийОкладТарифнаяСтавка": _previous_salary(row.employee, add_days(start, -1)),
            "ОкладСпособРасчета": _salary_title(doc, row),
        }
        parts.append(("Форма", params))
    return parts


# ------------------------------------------------------------------ П-4 (2008) і П-8 (від 09.10.1995)
def _dismissal_params(doc, row, info, head):
    person = _person(row.employee)
    from beeone_app.payroll.employee_history import state_on

    end = getdate(row.effective_date) if row.effective_date else getdate(doc.posting_date)
    state = state_on(row.employee, end) or {}
    return {
        **_header(doc, info),
        "Работник": person["name"],
        "ТабельныйНомер": person["number"],
        "ДатаУвольнения": end,
        "Подразделение": _title("Business Unit", state.get("department") or row.department),
        "Должность": _title("Position", state.get("position") or row.position),
        "Категория": "",
        "ПричинаУвольнения": row.dismissal_reason or "",
        "ОснованиеУвольнения": "",
    }


def p8_1995_parts(doc):
    """1С `ПечатьП8` (УвольнениеИзОрганизаций)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    parts = []
    for row in _rows_of_kind(doc, "dismissal"):
        if parts:
            parts.append(PAGE_BREAK)
        params = _dismissal_params(doc, row, info, head)
        params.update({"НазваниеОрганизации": info.get("ПолноеНаименование") or "", "ФИОРуководителя": head["short"],
            "ПрежнийОкладТарифнаяСтавка": _previous_salary(row.employee, getdate(params["ДатаУвольнения"]))})
        parts.append(("Форма", params))
    return parts


def p4_2008_parts(doc):
    """1С `ПечатьП4` (УвольнениеИзОрганизаций, форма П-4 від 05.12.2008)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    parts = []
    for row in _rows_of_kind(doc, "dismissal"):
        if parts:
            parts.append(PAGE_BREAK)
        params = _dismissal_params(doc, row, info, head)
        params.update({"НазваниеОрганизации": (info.get("ПолноеНаименование") or "").upper(),
            "ФИОРуководителя": dstu_name(head["full"])})
        severance = flt(row.severance_amount)
        if severance:
            params["ФлагПособие"] = True
            params["ПособиеГривны"] = int(severance)
            params["ПособиеКопейки"] = int(round((severance - int(severance)) * 100))
        parts.append(("Форма", params))
    return parts


FORMS = {
    "hire_p1_1995": (p1_1995_parts, P1_1995, None),
    "hire_p1_2008": (p1_2008_parts, P1_2008, None),
    "transfer_p5_1995": (p5_1995_parts, P5_1995, None),
    "dismissal_p8_1995": (p8_1995_parts, P8_1995, None),
    "dismissal_p4_2008": (p4_2008_parts, P4_2008, None),
}
