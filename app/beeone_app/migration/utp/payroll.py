"""Зарплата 1С УТП (Україна 1.2) → BeeOne: кадрові документи, нарахування, платіжні відомості, виплати й податки (T-2543).

bench --site <site> execute beeone_app.migration.utp.payroll.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

Що чим стає (у порядку дат 1С, один потік подій):
- ПриемНаРаботуВОрганизацию / КадровоеПеремещениеОрганизаций / УвольнениеИзОрганизаций → «Прийом, переведення,
  звільнення» (hire / transfer / dismissal); дата рядка — ДатаПриема / ДатаНачала / ДатаУвольнения 1С, оклад — Показатель1
  виду «Оклад». Непроведений документ 1С — чернетка, позначений на видалення — не переноситься.
- НачислениеЗарплатыРаботникамОрганизаций / НачислениеОтпускаРаботникамОрганизаций → «Нарахування зарплати» (одне на
  документ 1С), лише ті, що мають рухи в регістрі ВзаиморасчетыСРаботникамиОрганизаций: «ПредварительныйРасчет» (розрахунок
  першої половини місяця) рухів не має — місяць цілком нараховує документ кінця місяця. Нарахування — рядки «Начисления»
  (Результат); утримання — рухи ВзаиморасчетыПоНДФЛ цього реєстратора по співробітнику (ВидСтавки «Основная» → ПДФО,
  «ВоенныйСбор» → військовий збір; ПДФО з відпускних 1С рахує в документі кінця місяця); внески — рухи
  ВзаиморасчетыПоВзносамВФонды цього реєстратора (по співробітнику; рух без співробітника — пропорційно нарахованому), по
  аналітиках рядків нарахувань співробітника пропорційно сумі (остання частка — з округленням). Суми 1С беруться як є
  (`payroll_accrual._history()`); «Відображати в бухобліку» = 0 — проводки цих документів уже перенесено з 1С
  (бухоперації «Проводки з 1С: НачислениеЗарплаты…»), тож подвійних проводок немає.
- ПлатежноеПоручениеИсходящее «ПеречислениеЗП» → «Платіжна відомість» (картка, рахунок платежу, працівники й суми — рухи
  ВзаиморасчетыСРаботникамиОрганизаций цього платежу, затверджена) і перенесене «Списання з рахунку» стає видом «Виплата
  зарплати» з цією відомістю.
- ПлатежноеПоручениеИсходящее «ПеречислениеНалога» → перенесене «Списання з рахунку» стає «Сплатою податків»: податок —
  за рахунком дебету перенесеної з 1С проводки платежу (641 ПДФО, 642 військовий збір, 651 ЄСВ), період і розбивка — за
  рухами ВзаиморасчетыПоНДФЛ / ВзаиморасчетыПоВзносамВФонды платежу.
  Перетворення платежів не перепроводить їх: оновлюються шапка й рухи управлінських регістрів (рядок «Інші витрати» в
  «Доходах і витратах» зникає), а бухгалтерські проводки з 1С («Ledger Entry») лишаються як є.

Повторний запуск нічого не дублює (utp_map; перетворений платіж уже має вид). `dry` — усе в одній транзакції, наприкінці
звірка з 1С по місяцях і відкат.
"""

import time as _time
from collections import Counter, defaultdict

import frappe
from frappe.utils import cstr

from beeone_app.migration.utp.base import Context, date, empty, enum, num, text, time

HIRE = "Документ.ПриемНаРаботуВОрганизацию"
TRANSFER = "Документ.КадровоеПеремещениеОрганизаций"
DISMISSAL = "Документ.УвольнениеИзОрганизаций"
ACCRUAL = "Документ.НачислениеЗарплатыРаботникамОрганизаций"
VACATION = "Документ.НачислениеОтпускаРаботникамОрганизаций"
PAYMENT = "Документ.ПлатежноеПоручениеИсходящее"
HR_KINDS = {HIRE: "hire", TRANSFER: "transfer", DISMISSAL: "dismissal"}
# порядок у межах однієї дати й часу
ORDER = {HIRE: 1, TRANSFER: 2, ACCRUAL: 3, VACATION: 3, "payout": 5, "tax": 5, DISMISSAL: 7}

R_EMPLOYEES = "РегистрНакопления.ВзаиморасчетыСРаботникамиОрганизаций"
R_PIT = "РегистрНакопления.ВзаиморасчетыПоНДФЛ"
R_SSC = "РегистрНакопления.ВзаиморасчетыПоВзносамВФонды"

# вид розрахунку 1С (назва) → вид нарахування BeeOne
EARNING_KINDS = {
    "Оклад по дням": "salary", "Оклад по часам": "salary", "Оклад": "salary",
    "Индексация зарплаты": "indexation",
    "Компенсация отпуска": "vacation_comp", "Оплата отпуска": "vacation_pay", "Отпуск основной": "vacation_pay",
    "Премия": "bonus", "Оплата по больничному листу": "sick_pay",
}
INDEXATION = {"code": "indexation", "title": "Індексація зарплати", "earning_class": "accrual", "calc_method": "manual",
    "is_taxable": 1, "in_ssc_base": 1, "calc_order": 10,
    "comment": "Перенесено з 1С УТП (вид розрахунку «Индексация зарплаты»)"}
TAX_BY_ACCOUNT = {"641": "pit", "642": "military_levy", "651": "ssc"}
PIT_RATE, MILITARY_LEVY_RATE = 18.0, 5.0


def _month(v):
    return (v or "")[:7]


def _r2(v):
    return round(float(v or 0) + 0.0, 2)


