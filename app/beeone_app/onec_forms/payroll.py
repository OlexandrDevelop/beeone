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
P3_2008 = "p3_2008.xml"
P6_1995 = "p6_1995.xml"
PDFO = "nakhyslennia_pdfo.xml"
VZ = "nakhyslennia_vz.xml"
STATEMENT_TAXES = "vidomist_podatky.xml"
STATEMENT_2018 = "vidomist_2018.xml"
STATEMENT_2009 = "vidomist_2009.xml"
TIMESHEET_P5 = "p5_timesheet.xml"
AVERAGE = "serednia.xml"
MONTHS_NOMINATIVE = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень",
    "жовтень", "листопад", "грудень"]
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


def _can_see_rates():
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import can_see_rates

    return can_see_rates()


def _salary(doc, row):
    """Оклад із рядка працівника (1С — `Показатель1` вида «Оклад»), інакше з рядків нарахувань; без права бачити
    ставки (`can_see_rates`, як у наказах BeeOne) — 0."""
    if not _can_see_rates():
        return 0.0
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
    if not _can_see_rates():
        return 0.0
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


# ------------------------------------------------------------------ відпустка: П-3 (2008) і П-6 (від 09.10.1995)
def _holidays_inside(start, end):
    """1С: `КОЛИЧЕСТВО(ДатаКалендаря)` із `РегламентированныйПроизводственныйКалендарь` де `ВидДня = Праздник` і
    `ДатаНачала < Дата < ДатаОкончания` (межі не входять). У BeeOne — державні свята ст. 73 КЗпП (як `fill_holidays` графіка
    роботи), окрім днів воєнного стану (Закон № 2136-IX, ст. 6)."""
    import json
    from datetime import date
    from pathlib import Path

    from beeone_app.payroll.doctype.work_schedule.work_schedule import FIXED_HOLIDAYS, martial_law_on

    start, end = getdate(start), getdate(end)
    holidays = set()
    movable = json.loads(Path(frappe.get_app_path("beeone_app", "payroll", "data", "movable_holidays.json"))
        .read_text(encoding="utf-8"))
    for year in range(start.year, end.year + 1):
        holidays |= {date(year, m, d) for m, d in FIXED_HOLIDAYS}
        holidays |= {getdate(v) for v in (movable.get(str(year)) or {}).values()}
    return sum(1 for day in holidays if start < day < end and not martial_law_on(day))


def _vacation_class(doc):
    """1С `ВидРасчета` рядка «Отпуска»: «Оплата по среднему (ежегодный)», «Отпуск за свой счет», інакше додатковий."""
    if doc.vacation_kind == "annual_main":
        return "annual"
    if doc.vacation_kind in ("unpaid", "unpaid_statutory"):
        return "unpaid"
    return "additional"


def _vacation_data(doc):
    """Спільна частина `ПечатьП3` і `ПечатьП6`: дні (календарні без свят між межами), види, межі «Всього»."""
    start, end = getdate(doc.date_from), getdate(doc.date_to)
    kind = _vacation_class(doc)
    # ЗУ «Про відпустки» ст. 5: святкові дні не враховуються лише в щорічній і додаткових відпустках
    holidays = _holidays_inside(start, end) if kind != "unpaid" else 0
    days = (end - start).days + 1 - holidays
    return {"annual": days if kind == "annual" else 0, "additional": days if kind != "annual" else 0, "start": start,
        "end": end, "kind": kind}


def _vacation_person(doc):
    person = _person(doc.employee)
    from beeone_app.payroll.employee_history import state_on

    state = state_on(doc.employee, doc.posting_date) or {}
    return person, _title("Business Unit", state.get("department")), _title("Position", state.get("position"))


def p3_2008_parts(doc):
    """1С `ПечатьП3` (НачислениеОтпускаРаботникамОрганизаций, форма П-3)."""
    info = c.organization_info(doc.organization)
    head = _head(doc)
    data = _vacation_data(doc)
    person, department, position = _vacation_person(doc)
    kinds = {"annual": "щорічна основна", "unpaid": "без збереження заробітної плати", "additional": "додаткова"}
    total = _digits(data["annual"] + data["additional"], 2, True)
    params = {
        **_header(doc, info),
        "НазваниеОрганизации": (info.get("ПолноеНаименование") or "").upper(),
        "Работник": person["name"],
        "ТабельныйНомер": person["number"],
        "ПодразделениеРаботника": department,
        "Должность": position,
        "ВидОтпуска": kinds[data["kind"]],
        "ДатаНачалаВсего": data["start"],
        "ДатаОкончанияВсего": data["end"],
        "Продолжительность1": total[0],
        "Продолжительность2": total[1],
        "ФИОРуководителя": dstu_name(head["full"]),
        "ФИОРуководителяПодразделения": "",
    }
    return [("Форма", params)]


