# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The staff forms of the user's 1С:

- hire_notice — «Повідомлення про прийняття працівника на роботу» (1С: РегламентированныйОтчетУведомлениеОПриемеРаботника):
  the employees hired by the posted «Прийом, переведення, звільнення» of the period, one row each (РНОКПП, ПІБ, the
  order date, the start of the work, the kind of the employment, the position). Filed to ДПС before the work starts.
- disabled_10poi — 10-ПОІ «Звіт про зайнятість і працевлаштування осіб з інвалідністю» (1С: РегламентированныйОтчет10ПИ):
  the average staff, of them the persons with a disability (the «Пільга» of the individual names the disability),
  the wage fund, the average wage and the norm of the work places (4 % of the staff, one place for 8–25 employees).
- vacancies_3pn — 3-ПН «Інформація про попит на робочу силу (вакансії)» (1С: РегламентированныйОтчет3ПН): the staff
  of the organization; the vacancies (position, number, wage) are entered by hand in «Показники».
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.forms import common as c

KINDS = {"main": "основне місце роботи", "part_time": "за сумісництвом", "civil_contract": "цивільно-правовий договір"}
DISABILITY_WORDS = ("інвалід", "disab")


def hires(organization, date_from, date_to):
    rows = frappe.db.sql(
        """select h.name as document, h.posting_date, e.effective_date, e.employee, e.employment_type, e.position
           from `tabHire Transfer Dismissal Employee` e join `tabHire Transfer Dismissal` h on h.name = e.parent
           where h.docstatus = 1 and h.operation_kind = 'hire' and h.organization = %s
             and coalesce(e.effective_date, h.posting_date) between %s and %s
           order by coalesce(e.effective_date, h.posting_date), h.name, e.idx""",
        (organization, getdate(date_from), getdate(date_to)), as_dict=True)
    out = []
    for n, r in enumerate(rows, 1):
        individual = frappe.db.get_value("Employee", r.employee, "individual")
        person = frappe.db.get_value("Individual", individual, ["full_name", "tax_id"], as_dict=True) or {} if individual else {}
        out.append({"row_no": n, "tin": person.get("tax_id") or "", "full_name": person.get("full_name") or r.employee,
                    "order_date": str(r.posting_date), "work_start": str(r.effective_date or r.posting_date),
                    "employment": KINDS.get(r.employment_type, r.employment_type or ""),
                    "position": frappe.db.get_value("Position", r.position, "title") if r.position else "",
                    "source_type": "Hire Transfer Dismissal", "source": r.document})
    return out


def hire_notice(filters=None):
    f = frappe._dict(filters or {})
    rows = hires(f.organization, f.date_from, f.date_to)
    data = [c.line("1", "Кількість працівників у повідомленні", len(rows))]
    return c.COLUMNS, data + rows


def hire_notice_controls(filters):
    f = frappe._dict(filters or {})
    rows = hires(f.organization, f.date_from, f.date_to)
    missing = [r["full_name"] for r in rows if not r["tin"]]
    return [c.check("ПП-1", "РНОКПП усіх працівників заповнено", not missing, ", ".join(missing[:10])),
            c.check("ПП-2", "У періоді є прийняті працівники", bool(rows), "Прийомів за період немає", warning=True)]


def _disabled(organization, date_to):
    count = 0
    for e in c.employees_on(organization, date_to):
        if not e.individual:
            continue
        benefit = frappe.db.get_value("Individual", e.individual, ["social_benefit", "benefit_category"], as_dict=True) or {}
        text = (benefit.get("benefit_category") or "").lower()
        if any(w in text for w in DISABILITY_WORDS):
            count += 1
    return count


def _wage_fund(organization, date_from, date_to):
    return flt(frappe.db.sql(
        """select coalesce(sum(i.amount), 0) from `tabPayroll Accrual Item` i join `tabPayroll Accrual` a on a.name = i.parent
           where a.docstatus = 1 and a.organization = %s and a.posting_date between %s and %s""",
        (organization, getdate(date_from), getdate(date_to)))[0][0])


def norm_places(staff):
    if staff > 25:
        return round(staff * 0.04)
    return 1 if staff >= 8 else 0


def _is_disabled(person):
    text = ((person or {}).get("benefit_category") or "").lower()
    return any(w in text for w in DISABILITY_WORDS)


def disabled_values(organization, date_from, date_to):
    from beeone_app.tax_reporting.blanks.forms import _staff_common as sc

    staff = c.average_headcount(organization, date_from, date_to)
    # line 02 is the average number of the staff with a disability (not the number at the end of the year)
    disabled = sc.average(organization, date_from, date_to, where=_is_disabled)
    fund = _wage_fund(organization, date_from, date_to)
    norm = norm_places(staff)
    # the lines of the form 10-ПОІ (наказ Мінсоцполітики № 591 від 27.08.2020): 03 — the norm of the work places,
    # 04 — the wage fund (thousands), 05 — the average yearly wage, 06 — the sanction for the places not filled
    average = round(fund / staff, 2) if staff else 0
    return {"01": staff, "02": disabled, "03": norm, "04": round(fund / 1000, 1), "05": average,
            "06": round(average * max(norm - disabled, 0), 2)}


def disabled_10poi(filters=None):
    f = frappe._dict(filters or {})
    v = disabled_values(f.organization, f.date_from, f.date_to)
    titles = {"01": "Середньооблікова кількість штатних працівників облікового складу, осіб",
              "02": "з них: середньооблікова кількість штатних працівників з інвалідністю, осіб",
              "03": "Кількість осіб з інвалідністю, які повинні працювати на робочих місцях (норматив), осіб",
              "04": "Фонд оплати праці штатних працівників, тис. грн",
              "05": "Середньорічна заробітна плата штатного працівника, грн",
              "06": "Сума адміністративно-господарських санкцій за невиконання нормативу, грн"}
    return c.COLUMNS, [c.line(code, titles[code], value) for code, value in v.items()]


def disabled_controls(filters):
    f = frappe._dict(filters or {})
    v = disabled_values(f.organization, f.date_from, f.date_to)
    short = max(v["03"] - v["02"], 0)
    return [c.check("ПОІ-1", "Норматив робочих місць для осіб з інвалідністю виконано", short == 0,
                    f"Не вистачає {short} місць: санкція {v['06']} грн (середньорічна зарплата × місця)", warning=True)]


def vacancies_3pn(filters=None):
    f = frappe._dict(filters or {})
    staff = len(c.employees_on(f.organization, f.date_to))
    return c.COLUMNS, [c.line("1", "Кількість працівників на кінець періоду, осіб", staff),
                       c.line("2", "Кількість вакансій, місць (введіть)", 0),
                       c.line("3", "Посади вакансій (введіть)", "")]