class Source:
    """Рухи регістрів 1С за реєстраторами."""

    def __init__(self, ctx):
        self.employees = defaultdict(list)  # guid реєстратора → рухи ВзаиморасчетыСРаботникамиОрганизаций
        self.pit = defaultdict(list)
        self.ssc = defaultdict(list)
        self.all = {"employees": [], "pit": [], "ssc": []}
        for key, name, index in (("employees", R_EMPLOYEES, self.employees), ("pit", R_PIT, self.pit), ("ssc", R_SSC, self.ssc)):
            for m in ctx.pkg.records(name):
                if not m.get("Активность", True):
                    continue
                m["_receipt"] = enum(m.get("ВидДвижения")) in ("Receipt", "Приход")
                index[m["Регистратор"]["ref"]].append(m)
                self.all[key].append(m)


# ---------------------------------------------------------------- довідники

def _department(ctx, v):
    """Підрозділ BeeOne за підрозділом організації 1С: перенесений або з тією самою назвою («Збут»); інакше None."""
    ok = lambda n: n and frappe.db.get_value("Business Unit", n, ["unit_type", "is_group", "deletion_mark"]) == ("department", 0, 0)  # noqa: E731
    name = ctx.ref(v, "Business Unit")
    if ok(name):
        return name
    title = text((ctx.get(v) or {}).get("Наименование"))
    name = title and frappe.db.get_value("Business Unit", {"title": title, "unit_type": "department", "is_group": 0, "deletion_mark": 0})
    return name if ok(name) else None


def _work_schedule(ctx, v):
    name = ctx.ref(v, "Work Schedule")
    if name and not frappe.db.get_value("Work Schedule", name, "deletion_mark"):
        return name
    return frappe.db.get_value("Work Schedule", {"deletion_mark": 0}, "name", order_by="creation")


def _default_department():
    from beeone_app.migration.utp.documents import default_department

    return default_department(None)


def _position(ctx, v):
    name = ctx.ref(v, "Position")
    return name if name and not frappe.db.get_value("Position", name, "deletion_mark") else None


def _employee(ctx, v):
    name = ctx.ref(v, "Employee")
    if not name:
        raise ValueError(f"співробітник 1С {v and v.get('ref')} не перенесений")
    return name


def _earning_kind(ctx, v):
    calc = ctx.get(v) or {}
    title = text(calc.get("Наименование"))
    kind = EARNING_KINDS.get(title)
    if not kind:
        raise ValueError(f"вид розрахунку 1С «{title}» не має відповідника в BeeOne")
    if kind == "indexation" and not frappe.db.exists("Earning Deduction Kind", "indexation"):
        kind = "bonus"
    return kind


def prepare(ctx, src):
    """Вид «Індексація зарплати» (у BeeOne немає) і спосіб виплати «картка» працівникам, яким 1С платила через банк."""
    if not frappe.db.exists("Earning Deduction Kind", "indexation"):
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
        doc = frappe.get_doc({"doctype": "Earning Deduction Kind", **INDEXATION, "income_expense_item": item})
        doc.insert(ignore_permissions=True)
        ctx.count("created Earning Deduction Kind indexation")
    paid = set()
    for refs in src.employees.values():
        for m in refs:
            if not m["_receipt"] and m["Регистратор"]["type"] == PAYMENT:
                emp = ctx.ref(m.get("Сотрудник"), "Employee")
                if emp:
                    paid.add(emp)
    for emp in sorted(paid):
        if frappe.db.get_value("Employee", emp, "payout_method") != "card":
            frappe.db.set_value("Employee", emp, "payout_method", "card", update_modified=False)
            ctx.count("Employee payout_method → card")


# ---------------------------------------------------------------- кадри

def _salary(r, employee_ref):
    for x in r.get("Начисления") or []:
        if (x.get("Сотрудник") or {}).get("ref") == employee_ref and num(x.get("Показатель1")):
            return num(x.get("Показатель1"))
    return 0


def hr_document(ctx, src, r):
    from beeone_app.migration.utp.documents import save

    return save(ctx, r, "Hire Transfer Dismissal", hr_values(ctx, r), submit=bool(r.get("Проведен")))


def hr_values(ctx, r):
    """Значення «Прийому, переведення, звільнення» за кадровим документом 1С (і для обміну з 1С, sync.py)."""
    kind = HR_KINDS[r["_type"]]
    org = ctx.ref(r.get("Организация"), "Organization")
    rows = []
    for row in r.get("РаботникиОрганизации") or []:
        emp = _employee(ctx, row.get("Сотрудник"))
        effective = date(row.get("ДатаПриема") or row.get("ДатаНачала") or row.get("ДатаУвольнения")) or date(r["Дата"])
        x = {"employee": emp, "effective_date": effective}
        if kind == "dismissal":
            reason = ctx.get(row.get("ПричинаУвольнения")) or ctx.get(row.get("ОснованиеУвольнения")) or {}
            x["dismissal_reason"] = text(reason.get("Наименование"), 140) or "Звільнення (1С)"
        else:
            x.update({"department": _department(ctx, row.get("ПодразделениеОрганизации")) or _default_department(),
                "position": _position(ctx, row.get("Должность")),
                "work_schedule": _work_schedule(ctx, row.get("ГрафикРаботы")),
                "employment_type": frappe.db.get_value("Employee", emp, "employment_type") or "main",
                "salary_amount": _salary(r, row["Сотрудник"]["ref"]) or None})
        rows.append(x)
    return {"posting_date": date(r["Дата"]), "posting_time": time(r["Дата"]), "operation_kind": kind, "organization": org,
        "comment": _note(r), "employees": rows, "earnings": [] if kind == "dismissal" else _hr_earnings(ctx, r)}