def p6_1995_parts(doc):
    """1С `ПечатьП6` (НачислениеОтпускаРаботникамОрганизаций, форма П-6 від 09.10.1995)."""
    info = c.organization_info(doc.organization)
    data = _vacation_data(doc)
    person, department, position = _vacation_person(doc)
    params = {
        **_header(doc, info),
        "НазваниеОрганизации": info.get("ПолноеНаименование") or "",
        "Работник": person["name"],
        "ТабельныйНомер": person["number"],
        "Подразделение": department,
        "Категория": "",
        "Должность": position,
        "Оклад": _previous_salary(doc.employee, doc.posting_date),
        "Продолжительность": data["annual"],
        "ПродолжительностьДоп": data["additional"],
        "ПродолжительностьВсего": data["annual"] + data["additional"],
        "ДатаНачалаВсего": data["start"],
        "ДатаОкончанияВсего": data["end"],
    }
    return [("Форма", params)]


# ------------------------------------------------------------------ право «Бачити зарплату» і персональні дані
def _check_right():
    from beeone_app.payroll.print_format.payroll_prints import _check_right as check

    check()


def _personal_data():
    from beeone_app.payroll.print_format.statement_prints import _has_personal_data_right

    return _has_personal_data_right()


def _tin(employee):
    """1С `Сотрудник.ФизЛицо.КодПоДРФО` — РНОКПП; лише з правом «Персональні дані»."""
    if not _personal_data():
        return ""
    individual = frappe.db.get_value("Employee", employee, "individual")
    return (frappe.db.get_value("Individual", individual, "tax_id") if individual else None) or ""


def _month_year(value):
    """1С `Формат(Дата, "Л=uk_UA; ДФ='ММММ гггг'")`: «грудень 2026»."""
    d = getdate(value)
    return f"{MONTHS_NOMINATIVE[d.month - 1]} {d.year}"


# ------------------------------------------------------------------ ПДФО і військовий збір (НачислениеЗарплатыРаботникамОрганизаций)
def _tax_parts(doc, method):
    """1С `ПечатьНДФЛ` / `ПечатьВС`: шапка, колонтитул, рядки «Доход / Налог» по працівниках, підвал з `ИтогНалог`.
    1С бере рядки табличної частини «НДФЛ» (ВС — де ставка військового збору = ставці резидента); у BeeOne це
    утримання документа з видом розрахунку «ПДФО» / «Військовий збір»."""
    _check_right()
    org = frappe.db.get_value("Organization", doc.organization, ["title", "full_name"], as_dict=True) or {}
    parts = [
        ("Шапка", {"Номер": c.number_for_print(doc), "Дата": c.date_short(doc.posting_date),
            "ИмяОрганизации": org.get("title") or doc.organization, "ПериодРегистрации": _month_year(doc.pay_period)}),
        ("Колонтитул", {}),
    ]
    total, n = 0.0, 0
    for row in doc.get("deductions") or []:
        kind = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, ["calc_method"], as_dict=True) or {}
        if kind.get("calc_method") != method:
            continue
        n += 1
        person = _person(row.employee)
        tin = _tin(row.employee)
        name = person["name"] + (f" ({tin})" if tin else "")  # 1С: Физлицо + " (" + КодПоДРФО + ")"
        params = {"НомерПП": n, "СотрудникИНН": name, "НалоговыйПериод": _month_year(doc.pay_period),
            "Доход": flt(row.base_amount), "Налог": flt(row.amount)}
        if method == "pit":
            params["ДоходНДФЛ"] = _income_code(doc, row.employee)
        parts.append(("Строка", params))
        total += flt(row.amount)
    parts.append(("Подвал", {"ИтогНалог": total, "Ответственный": ""}))
    return parts


