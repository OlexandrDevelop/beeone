# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""1-ПВ (квартальна) «Звіт з праці» (наказ Держстату у редакції 2024) on the blank of 1С (ПоТруду «ФормаОтчета2024Кв»).

The lines are counted from the staff data of the quarter:
- I. 3020 / 3040 — hired / dismissed staff employees (the posted «Прийом, переведення, звільнення»), 3050 — dismissed
  because of the changes in the organization (the reason names скорочення / реорганізацію / ліквідацію), 3060 — the
  turnover (the rest), 3070 — the staff at the end of the quarter, 3080 — of them at part time («сумісництво»);
  column 2 — women;
- III. the wage fund (наказ Держстату № 5): 5010 = 5020 + 5030 + 5060, 5020 — the basic wage (the kinds by salary,
  hourly, piecework), 5030 — the additional one (the rest of the kinds of the wage fund), 5051 — the indexation,
  5090 — the pay for the time not worked (the vacation pay); thousands with one decimal;
- IV. 7010 — the women (average number, wage fund), 7030 — the external part-timers, 7040 — the civil-law contractors.
The man-hours are from the posted timesheets; the lines HiveFirm has no data for (II, V) stay empty.
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.blanks.forms import _staff_common as s

QUARTERS = {1: "I", 2: "II", 3: "III", 4: "IV"}
STRUCTURAL = ("скороч", "реорган", "ліквід", "ликвид", "сокращ", "штат")
BASIC = ("salary", "hourly", "piecework")


def _fund(doc):
    """Rows (amount, kind code, calc method, employment type, gender) of the accruals of the wage fund of the quarter."""
    return frappe.db.sql(
        """select r.amount, k.code, k.calc_method, h.employment_type, i.gender
           from `tabPayroll Register` r
           join `tabEarning Deduction Kind` k on k.name = r.earning_kind
           join `tabEmployee` e on e.name = r.employee
           left join `tabIndividual` i on i.name = e.individual
           left join (select employee, max(period) as period from `tabEmployee History` where period <= %(last)s
                      group by employee) hh on hh.employee = e.name
           left join `tabEmployee History` h on h.employee = hh.employee and h.period = hh.period
           where r.organization = %(org)s and r.record_kind = 'accrued' and k.earning_class = 'accrual'
             and k.in_ssc_base = 1 and r.pay_period between %(first)s and %(last)s""",
        {"org": doc.organization, "first": getdate(doc.period_from), "last": getdate(doc.period_to)}, as_dict=True)


def _hours(doc, where=None):
    rows = frappe.db.sql(
        """select d.employee, sum(d.hours) from `tabTimesheet` t join `tabTimesheet Day` d on d.parent = t.name
           where t.docstatus = 1 and t.organization = %s and d.mark = 'worked' and t.period_month between %s and %s
           group by d.employee""", (doc.organization, getdate(doc.period_from), getdate(doc.period_to)))
    if not where:
        return sum(flt(r[1]) for r in rows)
    individuals = dict(frappe.get_all("Employee", filters={"name": ["in", [r[0] for r in rows] or [""]]},
                                      fields=["name", "individual"], as_list=True))
    people = s.people(set(individuals.values()))
    return sum(flt(r[1]) for r in rows if where(people.get(individuals.get(r[0])) or {}))


def values(doc):
    org, start, end = doc.organization, getdate(doc.period_from), getdate(doc.period_to)
    v = {}

    def pair(line, items):
        """Column 1 — all, column 2 — women; items: [individual…]."""
        people = s.people({i for i in items if i})
        v[f"П{line}_1"] = s.num(len(items))
        v[f"П{line}_2"] = s.num(sum(1 for i in items if s.women(people.get(i))))

    staff = lambda r: (r.employment_type or "main") == "main"  # noqa: E731
    hired = [r for r in s.moves(org, start, end, "hire") if staff(r)]
    dismissed = s.moves(org, start, end, "dismissal")
    structural = [r for r in dismissed if any(w in (r.dismissal_reason or "").lower() for w in STRUCTURAL)]
    turnover = [r for r in dismissed if r not in structural]
    pair("3020", [r.individual for r in hired])
    pair("3040", [r.individual for r in dismissed])
    pair("3050", [r.individual for r in structural])
    pair("3060", [r.individual for r in turnover])
    at_end = s.working_on(org, end)
    pair("3070", [ind for _e, ind, kind in at_end if kind in (None, "", "main")])
    pair("3080", [ind for _e, ind, kind in at_end if kind == "part_time"])

    fund = _fund(doc)
    main = [r for r in fund if (r.employment_type or "main") == "main"]
    basic = sum(flt(r.amount) for r in main if r.calc_method in BASIC and "vacation" not in (r.code or ""))
    additional = sum(flt(r.amount) for r in main) - basic
    v["П5010_1"] = s.thousand1(basic + additional)
    v["П5020_1"] = s.thousand1(basic)
    v["П5030_1"] = s.thousand1(additional)
    v["П5051_1"] = s.thousand1(sum(flt(r.amount) for r in main if "index" in (r.code or "")))
    v["П5090_1"] = s.thousand1(sum(flt(r.amount) for r in main if "vacation" in (r.code or "")))

    v["П7010_1"] = s.num(s.average(org, start, end, where=s.women))
    v["П7010_2"] = s.thousand1(sum(flt(r.amount) for r in main if r.gender == "female"))
    v["П7010_3"] = s.num(_hours(doc, s.women))
    part_days = {k: x for k, x in s.days_by_employee(org, start, end).items() if x[1] == "part_time"}
    days = (end - start).days + 1
    v["П7030_1"] = s.num(round(sum(x[2] for x in part_days.values()) / days)) if days else ""
    v["П7030_2"] = s.thousand1(sum(flt(r.amount) for r in fund if r.employment_type == "part_time"))
    v["П7040_1"] = s.num(s.average(org, start, end, staff=False))
    v["П7040_2"] = s.thousand1(sum(flt(r.amount) for r in fund if r.employment_type == "civil_contract"))
    return v


def pages(doc, head):
    info = s.org_info(doc.organization)
    end = getdate(doc.period_to)
    head_name, _tin = s.person(doc.organization, "head")
    quarter = (end.month - 1) // 3 + 1
    v = {
        "ПериодОтчета": f"за {QUARTERS[quarter]} квартал {end.year} року", "ОргНазв": info.name,
        "ОргЮрАдрес": info.address, "ОргАдрес": info.place, "ОргДиректор": head_name, "Телефон": info.phone,
        "EMAIL": info.email,
    }
    s.digits("ЕДРПОУ", info.code, 8, v, sep="_")
    kved = (info.kved or "").replace(" ", "")
    for n, ch in enumerate(kved[:5], 1):
        v[f"KVED{n}"] = ch
    v.update(values(doc))
    if not any(val for key, val in v.items() if key.startswith("П")):
        v["H001"] = "X"  # «у випадку відсутності даних необхідно поставити позначку»
    return [(s.sheet("stat_labour"), v, {})]