def _hr_earnings(ctx, r):
    """T-2738: ТЧ «Нарахування» наказу з 1С — планові нарахування «Начисления», крім окладу (колонка «Оклад») та індексації
    (BeeOne рахує її сам), і вид ЄСВ «ВзносыФОТ» для осіб з інвалідністю (решта ЄСВ — загальний, автоматично)."""
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import earning_kind_filters

    planned = set(frappe.get_all("Earning Deduction Kind", filters=earning_kind_filters(), pluck="name"))
    out, seen = [], set()
    for x in r.get("Начисления") or []:
        calc = ctx.get(x.get("ВидРасчета")) or {}
        kind = EARNING_KINDS.get(text(calc.get("Наименование")))
        emp = ctx.ref(x.get("Сотрудник"), "Employee")
        if not emp or kind not in planned or (emp, kind) in seen:
            continue
        seen.add((emp, kind))
        out.append({"employee": emp, "earning_kind": kind, "amount": num(x.get("Показатель1")) or None})
    for x in r.get("ВзносыФОТ") or []:
        tax = text((ctx.get(x.get("Налог")) or {}).get("Наименование")).lower()
        emp = ctx.ref(x.get("Сотрудник"), "Employee")
        if emp and "инвалид" in tax and frappe.db.exists("Earning Deduction Kind", "ssc_disabled") \
                and (emp, "ssc_disabled") not in seen:
            seen.add((emp, "ssc_disabled"))
            out.append({"employee": emp, "earning_kind": "ssc_disabled"})
    return out


def _note(r):
    kind = r["_type"].split(".", 1)[1]
    return "\n".join(x for x in (f"1С: {kind} {text(r.get('Номер'))} від {date(r['Дата'])}", text(r.get("Комментарий"))) if x)


# ---------------------------------------------------------------- нарахування

def _share(total, weights):
    """Розподіл суми пропорційно вагам; остання частка бере округлення."""
    total = _r2(total)
    s = sum(weights)
    out, rest = [], total
    for i, w in enumerate(weights):
        v = rest if i == len(weights) - 1 else (_r2(total * w / s) if s else 0.0)
        rest = _r2(rest - v)
        out.append(v)
    return out


def accrual_document(ctx, src, r):
    from beeone_app.migration.utp.documents import save

    vals = accrual_values(ctx, src, r)
    if vals is None:
        return None
    name = save(ctx, r, "Payroll Accrual", vals, submit=bool(r.get("Проведен")))
    from beeone_app.migration.utp.payroll_history import sync_accrual_dates

    sync_accrual_dates(ctx, src, r)
    return name


def accrual_values(ctx, src, r):
    """Значення «Нарахування зарплати» за документом 1С; None — документ без рухів (ПредварительныйРасчет)."""
    from beeone_app.migration.utp.documents import business_line

    ref = r["Ссылка"]["ref"]
    moves = src.employees.get(ref) or []
    if not any(m["_receipt"] for m in moves):
        ctx.count(f"skipped {r['_type'].split('.', 1)[1]} without register movements (ПредварительныйРасчет)")
        return None
    org = ctx.ref(r.get("Организация"), "Organization")
    pay_period = (r.get("ПериодРегистрации") or r["Дата"])[:8] + "01"
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import hr_department

    from beeone_app.migration.utp import expense_accounts_1c

    line = business_line(ctx)
    items = {}
    accruals = []
    for x in r.get("Начисления") or []:
        amount = _r2(num(x.get("Результат")))
        if not amount:
            continue
        emp = _employee(ctx, x.get("Сотрудник"))
        kind = _earning_kind(ctx, x.get("ВидРасчета"))
        if kind not in items:
            items[kind] = frappe.db.get_value("Earning Deduction Kind", kind, "income_expense_item") or \
                frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
        accruals.append({"employee": emp, "earning_kind": kind, "amount": amount,
            "qty": num(x.get("ОплаченоДнейЧасов")) or 0,
            "department": _department(ctx, x.get("ПодразделениеОрганизации")) or hr_department(emp, pay_period) or _default_department(),
            "business_line": line, "income_expense_item": items[kind],
            "expense_account": expense_accounts_1c.employee_account(ctx, (x.get("Сотрудник") or {}).get("ref"), r["Дата"])})
    # контроль: нарахування документа = прихід регістра розрахунків з працівниками
    by_emp = defaultdict(float)
    for a in accruals:
        by_emp[a["employee"]] += a["amount"]
    reg = defaultdict(float)
    for m in moves:
        if m["_receipt"]:
            reg[_employee(ctx, m.get("Сотрудник"))] += num(m.get("СуммаВзаиморасчетов"))
    diff = {e: _r2(by_emp.get(e, 0) - reg.get(e, 0)) for e in set(by_emp) | set(reg)}
    if any(diff.values()):
        raise ValueError(f"нарахування документа ≠ приходу ВзаиморасчетыСРаботниками: {diff}")

    # утримання: ПДФО і військовий збір — рухи ВзаиморасчетыПоНДФЛ реєстратора
    ded = defaultdict(lambda: [0.0, 0.0])
    for m in src.pit.get(ref) or []:
        if not m["_receipt"]:
            continue
        kind = "military_levy" if enum(m.get("ВидСтавки")) == "ВоенныйСбор" else "pit"
        acc = ded[(_employee(ctx, m.get("Сотрудник")), kind)]
        acc[0] += num(m.get("Доход"))
        acc[1] += num(m.get("Налог"))
    deductions = [{"employee": e, "earning_kind": k, "base_amount": _r2(b), "amount": _r2(t),
        "rate_percent": PIT_RATE if k == "pit" else MILITARY_LEVY_RATE}
        for (e, k), (b, t) in sorted(ded.items()) if _r2(t)]
    # контроль: утримання = витрата регістра розрахунків з працівниками цим документом (код НДФЛ)
    withheld = defaultdict(float)
    for m in moves:
        if not m["_receipt"]:
            if enum(m.get("КодОперации")) != "НДФЛ":
                raise ValueError(f"утримання 1С «{enum(m.get('КодОперации'))}» не переноситься")
            withheld[_employee(ctx, m.get("Сотрудник"))] += num(m.get("СуммаВзаиморасчетов"))
    by_emp_ded = defaultdict(float)
    for d in deductions:
        by_emp_ded[d["employee"]] += d["amount"]
    diff = {e: _r2(by_emp_ded.get(e, 0) - withheld.get(e, 0)) for e in set(by_emp_ded) | set(withheld)}
    if any(diff.values()):
        raise ValueError(f"ПДФО+ВЗ ≠ утриманню ВзаиморасчетыСРаботниками: {diff}")

    # внески: ЄСВ реєстратора по співробітниках; рух без співробітника — пропорційно нарахованому
    ssc = defaultdict(lambda: [0.0, 0.0, 0.0])  # employee → base, amount, rate
    for m in src.ssc.get(ref) or []:
        if not m["_receipt"]:
            continue
        rate = num(m.get("Ставка")) * 100 if num(m.get("Ставка")) <= 1 else num(m.get("Ставка"))
        base, amount = num(m.get("БазаВзноса") or m.get("База")), num(m.get("Результат"))
        if not empty(m.get("Сотрудник")):
            acc = ssc[_employee(ctx, m.get("Сотрудник"))]
            acc[0] += base
            acc[1] += amount
            acc[2] = rate
            continue
        emps = sorted(by_emp)
        for e, b, a in zip(emps, _share(base, [by_emp[e] for e in emps]), _share(amount, [by_emp[e] for e in emps])):
            ssc[e][0] += b
            ssc[e][1] += a
            ssc[e][2] = rate
    contributions = []
    for emp, (base, amount, rate) in sorted(ssc.items()):
        if not _r2(amount):
            continue
        if emp not in by_emp:
            raise ValueError(f"ЄСВ співробітника {emp} без його нарахувань у документі")
        combos = defaultdict(float)
        for a in accruals:
            if a["employee"] == emp:
                combos[(a["department"], a["business_line"], a["income_expense_item"])] += a["amount"]
        keys = list(combos)
        for key, b, a in zip(keys, _share(base, [combos[k] for k in keys]), _share(amount, [combos[k] for k in keys])):
            if not a:
                continue
            contributions.append({"employee": emp, "earning_kind": "ssc", "base_amount": b, "rate_percent": rate,
                "amount": a, "department": key[0], "business_line": key[1], "income_expense_item": key[2],
                "expense_account": contribution_account(ctx, r)
                    or next((x["expense_account"] for x in accruals if x["employee"] == emp), None)})

    return {"posting_date": date(r["Дата"]), "posting_time": time(r["Дата"]), "organization": org, "pay_period": pay_period,
        "comment": _note(r), "needs_recalc": 0, "reflect_in_ledger": 0, "reflect_in_management": 1,
        "accruals": accruals, "deductions": deductions, "contributions": contributions,
        "ledger_accruals": ledger_accruals(ctx, r)}