def _income_code(doc, employee):
    """1С `НДФЛ.ДоходНДФЛ` (вид доходу); у BeeOne — код доходу виду нарахування першого нарахування працівника."""
    for row in doc.get("accruals") or []:
        if row.employee == employee:
            return frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "income_code") or ""
    return ""


def pdfo_parts(doc):
    return _tax_parts(doc, "pit")


def vz_parts(doc):
    return _tax_parts(doc, "military_levy")


# ------------------------------------------------------------------ відомість на виплату (ЗарплатаКВыплатеОрганизаций)
WAGES_ACCOUNT = {"wages": "661", "contributions": "651", "deposited": "662"}  # Інструкція № 291: 661, 662; 651 — ЄСВ


def _only_wages(doc):
    if doc.statement_kind == "contributions":
        frappe.throw("Для цього виду виплати доступна лише форма «Податки та внески»")


def _sum_text(value, old_version):
    """1С: `СформироватьСуммуПрописью(Сума, Валюта)` + « (12 345 грн 67 коп.)» (стара версія: «грн.»)."""
    value = flt(value)
    if not value:
        return ""
    whole = int(value)
    kopecks = int(round((value - whole) * 100))
    text = c.amount_in_words(value, _accounting_currency())
    return f"{text} ({mxl.format_value(whole)} грн{'.' if old_version else ''} {kopecks:02d} коп.)"


def _accounting_currency():
    return frappe.db.get_single_value("BeeOne Settings", "accounting_currency") or "UAH"


def _statement_rows(doc, method=None):
    """Рядки «Работники организации» для виплати: усі, лише касою або лише через банк."""
    rows = []
    deposited = set()
    if doc.get("payroll_deposit"):
        deposited = {e.employee for e in frappe.get_doc("Payroll Deposit", doc.payroll_deposit).employees}
    for row in doc.employees or []:
        if method and doc.payout_method != method:
            continue
        rows.append((row, row.employee in deposited))
    return rows