def ledger_accruals(ctx, r):
    """«Начисления проводки» 1С понад «Начисления» (T-2721): 1С пише в бухоблік нарахування, яке в управлінському обліку
    нарахував інший документ (компенсація відпустки — «Начисление отпуска»). Рядки «Нарахувань лише в бухобліку»."""
    from beeone_app.migration.utp import expense_accounts_1c

    def key(x):
        return ((x.get("Сотрудник") or {}).get("ref"), (x.get("ВидРасчета") or {}).get("ref"))

    base, extra, first = defaultdict(float), defaultdict(float), {}
    for x in r.get("Начисления") or []:
        base[key(x)] += num(x.get("Результат"))
    for x in r.get("НачисленияПроводки") or []:
        extra[key(x)] += num(x.get("Результат"))
        first.setdefault(key(x), x)
    codes = expense_accounts_1c.ctx_codes(ctx)

    def account_of(x, employee_ref):
        return expense_accounts_1c.code(x.get("СчетДт"), codes=codes) or expense_accounts_1c.employee_account(ctx, employee_ref, r["Дата"])

    def row(x, kind, amount, account):
        return {"employee": _employee(ctx, x.get("Сотрудник")), "earning_kind": kind, "amount": amount,
            "department": _department(ctx, x.get("ПодразделениеОрганизации")),
            "income_expense_item": frappe.db.get_value("Earning Deduction Kind", kind, "income_expense_item")
                or frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"}),
            "expense_account": account}

    rows = []
    # нараховане в бухобліку (особа 1С, рахунок) — для звірки з «ОтражениеВРеглУчете»
    persons = ctx.pkg.by_ref("Справочник.СотрудникиОрганизаций")
    person = lambda ref: ((persons.get(ref) or {}).get("Физлицо") or {}).get("ref")  # noqa: E731
    have, sample = defaultdict(float), {}
    for k, amount in extra.items():
        x = first[k]
        diff = _r2(amount - base.get(k, 0))
        account = account_of(x, k[0])
        have[(person(k[0]), account)] += amount
        sample.setdefault(person(k[0]), x)
        if diff:
            rows.append(row(x, _earning_kind(ctx, x.get("ВидРасчета")), diff, account))
    for x in r.get("Начисления") or []:
        k = key(x)
        sample.setdefault(person(k[0]), x)
        if k not in extra:
            have[(person(k[0]), account_of(x, k[0]))] += num(x.get("Результат"))
    # «ОтражениеВРеглУчете» — проводки 1С документа (бухгалтер може їх правити): різниця Кт 661 за особою й рахунком
    target = defaultdict(float)
    for e in r.get("ОтражениеВРеглУчете") or []:
        if e.get("НеОтражатьВБУ") or codes.get((e.get("СчетКт") or {}).get("ref")) != "661":
            continue
        dr = codes.get((e.get("СчетДт") or {}).get("ref"))
        if dr and dr != "661":
            target[((e.get("СубконтоКт1") or {}).get("ref"), dr)] += num(e.get("Сумма"))
    if target:
        for (who, account) in set(target) | set(have):
            diff = _r2(target.get((who, account), 0) - have.get((who, account), 0))
            x = sample.get(who)
            if diff and x and frappe.db.exists("Ledger Account", account):
                rows.append(row(x, _earning_kind(ctx, x.get("ВидРасчета")), diff, account))
    return rows


def contribution_account(ctx, r):
    """Рахунок ЄСВ документа 1С з «ОтражениеВРеглУчете» (Кт 651), якщо він один (T-2721)."""
    from beeone_app.migration.utp import expense_accounts_1c

    codes = expense_accounts_1c.ctx_codes(ctx)
    accounts = {codes.get((e.get("СчетДт") or {}).get("ref")) for e in r.get("ОтражениеВРеглУчете") or []
        if codes.get((e.get("СчетКт") or {}).get("ref")) == "651" and not e.get("НеОтражатьВБУ")}
    accounts.discard(None)
    return accounts.pop() if len(accounts) == 1 else None


def fill_ledger_accruals(path="/home/frappe/utp-dump", dry=True):
    """Разово (T-2721): «Нарахування лише в бухобліку» перенесених нарахувань — з «Начисления проводки» 1С; проводки
    документів (з 1С) не змінюються."""
    dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
    ctx = Context(path)
    filled = []
    for onec in (ACCRUAL, VACATION):
        for r in ctx.pkg.records(onec):
            name = ctx.map.get({"type": onec, "ref": r["Ссылка"]["ref"]}, "Payroll Accrual")
            if not name:
                continue
            frappe.db.delete("Payroll Accrual Ledger Row", {"parent": name, "parenttype": "Payroll Accrual"})
            account = contribution_account(ctx, r)
            if account:
                frappe.db.sql("""update `tabPayroll Accrual Contribution` set expense_account = %s
                    where parent = %s and parenttype = 'Payroll Accrual'""", (account, name))
            rows = ledger_accruals(ctx, r)
            docstatus = frappe.db.get_value("Payroll Accrual", name, "docstatus")
            for i, values in enumerate(rows, 1):
                frappe.get_doc({"doctype": "Payroll Accrual Ledger Row", "parent": name, "parenttype": "Payroll Accrual",
                    "parentfield": "ledger_accruals", "idx": i, "docstatus": docstatus, **values}).db_insert()
            if rows:
                filled.append(name)
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    print({"filled": filled, "dry": dry})
    return filled


# ---------------------------------------------------------------- платежі

def _rewrite_registers(doc):
    """Рухи управлінських регістрів перетвореного платежу; бухгалтерські проводки з 1С (Ledger Entry) не чіпаються."""
    from frappe.beeone.registers import meta as reg_meta
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    movements = doc._collect_movements()
    moment = posting.document_moment(doc)
    with register_write():
        for reg in reg_meta.movement_registers(doc.doctype):
            if reg == "Ledger Entry":
                continue
            RecordSet(reg, doc.doctype, doc.name, moment).replace(movements.get(reg) or [])


def _convert(doc, kind, **fields):
    from beeone_app.money.doctype.bank_payment.bank_payment_form import check_kind_fields

    amount = _r2(doc.document_amount)
    doc.operation_kind = kind
    for k, v in fields.items():
        doc.set(k, v)
    doc.income_expense_item = None
    doc.business_line = None
    check_kind_fields(doc)
    if _r2(doc.document_amount) != amount:
        raise ValueError(f"сума платежу змінилась: {amount} → {doc.document_amount}")
    doc.db_update()
    for row in doc.get("taxes") or []:
        row.parent, row.parenttype, row.parentfield = doc.name, doc.doctype, "taxes"
        row.db_insert()
    _rewrite_registers(doc)


def _bank_payment(ctx, r):
    name = ctx.ref(r["Ссылка"], "Bank Payment")
    if not name:
        raise ValueError("платіж 1С не перенесено як «Списання з рахунку»")
    doc = frappe.get_doc("Bank Payment", name)
    if doc.docstatus != 1:
        raise ValueError(f"{name} не проведено")
    return doc


def payout(ctx, src, r):
    """ПеречислениеЗП → платіжна відомість + «Виплата зарплати»."""
    from beeone_app.payroll import statement_payments

    doc = _bank_payment(ctx, r)
    if doc.operation_kind == "payroll":
        ctx.count("payout already converted")
        return doc.name
    if doc.operation_kind != "other":
        raise ValueError(f"{doc.name}: вид «{doc.operation_kind}», очікувався «other»")
    sheet = payout_statement(ctx, src, r, doc)
    _convert(doc, "payroll", payroll_sheet=sheet)
    statement_payments.on_payout_change(doc)
    return doc.name


def payout_statement(ctx, src, r, doc):
    """Платіжна відомість платежу ПеречислениеЗП (працівники й суми — рухи ВзаиморасчетыСРаботникамиОрганизаций платежу):
    наявна відомість цього платежу (зі зміненими сумами, якщо платіж змінено в 1С) або нова затверджена."""
    rows = [m for m in src.employees.get(r["Ссылка"]["ref"]) or [] if not m["_receipt"]]
    if not rows:
        raise ValueError("немає рухів ВзаиморасчетыСРаботникамиОрганизаций платежу")
    amounts = defaultdict(float)
    periods = Counter()
    for m in rows:
        amounts[_employee(ctx, m.get("Сотрудник"))] += num(m.get("СуммаВзаиморасчетов"))
        periods[(m.get("ПериодВзаиморасчетов") or r["Дата"])[:8] + "01"] += num(m.get("СуммаВзаиморасчетов"))
    total = _r2(sum(amounts.values()))
    if total != _r2(doc.document_amount):
        raise ValueError(f"сума рухів працівників {total} ≠ сумі платежу {doc.document_amount}")
    src_key = {"type": PAYMENT + ":statement", "ref": r["Ссылка"]["ref"]}
    sheet = ctx.map.get(src_key, "Payroll Statement")
    employees = [{"employee": e, "amount": _r2(a)} for e, a in sorted(amounts.items()) if _r2(a)]
    if sheet and frappe.db.exists("Payroll Statement", sheet):
        st = frappe.get_doc("Payroll Statement", sheet)
        if sorted((x.employee, _r2(x.amount)) for x in st.employees) != sorted((x["employee"], x["amount"]) for x in employees):
            st.set("employees", employees)
            st.flags.state_command = True
            st.flags.ignore_permissions = True
            st.save()
    else:
        pay_period = max(periods.items(), key=lambda kv: (kv[1], kv[0]))[0]
        st = frappe.get_doc({"doctype": "Payroll Statement", "posting_date": doc.posting_date, "posting_time": doc.posting_time,
            "organization": doc.organization, "pay_period": pay_period, "payout_method": "card", "statement_kind": "wages",
            "cash_account_type": "Bank Account", "cash_account": doc.bank_account, "state": "approved",
            "comment": _note(r), "employees": employees})
        st.flags.state_command = True  # затверджена: виплата 1С уже відбулася (без перевірки боргу на дату)
        st.flags.ignore_permissions = True
        st.insert()
        sheet = st.name
        ctx.map.set(src_key, "Payroll Statement", sheet)
    return sheet