def _statement_parts(doc, rows, old_version, bank_title=None):
    _check_right()
    _only_wages(doc)
    info = c.organization_info(doc.organization)
    head = _head(doc)
    from beeone_app.company.responsible import get_responsible

    chief = get_responsible(doc.organization, "chief_accountant", doc.posting_date) or {}
    chief_short = c_short((chief.get("person_name") or "").split())
    total = sum(flt(r.amount) for r, _d in rows)
    paid = sum(flt(r.paid) for r, dep in rows if not dep)
    deposited = sum(flt(r.amount) for r, dep in rows if dep)
    tpl = c.template(STATEMENT_2009 if old_version else STATEMENT_2018)
    per_page = _rows_per_page(tpl)
    pages = max(1, -(-len(rows) // per_page))
    unit = _title("Business Unit", doc.get("department"))
    title = {
        "НазваниеОрганизации": (info.get("ПолноеНаименование") or "").upper(),
        "НазваниеПодразделенияОрганизации": unit,
        "ДолжностьРуководителя": head["position"],
        "ФИОРуководителя": head["short"],
        "ФИОГлБуха": chief_short,
        "НомерВедомости": c.number_for_print(doc),
        "Счет": WAGES_ACCOUNT.get(doc.statement_kind, "661"),
        "СуммаДок": _sum_text(total, old_version),
        "КоличествоЛистов": pages + 1,
        "СуммаВып": _sum_text(paid, old_version),
        "СуммаЗадеп": _sum_text(deposited, old_version),
    }
    if old_version:
        title.update({"КодПоЕДРПОУ": info.get("КодПоЕДРПОУ") or info.get("КодПоДРФО") or "",
            "ДатаВыплаты": _month_year(doc.pay_period) + " р.", "ДатаДок": getdate(doc.posting_date)})
    else:
        title.update({"КодПоЕДРПОУ": info.get("КодПоЕДРПОУ") or info.get("КодПоДРФО") or "",
            "ДатаВыплаты": _month_year(doc.pay_period) + " року", "ДатаДок": c.date_long(doc.posting_date) + " року"})
    parts = [("ШапкаДокумента", title), PAGE_BREAK, ("Шапка", {"НомерВедомости": title["НомерВедомости"]})]
    on_page = 0
    page_total = 0.0
    for n, (row, dep) in enumerate(rows, 1):
        if on_page == per_page:
            parts += [("ИтогПоЛисту", {"ИтогоНаСтранице": page_total}), PAGE_BREAK,
                ("Шапка", {"НомерВедомости": title["НомерВедомости"]})]
            on_page, page_total = 0, 0.0
        person = _person(row.employee)
        tin = _tin(row.employee)
        parts.append(("Строка", {"НомерСтроки": n, "ТабельныйНомер": person["number"],
            "Физлицо": person["name"] + (f" ({tin})" if tin else ""), "Сумма": flt(row.amount),
            "ЗаписьОДепонировании": "Задепоновано" if dep else ""}))
        on_page += 1
        page_total += flt(row.amount)
    parts.append(("ИтогПоЛисту", {"ИтогоНаСтранице": page_total}))
    parts.append(("Подвал", {}))
    return parts


def _rows_per_page(tpl, row="Строка", fixed=("Шапка", "ИтогПоЛисту"), landscape=False, margins=None):
    """Скільки рядків `row` вміщує аркуш (1С: `ПроверитьВывод` за висотою сторінки): висота сторінки без полів
    мінус області `fixed`, поділена на висоту рядка."""
    page = tpl.page
    portrait = page.orientation == "portrait" and not landscape
    height_mm = 297.0 if portrait else 210.0
    top, bottom = (margins[1], margins[3]) if margins else (page.margins_mm[1], page.margins_mm[3])
    capacity = (height_mm - top - bottom) / 0.3528  # pt

    def area_height(name):
        a = tpl.areas[name]
        return sum((mxl.height_pt(tpl.row_height(r)) if tpl.row_height(r) else 15.0) for r in range(a.top, a.bottom + 1))

    capacity -= sum(area_height(name) for name in fixed)
    return max(1, int(capacity // area_height(row)))


def statement_parts(doc):
    return _statement_parts(doc, _statement_rows(doc), False)


def statement_cash_parts(doc):
    return _statement_parts(doc, _statement_rows(doc, "cash"), False)


def statement_bank_parts(doc):
    return _statement_parts(doc, _statement_rows(doc, "card"), False)


def statement_old_parts(doc):
    return _statement_parts(doc, _statement_rows(doc), True)


def statement_cash_old_parts(doc):
    return _statement_parts(doc, _statement_rows(doc, "cash"), True)


def statement_bank_old_parts(doc):
    return _statement_parts(doc, _statement_rows(doc, "card"), True)


def statement_taxes_parts(doc):
    """1С `ПечатьНалоги` («Податки та внески»): рядки «Взносы», «ВзносыФОТ», «НДФЛ» — стаття, база, сума; рядки з
    нульовою базою і сумою не виводяться. У BeeOne — утримання (ПДФО, ВЗ) і внески (ЄСВ) нарахування, до якого
    прив'язано відомість."""
    _check_right()
    info = c.organization_info(doc.organization)
    head = _head(doc)
    from beeone_app.company.responsible import get_responsible

    chief = get_responsible(doc.organization, "chief_accountant", doc.posting_date) or {}
    accrual = frappe.get_doc("Payroll Accrual", doc.payroll_accrual) if doc.get("payroll_accrual") else None
    lines = {}
    # 1С: лише «Взносы», «ВзносыФОТ», «НДФЛ» — податки й внески; аліменти, профспілкові внески, виконавчі листи не виводяться
    for table, methods in (("deductions", ("pit", "military_levy")), ("contributions", ("ssc",))):
        for row in (accrual.get(table) if accrual else None) or []:
            kind = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, ["title", "calc_method"], as_dict=True) or {}
            if kind.get("calc_method") not in methods:
                continue
            title = kind.get("title") or ""
            if kind.get("calc_method") == "pit":
                title = "ПДФО"  # 1С: СтатьяНалоговойДекларации = "НДФЛ" → НСтр uk «ПДФО»
            base, amount = lines.get(title, (0.0, 0.0))
            lines[title] = (base + flt(row.base_amount), amount + flt(row.amount))
    period = getdate(doc.pay_period)
    start, end = period.replace(day=1), frappe.utils.get_last_day(period)
    parts = [("ШапкаДокумента", {
        "НазваниеОрганизации": (info.get("ПолноеНаименование") or "").upper(),
        "НазваниеПодразделенияОрганизации": _title("Business Unit", doc.get("department")),
        "СуммаДок": "", "ДолжностьРуководителя": head["position"], "ФИОРуководителя": dstu_name(head["full"]),
        "ФИОГлБуха": dstu_name(chief.get("person_name") or ""), "НомерДок": c.number_for_print(doc),
        "ДатаДок": getdate(doc.posting_date), "НачПериода": start, "КонПериода": end}),
        ("Шапка", {})]
    n = 0
    for title, (base, amount) in lines.items():
        if not base and not amount:
            continue
        n += 1
        parts.append(("Строка", {"НомерСтроки": n, "СтатьяНалоговойДекларации": title, "БазаВзноса": base, "Сумма": amount}))
    parts.append(("Подвал", {}))
    return parts


# ------------------------------------------------------------------ Табель, форма П-5 (Отчеты.ТиповаяФормаП5)
# позначка табеля BeeOne → (буквений код 1С, графа неявок `ГрафаНеявок`): Работа «Я»; відпустка (основна) — графа 1;
# тимчасова непрацездатність «ТН» — 10; простій «П» — 7; неявки з нез'ясованих причин «НЗ» — 11; відрядження «ВД» —
# робочий час (графа 0, як `РабочееВремя`)
TIMESHEET_MARKS = {"worked": ("Я", 0), "vacation": ("В", 1), "sick": ("ТН", 10), "business_trip": ("ВД", 0),
    "absent": ("НЗ", 11), "idle": ("П", 7)}
TIMESHEET_PAGE = {"orientation": "landscape", "margins_mm": (0.0, 10.0, 0.0, 10.0)}  # ОриентацияСтраницы.Ландшафт, поля 0


def _hours(value):
    """1С `Формат(Число)`: «8», «7,5»."""
    return mxl.format_value(flt(value))


def timesheet_p5_parts(doc):
    """1С `Отчеты.ТиповаяФормаП5.СформироватьОтчет(…, "Табель")`: шапка, колонтитул, рядок на працівника (символи й години
    по днях місяця, підсумки, неявки по графах 1–12), підсумки, підвал. Умовні позначення, примітка й групування
    підрозділів вимкнені (реквізити звіту без початкових значень), як при друку з документа."""
    _check_right()
    from beeone_app.company.responsible import get_responsible

    info = c.organization_info(doc.organization)
    head = get_responsible(doc.organization, "head", doc.posting_date) or {}
    boss = _employee_signer(doc.get("responsible"))
    period = getdate(doc.period_month)
    start, end = period.replace(day=1), frappe.utils.get_last_day(period)
    by_employee = {}
    for row in doc.get("days") or []:
        by_employee.setdefault(row.employee, []).append(row)
    people = sorted(((_person(e)["name"], e) for e in by_employee))
    tpl = c.template(TIMESHEET_P5)
    per_page = _rows_per_page(tpl, "Строка", ("Шапка", "Колонтитул", "Итоги", "Подвал"), landscape=True,
        margins=TIMESHEET_PAGE["margins_mm"])
    parts = [("Шапка", {"ИмяОрганизации": (info.get("ПолноеНаименование") or "").upper(), "ИмяПодразделения": "",
        "ЕДРПОУ": info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or "", "ДатаЗаполнения": getdate(doc.posting_date),
        "ДатаНач": start, "ДатаКон": end}), ("Колонтитул", {})]
    totals = dict(days=0, hours=0.0, overtime=0.0, night=0.0, holiday=0.0)
    for n, (_name, employee) in enumerate(people, 1):
        if n > 1 and (n - 1) % per_page == 0:
            parts += [PAGE_BREAK, ("Колонтитул", {})]
        parts.append(("Строка", _timesheet_row(n, employee, by_employee[employee], period, totals)))
    parts.append(("Итоги", {"ДниЗаМесяцВсего": totals["days"], "ЧасыЗаМесяцВсего": totals["hours"],
        "СверхурочныеВсего": totals["overtime"], "НочныеВсего": totals["night"], "ВечерниеВсего": 0,
        "ВыходныеИПраздникиВсего": totals["holiday"]}))
    parts.append(("Подвал", {"ДолжностьОтветственного": boss["position"], "ФИООтветственного": dstu_name(boss["name"]),
        "ДолжностьРуководителя": head.get("position_name") or "", "ФИОРуководителя": dstu_name(head.get("person_name") or ""),
        "ДолжностьКадровика": "", "ФИОКадровика": ""}))
    return parts


def _employee_signer(employee):
    if not employee:
        return {"position": "", "name": ""}
    return {"position": _position_of_employee(employee), "name": c.person_position_name(employee=employee)}


def _position_of_employee(employee):
    return _title("Position", frappe.db.get_value("Employee", employee, "position"))


def _timesheet_row(number, employee, days, period, totals):
    person = _person(employee)
    individual = frappe.db.get_value("Employee", employee, "individual")
    gender = frappe.db.get_value("Individual", individual, "gender") if individual else None
    full = person["name"].split()
    params = {"НомерПП": number, "ТабельныйНомер": person["number"], "Пол": {"male": "ч", "female": "ж"}.get(gender, ""),
        "ФИО": c_short(full), "Должность": _position_of_employee(employee),
        "Оклад": _previous_salary(employee, frappe.utils.get_last_day(period))}
    row = dict(days=0, hours=0.0, overtime=0.0, night=0.0, holiday=0.0)
    absence_days, absence_hours = {}, {}
    for d in sorted(days, key=lambda r: getdate(r.work_date)):
        code, column = TIMESHEET_MARKS.get(d.mark, ("", 0))
        if d.mark == "day_off" or not code:
            continue  # 1С: ВыходныеДни не виводяться
        day = getdate(d.work_date).day
        symbols, hours = [code], []
        worked = flt(d.hours)
        if column == 0:
            regular = worked - flt(d.overtime_hours) - flt(d.holiday_hours) - flt(d.holiday_overtime_hours)
            hours.append(_hours(regular))
            for special, kind in ((d.overtime_hours, "НУ"), (d.holiday_hours, "РВ"), (d.night_hours, "РН")):
                if flt(special):
                    symbols.append(kind)
                    hours.append(_hours(special))
            row["overtime"] += flt(d.overtime_hours)
            row["holiday"] += flt(d.holiday_hours)
            row["night"] += flt(d.night_hours)
            if worked:
                row["days"] += 1
                row["hours"] += worked
        else:
            absence_days[column] = absence_days.get(column, 0) + 1
            absence_hours[column] = absence_hours.get(column, 0.0) + flt(d.hours)
        params[f"Символ{day}"] = "/".join(symbols)
        params[f"ДополнительноеЗначение{day}"] = "/".join(hours)
    params.update({"ДниЗаМесяц": row["days"], "ЧасыЗаМесяц": row["hours"], "Сверхурочные": row["overtime"],
        "Ночные": row["night"], "Вечерние": 0, "ВыходныеИПраздники": row["holiday"]})
    for column, value in absence_days.items():
        params[f"НеявкиДни{column}"] = value
    for column, value in absence_hours.items():
        if value:
            params[f"НеявкиЧасы{column}"] = value
    params["НеявкиВсегоДни"] = sum(absence_days.values())
    params["НеявкиВсегоЧасы"] = sum(absence_hours.values())
    for key in ("days", "hours", "overtime", "night", "holiday"):
        totals[key] += row[key]
    return params


# ------------------------------------------------------------------ Розрахунок середньої (НачислениеОтпускаРаботникамОрганизаций.ПечатьСредняя)
VACATION_KIND_TITLES = {"annual_main": "Оплата за середнім (відпустка основна)", "annual_additional": "Оплата за середнім (відпустка додаткова)",
    "study": "Відпустка у зв'язку з навчанням", "unpaid": "Відпустка за свій рахунок", "unpaid_statutory": "Відпустка за свій рахунок",
    "maternity": "Відпустка у зв'язку з вагітністю і пологами", "childcare": "Відпустка для догляду за дитиною"}


def vacation_average_parts(doc):
    """1С `ПечатьСредняя`: шапка, таблиця «Розрахунок середнього заробітку» (рік, місяць, дохід по видах розрахунку, відпрацьовано,
    календарні дні, коефіцієнт; підсумки — область «Присоединить» колонок `ВидРасчета`), середня, нарахування, підвал.
    BeeOne зберігає базу по місяцях одним сумарним значенням (`Average Earnings Month`), тож колонка виду розрахунку одна;
    «відпрацьовано днів/годин» і коефіцієнт підвищення окладів у документі не ведуться."""
    _check_right()
    info = c.organization_info(doc.organization)
    person = _person(doc.employee)
    tin = _tin(doc.employee)
    months = sorted(doc.get("earnings") or [], key=lambda r: getdate(r.month))
    kind_title = "Заробітна плата"
    header = [(0, 1, {}), (2, 2, {"ВидРасчета": kind_title}), (3, 7, {})]
    rows_plan = [(15, 16, header, {15})]
    total_days, total = 0, 0.0
    for r in months:
        d = getdate(r.month)
        rows_plan.append((17, 17, [(0, 1, {"Год": str(d.year), "Месяц": MONTHS_NOMINATIVE[d.month - 1].capitalize()}),
            (2, 2, {"Результат": flt(r.counted)}),
            (3, 8, {"КалендарныеДни": r.days or 0, "КоэффициентПовышенияОкладов": 1})], set()))
        total_days += r.days or 0
        total += flt(r.counted)
    rows_plan.append((18, 18, [(0, 1, {"ЧислоМесяцев": len(months)}), (2, 2, {"Результат": total}),
        (3, 8, {"КалендарныеДни": total_days})], set()))
    parts = [("Шапка", {"Номер": c.number_for_print(doc), "Дата": c.date_short(doc.posting_date), "Сотрудник": person["name"],
        "КодПоДРФО": tin, "Организация": info.get("ПолноеНаименование") or "", "ТабельныйНомер": person["number"],
        "ДатаНачала": c.date_short(doc.date_from), "ДатаОкончания": c.date_short(doc.date_to),
        "ПериодРасчетаСреднегоНачало": c.date_short(doc.period_from) if doc.period_from else "",
        "ПериодРасчетаСреднегоКонец": c.date_short(doc.period_to) if doc.period_to else ""}),
        ("\\j", rows_plan),
        ("Шапка2", {"СредняяТекст": "Середньоденна (по календарних):", "СуммаСредней": flt(doc.average_daily)}),
        ("СтрокаНачисления", {"ДатаНачала": getdate(doc.date_from), "ДатаОкончания": getdate(doc.date_to),
            "ВидРасчета": VACATION_KIND_TITLES.get(doc.vacation_kind, ""), "Результат": flt(doc.amount),
            "НормаДней": "", "НормаЧасов": "", "КалендарныеДни": doc.days or 0}),
        ("ИтогиНачислений", {"Результат": flt(doc.amount), "НормаДней": "", "НормаЧасов": "", "КалендарныеДни": doc.days or 0}),
        ("Подвал", {"Ответственный": c.person_position_name(user=doc.get("responsible"))})]
    return parts


FORMS = {
    "hire_p1_1995": (p1_1995_parts, P1_1995, None),
    "hire_p1_2008": (p1_2008_parts, P1_2008, None),
    "transfer_p5_1995": (p5_1995_parts, P5_1995, None),
    "dismissal_p8_1995": (p8_1995_parts, P8_1995, None),
    "dismissal_p4_2008": (p4_2008_parts, P4_2008, None),
    "vacation_p3_2008": (p3_2008_parts, P3_2008, None),
    "vacation_p6_1995": (p6_1995_parts, P6_1995, None),
    "vacation_average": (vacation_average_parts, AVERAGE, None),
    "accrual_pdfo": (pdfo_parts, PDFO, None),
    "accrual_vz": (vz_parts, VZ, None),
    "statement": (statement_parts, STATEMENT_2018, None),
    "statement_cash": (statement_cash_parts, STATEMENT_2018, None),
    "statement_bank": (statement_bank_parts, STATEMENT_2018, None),
    "statement_old": (statement_old_parts, STATEMENT_2009, None),
    "statement_cash_old": (statement_cash_old_parts, STATEMENT_2009, None),
    "statement_bank_old": (statement_bank_old_parts, STATEMENT_2009, None),
    "statement_taxes": (statement_taxes_parts, STATEMENT_TAXES, None),
    "timesheet_p5": (timesheet_p5_parts, TIMESHEET_P5, TIMESHEET_PAGE),
}