def tax_payment(ctx, src, r):
    """ПеречислениеНалога → «Сплата податків»: податок — за рахунком дебету проводки 1С платежу."""
    doc = _bank_payment(ctx, r)
    if doc.operation_kind == "tax_payment":
        ctx.count("tax payment already converted")
        return doc.name
    if doc.operation_kind != "other":
        raise ValueError(f"{doc.name}: вид «{doc.operation_kind}», очікувався «other»")
    accounts = frappe.db.sql("""select account_dr, sum(amount) from `tabLedger Entry`
        where registrar_type = 'Bank Payment' and registrar = %s group by account_dr""", doc.name)
    taxes = {TAX_BY_ACCOUNT.get(a) for a, _s in accounts}
    if len(accounts) != 1 or None in taxes:
        raise ValueError(f"проводки 1С платежу не визначають податок: {accounts}")
    tax = taxes.pop()
    doc.set("taxes", tax_rows(ctx, src, r, doc, tax))
    _convert(doc, "tax_payment")
    return doc.name


def tax_of_payment(src, r):
    """Податок платежу ПеречислениеНалога за рухами регістрів 1С (для платежу без проводок 1С — обмін з 1С): рухи
    ВзаиморасчетыПоВзносамВФонды — ЄСВ, ВзаиморасчетыПоНДФЛ зі ставкою «ВоенныйСбор» — військовий збір, інакше ПДФО."""
    ref = r["Ссылка"]["ref"]
    if any(not m["_receipt"] for m in src.ssc.get(ref) or []):
        return "ssc"
    pit = [m for m in src.pit.get(ref) or [] if not m["_receipt"]]
    if not pit:
        raise ValueError("рухи регістрів 1С платежу не визначають податок")
    return "military_levy" if all(enum(m.get("ВидСтавки")) == "ВоенныйСбор" for m in pit) else "pit"


def tax_rows(ctx, src, r, doc, tax):
    """Рядки «Податки» платежу: період і розбивка — за рухами регістрів 1С платежу."""
    amount = _r2(doc.document_amount)
    # період і розбивка — за рухами регістрів 1С платежу
    periods = defaultdict(float)
    for m in (src.ssc if tax == "ssc" else src.pit).get(r["Ссылка"]["ref"]) or []:
        if m["_receipt"]:
            continue
        periods[(m.get("ПериодВзаиморасчетов") or m.get("НалоговыйПериод") or r["Дата"])[:8] + "01"] += \
            num(m.get("Результат") if tax == "ssc" else m.get("Налог"))
    day = date(r["Дата"])
    periods = {p: _r2(v) for p, v in periods.items() if _r2(v) and p <= day}
    if not periods or _r2(sum(periods.values())) != amount:
        from beeone_app.money.doctype.bank_payment.bank_payment_form import default_tax_period

        main = max(periods, key=periods.get) if periods else str(default_tax_period(doc))
        periods = {main: amount}
        ctx.count("tax payment: period not from registers (no or partial movements)")
    from beeone_app.money.doctype.bank_payment.bank_payment_form import CHARGE_KINDS

    return [{"tax": tax, "charge_kind": CHARGE_KINDS[tax], "tax_period": p, "amount": v} for p, v in sorted(periods.items())]


# ---------------------------------------------------------------- прогін

def events(ctx, src):
    out = []
    for t in (HIRE, TRANSFER, DISMISSAL, ACCRUAL, VACATION):
        for r in ctx.pkg.records(t):
            if r.get("ПометкаУдаления"):
                continue
            out.append((r["Дата"], ORDER[t], t, r))
    for r in ctx.pkg.records(PAYMENT):
        op = enum(r.get("ВидОперации"))
        if op not in ("ПеречислениеЗП", "ПеречислениеНалога") or r.get("ПометкаУдаления") or not r.get("Проведен"):
            continue
        kind = "payout" if op == "ПеречислениеЗП" else "tax"
        out.append((r["Дата"], ORDER[kind], kind, r))
    out.sort(key=lambda x: (x[0], x[1], cstr(x[3].get("Номер"))))
    return out


HANDLERS = {HIRE: hr_document, TRANSFER: hr_document, DISMISSAL: hr_document, ACCRUAL: accrual_document,
    VACATION: accrual_document, "payout": payout, "tax": tax_payment}


def run(path="/home/frappe/utp-dump", dry=True, limit=None):
    dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
    frappe.flags.in_migration_utp = True
    t0 = _time.time()
    ctx = Context(path)
    src = Source(ctx)
    org = frappe.db.get_value("Organization", {"title": "ВІМАКС ПРО"}, "name") or "000000001"
    before = _beeone_snapshot(org)
    prepare(ctx, src)
    if not dry:
        frappe.db.commit()
    done = 0
    for d, _o, kind, r in events(ctx, src):
        if limit and done >= int(limit):
            break
        done += 1
        label = f"{r['_type'].split('.', 1)[1]} {text(r.get('Номер'))} {d[:10]}"
        frappe.db.savepoint("utp_payroll")
        try:
            name = HANDLERS[kind](ctx, src, r)
            if name:
                ctx.count(f"ok {kind if kind in ('payout', 'tax') else kind.split('.', 1)[1]}")
            if not dry:
                frappe.db.commit()
        except Exception as e:
            frappe.db.rollback(save_point="utp_payroll")
            msg = f"{type(e).__name__}: {e}"
            if not isinstance(e, frappe.ValidationError):
                import traceback

                msg += " | " + " <- ".join(f"{f.filename.split('/apps/')[-1]}:{f.lineno}" for f in traceback.extract_tb(e.__traceback__)[-4:])
            ctx.log("doc", label, msg)
        frappe.local.message_log = []
    report = reconcile(ctx, src, org, before)
    print(f"\nstats: {dict(sorted(ctx.stats.items()))}\nerrors: {len(ctx.errors)} ({_time.time() - t0:.0f}s)", flush=True)
    for e in ctx.errors:
        print("  ", e)
    if dry:
        frappe.db.rollback()
        print("DRY: rolled back", flush=True)
    else:
        frappe.db.commit()
    return {"stats": ctx.stats, "errors": ctx.errors, "reconciliation": report}


# ---------------------------------------------------------------- звірка

def _months():
    out, y, m = [], 2025, 1
    while (y, m) <= (2026, 11):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _beeone_snapshot(org):
    """Витрати «Доходів і витрат» (P&L) і проводки перенесених платежів — до перенесення зарплати."""
    pnl = {k: float(v) for k, v in frappe.db.sql("""select to_char(posting_date, 'YYYY-MM'), sum(expense) from `tabIncome Expense`
        where organization = %s group by 1""", org)}
    ledger = frappe.db.sql("""select count(*), coalesce(sum(amount), 0) from `tabLedger Entry` where registrar_type = 'Bank Payment'""")[0]
    return {"pnl": pnl, "ledger": (int(ledger[0]), _r2(ledger[1]))}


def reconcile(ctx, src, org, before):
    months = _months()
    z = lambda: defaultdict(float)  # noqa: E731
    one = {k: z() for k in ("accrued", "pit", "ml", "ssc", "paid", "taxes", "flow")}
    for m in src.all["employees"]:
        if ctx.ref(m.get("Организация"), "Organization") != org:
            continue
        mon, v = _month(m["Период"]), num(m.get("СуммаВзаиморасчетов"))
        if m["_receipt"]:
            one["accrued"][mon] += v
            one["flow"][mon] += v
        else:
            one["flow"][mon] -= v
            if m["Регистратор"]["type"] == PAYMENT:
                one["paid"][mon] += v
    for m in src.all["pit"]:
        mon, v = _month(m["Период"]), num(m.get("Налог"))
        if m["_receipt"]:
            one["ml" if enum(m.get("ВидСтавки")) == "ВоенныйСбор" else "pit"][mon] += v
        else:
            one["taxes"][mon] += v
    for m in src.all["ssc"]:
        mon, v = _month(m["Период"]), num(m.get("Результат"))
        if m["_receipt"]:
            one["ssc"][mon] += v
        else:
            one["taxes"][mon] += v

    hf = {k: z() for k in ("accrued", "pit", "ml", "ssc", "paid", "taxes", "flow")}
    for kind, earning, mon, v in frappe.db.sql("""select record_kind, earning_kind, to_char(pay_period, 'YYYY-MM'), sum(amount)
            from `tabPayroll Register` where organization = %s group by 1, 2, 3""", org):
        key = {"accrued": "accrued", "employer_contribution": "ssc"}.get(kind) or ("ml" if earning == "military_levy" else "pit")
        hf[key][mon] += float(v)
    for rtype, mon, v in frappe.db.sql("""select registrar_type, to_char(posting_date, 'YYYY-MM'), sum(amount)
            from `tabPayroll Settlements` where organization = %s group by 1, 2""", org):
        hf["flow"][mon] += float(v)
        if rtype in ("Bank Payment", "Cash Payment"):
            hf["paid"][mon] -= float(v)
    for mon, v in frappe.db.sql("""select to_char(p.posting_date, 'YYYY-MM'), sum(t.amount) from `tabBank Payment Tax` t
            join `tabBank Payment` p on p.name = t.parent where p.docstatus = 1 and p.organization = %s
            and t.tax in ('pit', 'military_levy', 'ssc') group by 1""", org):
        hf["taxes"][mon] += float(v)
    after = _beeone_snapshot(org)

    cols = ("accrued", "pit", "ml", "ssc", "paid", "taxes")
    print("\nmonth   | " + " | ".join(f"{c:>21}" for c in cols) + " |   debt 1С / BeeOne   | P&L Δ / expected Δ")
    report, debt1, debt2, bad = [], 0.0, 0.0, 0
    for mon in months:
        debt1 += one["flow"][mon]
        debt2 += hf["flow"][mon]
        delta = _r2(after["pnl"].get(mon, 0) - before["pnl"].get(mon, 0))
        expected = _r2(hf["accrued"][mon] + hf["ssc"][mon] - hf["paid"][mon] - hf["taxes"][mon])
        row = {"month": mon, **{f"{c}_1c": _r2(one[c][mon]) for c in cols}, **{f"{c}_hf": _r2(hf[c][mon]) for c in cols},
            "debt_1c": _r2(debt1), "debt_hf": _r2(debt2), "pnl_delta": delta, "pnl_expected": expected}
        report.append(row)
        cells = []
        for c in cols:
            a, b = row[f"{c}_1c"], row[f"{c}_hf"]
            cells.append(f"{a:>10.2f}{'=' if a == b else '≠'}{b:>10.2f}")
            bad += a != b
        bad += row["debt_1c"] != row["debt_hf"]
        print(f"{mon} | " + " | ".join(cells) + f" | {row['debt_1c']:>10.2f}{'=' if row['debt_1c'] == row['debt_hf'] else '≠'}{row['debt_hf']:>10.2f} | {delta:>10.2f} / {expected:>10.2f}")
    tot = {c: (_r2(sum(one[c][m] for m in months)), _r2(sum(hf[c][m] for m in months))) for c in cols}
    print("total   | " + " | ".join(f"{a:>10.2f}{'=' if a == b else '≠'}{b:>10.2f}" for a, b in tot.values()))
    print(f"P&L expense 2025-01…2026-11: before {_r2(sum(before['pnl'].get(m, 0) for m in months))}, "
        f"after {_r2(sum(after['pnl'].get(m, 0) for m in months))}")
    print(f"Ledger Entry of Bank Payments (count, sum): before {before['ledger']}, after {after['ledger']}; "
        f"Payroll Accrual entries: {frappe.db.count('Ledger Entry', {'registrar_type': 'Payroll Accrual'})}")
    print(f"mismatching cells: {bad}", flush=True)
    return report


# ---------------------------------------------------------------- аванс (попередній розрахунок)

ADVANCE_PAYOUT_KIND = "Аванс (по предварительному расчету)"


def advance_values(ctx, r):
    """Значення «Розрахунку авансу» за «ПредварительныйРасчет» 1С (також обмін з 1С, sync.py)."""
    from decimal import Decimal

    from frappe.utils import getdate

    from beeone_app.payroll.doctype.payroll_advance.payroll_advance import _money, _rate

    org = ctx.ref(r.get("Организация"), "Organization")
    period = (r.get("ПериодРегистрации") or r["Дата"])[:8] + "01"
    per = {}
    for x in r.get("Начисления") or []:
        emp = _employee(ctx, x.get("Сотрудник"))
        row = per.setdefault(emp, {"accrued": 0.0, "worked": 0.0, "norm": 0.0})
        row["accrued"] += num(x.get("Результат"))
        row["worked"] += num(x.get("ОтработаноЧасов"))
        row["norm"] = max(row["norm"], num(x.get("НормаЧасовЗаМесяц")))
    start = getdate(period)
    pit_rate, levy_rate = _rate("pit", start), _rate("military_levy", start)
    rows = []
    for emp, v in per.items():
        accrued = Decimal(str(_money(v["accrued"])))
        pit = Decimal(str(_money(accrued * pit_rate / 100)))
        levy = Decimal(str(_money(accrued * levy_rate / 100)))
        rows.append({"employee": emp, "worked_hours": v["worked"], "norm_hours": v["norm"], "accrued": float(accrued),
                     "pit": float(pit), "military_levy": float(levy), "net_pay": float(accrued - pit - levy)})
    return {"organization": org, "pay_period": period, "period_end": date(r["Дата"]) if date(r["Дата"])[:7] == period[:7] else None,
            "posting_date": date(r["Дата"]), "posting_time": time(r["Дата"]), "comment": _note(r), "employees": rows}


def advances(path="/home/frappe/utp-dump", dry=True):
    """«ПредварительныйРасчет» 1С (НачислениеЗарплаты першої половини місяця, без рухів) → «Розрахунок авансу» (T-2546):
    рядки — «Начисления» по співробітнику (Результат, відпрацьовані й нормативні години), ПДФО й ВЗ за ставками місяця.
    Відомості 1С виду «Аванс (по предварительному расчету)» того ж місяця (перенесені «Відомостями на виплату») отримують
    посилання на розрахунок авансу."""
    from beeone_app.migration.utp.documents import doc_name

    frappe.flags.in_migration_utp = True
    ctx = Context(path)
    made, linked, errors = [], 0, []
    for r in ctx.pkg.records(ACCRUAL):
        if not (r.get("Проведен") and r.get("ПредварительныйРасчет")) or r.get("ПометкаУдаления"):
            continue
        src = {"type": ACCRUAL, "ref": r["Ссылка"]["ref"]}
        if ctx.map.get(src):
            continue
        frappe.db.savepoint("utp_advance")
        try:
            doc = frappe.get_doc({"doctype": "Payroll Advance", **advance_values(ctx, r)})
            doc.flags.ignore_permissions = True
            name = doc_name(r)
            if frappe.db.exists("Payroll Advance", name):
                from beeone_app.migration.utp.base import unique_name

                name = unique_name("Payroll Advance", name)
            doc.insert(set_name=name)
            doc.submit()
            ctx.map.set(src, "Payroll Advance", doc.name)
            made.append(doc.name)
        except Exception as e:
            frappe.db.rollback(save_point="utp_advance")
            errors.append(f"{r.get('Номер')} {r['Дата']}: {type(e).__name__}: {cstr(e)[:200]}")
    # the advance statements of 1С → the advance of the same month
    kinds = {k["Ссылка"]["ref"] for k in ctx.pkg.all("Справочник.ВидыВыплат") if text(k.get("Наименование")) == ADVANCE_PAYOUT_KIND}
    for r in ctx.pkg.records("Документ.ЗарплатаКВыплатеОрганизаций"):
        if (r.get("ВидВыплаты") or {}).get("ref") not in kinds:
            continue
        statement = ctx.map.get({"type": r["_type"], "ref": r["Ссылка"]["ref"]}, "Payroll Statement")
        if not statement:
            continue
        org = ctx.ref(r.get("Организация"), "Organization")
        period = (r.get("ПериодРегистрации") or r["Дата"])[:8] + "01"
        advance = frappe.db.get_value("Payroll Advance", {"organization": org, "pay_period": period, "docstatus": 1}, "name")
        if advance and frappe.db.get_value("Payroll Statement", statement, "payroll_advance") != advance:
            frappe.db.set_value("Payroll Statement", statement, "payroll_advance", advance, update_modified=False)
            linked += 1
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    result = {"advances": len(made), "statements_linked": linked, "errors": errors, "dry": bool(dry)}
    print(result)
    return result
