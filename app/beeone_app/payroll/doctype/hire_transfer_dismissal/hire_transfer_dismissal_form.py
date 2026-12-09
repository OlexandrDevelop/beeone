# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Hire Transfer Dismissal: behaviour of the header (ZAR-021) and of the rows employee / effective date (ZAR-022).

Source: docs/зарплата/кадрове-переміщення.md (Поведінка полів › Шапка; ТЧ «Співробітники» › №, Співробітник, Дата набрання чинності).
The condition columns (department, position, schedule, employment type, dismissal reason, salary) are ZAR-023.
The closed-period check on posting is ZAR-024.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.payroll.formdoc import set_value, append_row

DOCTYPE = "Hire Transfer Dismissal"
TABLE = "employees"

OPERATION_KINDS = ("hire", "transfer", "dismissal")
# columns of the table «Співробітники» shown for each kind of operation
HIRE_COLUMNS = ("department", "position", "work_schedule", "employment_type", "salary_amount")
# T-2560: the compensation of the unused vacation and the severance pay of a dismissal (optional, numbers)
COMPENSATION_COLUMNS = ("compensation_days", "compensation_average", "compensation_amount", "severance_amount")
DISMISSAL_COLUMNS = ("dismissal_reason", *COMPENSATION_COLUMNS)
NUMBER_COLUMNS = ("salary_amount", *COMPENSATION_COLUMNS)
COLUMNS_BY_KIND = {"hire": HIRE_COLUMNS, "transfer": HIRE_COLUMNS, "dismissal": DISMISSAL_COLUMNS}
ALL_COLUMNS = HIRE_COLUMNS + DISMISSAL_COLUMNS

CONFIRM_COLUMNS = "Очистити дані колонок, які не використовуються для цього виду операції?"
CONFIRM_ROWS = "Очистити список співробітників?"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_organization():
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _filled(value):
    return value not in (None, "", 0, 0.0)


def visible_row_fields(doc, row=None):
    """Columns of the table «Співробітники» shown for the operation kind of the document."""
    return set(COLUMNS_BY_KIND.get(doc.get("operation_kind") or "hire", HIRE_COLUMNS))


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_hire_transfer_dismissal(doc):
    kind = _context(doc).get("operation_kind")
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.operation_kind = kind if kind in OPERATION_KINDS else "hire"
    doc.organization = _user_organization()
    doc.responsible = None
    doc.owner = frappe.session.user
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_hire_transfer_dismissal(doc, source):
    # the number is assigned at the first save; the author is the current user
    doc.name = None
    doc.owner = frappe.session.user
    doc.posting_time = frappe.utils.nowtime()


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    if row is not None:
        return
    hidden = [c for c in ALL_COLUMNS if c not in visible_row_fields(doc)]
    rows = _rows(doc)
    if any(_filled(r.get(c)) for r in rows for c in hidden):
        confirm(CONFIRM_COLUMNS, key="clear_kind_columns")
    for r in rows:
        for c in hidden:
            set_value(r, c, 0 if c in NUMBER_COLUMNS else None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if row is not None:
        return
    if _rows(doc):
        confirm(CONFIRM_ROWS, key="clear_employees")
        set_value(doc, TABLE, [])


# ---------------------------------------------------------------- choice and availability


def _allowed_organizations():
    """The organizations the session user may use (RLS, User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    allowed = _allowed_organizations()
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


def _period_closed(doc):
    organization, day = doc.get("organization"), doc.get("posting_date")
    if not organization or not day:
        return False
    from beeone_app.company.policy import lock_date

    return lock_date(organization, day) is not None


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}; hiding never clears the value."""
    read_only = hidden = False
    if field in ("name", "owner"):
        read_only = True
    elif field in ("posting_date", "posting_time"):
        read_only = _period_closed(doc)
    elif field == "operation_kind":
        read_only = doc.get("docstatus") == 1
    elif field == "organization":
        from beeone_app.company.settings import is_enabled

        hidden = not is_enabled("use_multiple_organizations")
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    return [f for f in ("name", "owner", "posting_date", "posting_time", "operation_kind") if field_state(doc, f)["read_only"]]


# ---------------------------------------------------------------- rows: employee and effective date (ZAR-022)

CONFIRM_OVERWRITE = "Перезаписати введені значення?"
CURRENT_FIELDS = ("department", "position", "work_schedule", "employment_type")
DEFAULT_SCHEDULE = "schedule_five_day_8"


def _row_date(doc, row):
    return (row.get("effective_date") if row is not None else None) or doc.get("posting_date") or frappe.utils.nowdate()


def _title(employee):
    return frappe.db.get_value("Employee", employee, "title") or employee


def _date_text(value):
    return frappe.utils.formatdate(value, "dd.mm.yyyy")


def _is_working_on(employee, date):
    from beeone_app.payroll.employee_history import state_on

    state = state_on(employee, date)
    return bool(state and state["is_working"])


def _employee_state(employee):
    return frappe.db.get_value("Employee", employee, "state")


def _current_schedule(employee, date):
    """Work schedule of the latest history record on the date (state_on does not return it)."""
    rows = frappe.get_all(
        "Employee History",
        filters={"employee": employee, "period": ["<=", frappe.utils.getdate(date)]},
        fields=["work_schedule"],
        order_by="period desc, creation desc",
        limit_page_length=1,
        ignore_permissions=True,
    )
    return rows[0]["work_schedule"] if rows else None


def _last_record_date(employee):
    from beeone_app.payroll.employee_history import history

    records = history(employee)
    return records[-1]["period"] if records else None


def _predefined_schedule():
    return frappe.db.get_value("Work Schedule", {"code": DEFAULT_SCHEDULE, "deletion_mark": 0}, "name") or (
        DEFAULT_SCHEDULE if frappe.db.exists("Work Schedule", DEFAULT_SCHEDULE) else None
    )


def _default_department():
    from beeone_app.company.settings import get_setting

    return get_setting("default_department") or None


def current_values(doc, row):
    """Initial values of a row for its employee and effective date; {} when the employee is not chosen."""
    employee = row.get("employee")
    if not employee:
        return {}
    kind = doc.get("operation_kind") or "hire"
    date = _row_date(doc, row)
    if kind == "hire":
        return {
            "employment_type": frappe.db.get_value("Employee", employee, "employment_type"),
            "department": _default_department(),
            "work_schedule": _predefined_schedule(),
            "salary_amount": 0,
        }
    from beeone_app.payroll.employee_history import state_on
    from beeone_app.payroll.planned import current_salary

    state = state_on(employee, date) or {}
    values = {f: state.get(f) for f in CURRENT_FIELDS}
    values["work_schedule"] = _current_schedule(employee, date)
    # the salary is empty for a dismissal, it is not a new condition
    values["salary_amount"] = 0 if kind == "dismissal" else float(current_salary(employee, date) or 0)
    return values


def _apply(doc, row):
    for fieldname, value in current_values(doc, row).items():
        set_value(row, fieldname, value)


@on_change(DOCTYPE, "employees.employee")
def on_change_row_employee(doc, row=None):
    if row is None:
        return
    if not row.get("effective_date"):
        row.effective_date = doc.get("posting_date") or frappe.utils.nowdate()
    _apply(doc, row)


@on_change(DOCTYPE, "employees.effective_date")
def on_change_row_effective_date(doc, row=None):
    if row is None or not row.get("employee"):
        return
    # the current values are re-read for the new date
    _apply(doc, row)


def fill_current(doc):
    """«Заповнити поточними значеннями»: the initial values for all rows; edited rows need a confirmation."""
    rows = _rows(doc)
    edited = False
    for r in rows:
        if not r.get("employee"):
            continue
        fresh = current_values(doc, r)
        if any(_filled(r.get(f)) and (r.get(f) or None) != (fresh.get(f) or None) for f in fresh):
            edited = True
    if edited:
        confirm(CONFIRM_OVERWRITE, key="overwrite_rows")
    for r in rows:
        _apply(doc, r)


def pick_employees(doc, employees):
    """«Підбір»: appends a row for each chosen employee that is not in the document yet."""
    present = {r.get("employee") for r in _rows(doc)}
    for employee in employees or []:
        if employee in present:
            continue
        row = append_row(doc, TABLE, {"employee": employee, "effective_date": doc.get("posting_date") or frappe.utils.nowdate()})
        _apply(doc, row)
        present.add(employee)


@choice(DOCTYPE, "employees.employee", message="Співробітник „{значення}“ недоступний для цього виду операції")
def employee_choice(doc, row=None):
    filters = {"organization": doc.get("organization"), "deletion_mark": 0}
    if (doc.get("operation_kind") or "hire") == "hire":
        filters["state"] = ["in", ["not_hired", "dismissed"]]
        return filters
    date = _row_date(doc, row)
    candidates = frappe.get_all("Employee", filters=filters, pluck="name")
    filters["name"] = ["in", [e for e in candidates if _is_working_on(e, date)] or [""]]
    return filters


def validate_employee_rows(doc):
    """Server checks of the rows: no repeats; hire — not working; transfer and dismissal — working on the date."""
    kind = doc.get("operation_kind") or "hire"
    seen = set()
    for r in _rows(doc):
        employee = r.get("employee")
        if not employee:
            continue
        if employee in seen:
            frappe.throw(f"Співробітник „{_title(employee)}“ повторюється")
        seen.add(employee)
        date = _row_date(doc, r)
        if kind == "hire":
            if _employee_state(employee) == "working":
                frappe.throw(f"Співробітник „{_title(employee)}“ вже працює")
        elif not _is_working_on(employee, date):
            frappe.throw(f"Співробітник „{_title(employee)}“ не працює на {_date_text(date)}")


# ---------------------------------------------------------------- rows: condition columns (ZAR-023)

SEE_RATES = "Бачити розцінки"
DEPARTMENT_TYPE = "department"


def can_see_rates(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or SEE_RATES in frappe.get_roles(user)


def row_field_state(doc, fieldname):
    """Availability of a column: {"hidden": bool, "reqd": bool}; hiding never clears the value."""
    shown = fieldname in visible_row_fields(doc)
    if fieldname in NUMBER_COLUMNS:
        rates = fieldname not in ("compensation_days",)
        return {"hidden": not (shown and (can_see_rates() or not rates)), "reqd": False}
    return {"hidden": not shown, "reqd": shown}


@choice(DOCTYPE, "employees.department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": DEPARTMENT_TYPE, "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "employees.position", message="Посада „{значення}“ позначена на видалення")
def position_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "employees.work_schedule", message="Графік „{значення}“ позначений на видалення")
def work_schedule_choice(doc, row=None):
    return {"deletion_mark": 0}


def _main_place_conflict(doc, row):
    """Another Employee card of the same individual in the organization, main place, working."""
    employee = row.get("employee")
    individual = frappe.db.get_value("Employee", employee, "individual") if employee else None
    if not individual:
        return False
    return bool(
        frappe.db.exists(
            "Employee",
            {
                "individual": individual,
                "organization": doc.get("organization"),
                "employment_type": "main",
                "state": "working",
                "name": ["!=", employee],
            },
        )
    )


def validate_condition_columns(doc):
    """Server checks of the condition columns by the operation kind (ZAR-023)."""
    kind = doc.get("operation_kind") or "hire"
    for r in _rows(doc):
        if kind == "dismissal":
            if not (r.get("dismissal_reason") or "").strip():
                frappe.throw(f"Вкажіть підставу звільнення (рядок {r.get('idx')})")
            continue
        for fieldname, label in (("department", "Підрозділ"), ("position", "Посада"), ("work_schedule", "Графік роботи"), ("employment_type", "Тип зайнятості")):
            if not r.get(fieldname):
                frappe.throw(f"Не заповнено поле „{label}“")
        unit_type, is_group = frappe.db.get_value("Business Unit", r.department, ["unit_type", "is_group"]) or (None, 0)
        if unit_type != DEPARTMENT_TYPE or is_group:
            title = frappe.db.get_value("Business Unit", r.department, "title") or r.department
            frappe.throw(f"Структурна одиниця „{title}“ не є підрозділом")
        if frappe.db.get_value("Position", r.position, "deletion_mark"):
            title = frappe.db.get_value("Position", r.position, "title") or r.position
            frappe.throw(f"Посада „{title}“ позначена на видалення")
        if frappe.db.get_value("Work Schedule", r.work_schedule, "deletion_mark"):
            title = frappe.db.get_value("Work Schedule", r.work_schedule, "title") or r.work_schedule
            frappe.throw(f"Графік „{title}“ позначений на видалення")
        if r.employment_type == "main" and _main_place_conflict(doc, r):
            frappe.throw("Основне місце роботи фізичної особи вже оформлено")
        if (r.get("salary_amount") or 0) < 0:
            frappe.throw("Оклад не може бути від'ємним")


# ---------------------------------------------------------------- rows of «Нарахування» (T-2558)


def earning_kind_filters():
    """The kinds of the table: those of Planned Earnings except «Оклад» (it is the column of the employee row)."""
    from beeone_app.payroll.doctype.planned_earnings.planned_earnings_form import choose_kind

    filters = dict(choose_kind(None))
    filters["calc_method"] = ["in", [m for m in filters["calc_method"][1] if m != "salary"]]
    return filters


@choice(DOCTYPE, "earnings.earning_kind", message="Вид „{значення}“ не може бути плановим нарахуванням")
def earning_kind_choice(doc, row=None):
    return earning_kind_filters()


def validate_earning_rows(doc):
    """The employee of a row is one of the order; the kind is a planned one, once per employee; amount and percent as
    the method of the kind wants. A dismissal has no earnings."""
    from beeone_app.payroll.doctype.planned_earnings.planned_earnings_form import AMOUNT_REQUIRED_METHODS, PERCENT_METHODS

    if doc.get("operation_kind") == "dismissal":
        doc.set("earnings", [])
        return
    employees = {r.get("employee") for r in _rows(doc) if r.get("employee")}
    seen = set()
    for r in doc.get("earnings") or []:
        if not (r.get("employee") and r.get("earning_kind")):
            frappe.throw("Не заповнено співробітника або вид нарахування в списку „Нарахування“")
        if r.employee not in employees:
            frappe.throw(f"Співробітника „{_title(r.employee)}“ немає в списку „Співробітники“")
        title, method = frappe.db.get_value("Earning Deduction Kind", r.earning_kind, ["title", "calc_method"]) or (r.earning_kind, None)
        if not frappe.db.exists("Earning Deduction Kind", {**earning_kind_filters(), "name": r.earning_kind}):
            frappe.throw(f"Вид „{title}“ не може бути плановим нарахуванням")
        if (r.employee, r.earning_kind) in seen:
            frappe.throw(f"Вид „{title}“ двічі для співробітника „{_title(r.employee)}“")
        seen.add((r.employee, r.earning_kind))
        if (r.get("amount") or 0) < 0:
            frappe.throw("Сума не може бути від'ємною")
        if not 0 <= (r.get("percent") or 0) <= 100:
            frappe.throw("Відсоток поза діапазоном 0…100")
        if method in AMOUNT_REQUIRED_METHODS and not (r.get("amount") or 0) > 0:
            frappe.throw(f"Вкажіть суму для виду „{title}“")
        if method in PERCENT_METHODS and not (r.get("percent") or 0) > 0:
            frappe.throw(f"Вкажіть відсоток для виду „{title}“")


@frappe.whitelist()
def current_earnings(employees, on_date=None):
    """«Заповнити поточними» of «Нарахування»: the planned earnings in force of the employees except «Оклад»."""
    from beeone_app.payroll.planned import planned_on

    employees = frappe.parse_json(employees) if isinstance(employees, str) else employees
    day = frappe.utils.getdate(on_date) if on_date else frappe.utils.getdate()
    salary = set(frappe.get_all("Earning Deduction Kind", filters={"calc_method": "salary"}, pluck="name"))
    out = []
    for employee in employees or []:
        frappe.has_permission("Employee", "read", employee, throw=True)
        for row in planned_on(employee, day):
            if row["earning_kind"] not in salary:
                out.append({"employee": employee, "earning_kind": row["earning_kind"], "amount": row["amount"], "percent": row["percent"]})
    return out


# ---------------------------------------------------------------- «Утримання і внески» (T-2738)

DISABLED_SSC_RATE = 8.41


def _rates(kind, day):
    from beeone_app.payroll.rates import rate_for_month

    if not frappe.db.exists("Earning Deduction Kind", kind):
        return None
    try:
        return rate_for_month(kind, day.year, day.month)
    except frappe.ValidationError:
        if getattr(frappe.local, "message_log", None):
            frappe.local.message_log.pop()  # немає ставки на дату — рядка у вкладці немає, наказ записується
        return None


def _money(value):
    return f"{frappe.utils.flt(value):,.2f}".replace(",", " ").replace(".", ",")


def _day(value):
    return frappe.utils.getdate(value).strftime("%d.%m.%Y")


def _disability_basis(employee, day):
    """«довідка від … (з … по …)» of the Individual Disability Period of the employee in force on the day, or None."""
    individual = frappe.db.get_value("Employee", employee, "individual")
    if not individual:
        return None
    for r in frappe.get_all("Individual Disability Period", filters={"parent": individual, "parenttype": "Individual",
            "parentfield": "disability_periods"}, fields=["valid_from", "valid_to", "received_on", "evidence"],
            order_by="valid_from"):
        start = max(frappe.utils.getdate(r.valid_from), frappe.utils.getdate(r.received_on))
        end = frappe.utils.getdate(r.valid_to) if r.valid_to else None
        if start <= day and (end is None or day <= end):
            evidence = f"«{r.evidence}» " if r.evidence else ""
            return f"довідка {evidence}від {_day(r.received_on)}, діє з {_day(r.valid_from)}" + (
                f" по {_day(r.valid_to)}" if r.valid_to else " безстроково")
    return None


def _ssc_kinds():
    return set(frappe.get_all("Earning Deduction Kind", filters={"calc_method": "ssc"}, pluck="name"))


DISABLED_SSC_KIND = "ssc_disabled"  # стандартний вид «за осіб з інвалідністю» — лише з довідкою; власні пільгові види
# (напр. підприємства товариств осіб з інвалідністю, 8,41 % за всіх працівників) довідки не потребують


def withholding_rows(doc):
    """Rows of «Утримання і внески»: for every employee of a hire / transfer — the indexation (with a salary), ПДФО,
    військовий збір and ЄСВ that payroll applies from the effective date, the rate of the kind on that date and the basis
    (ПСП, the disability certificate, the SSC kind chosen in «Нарахування», the civil contract). Nothing for a dismissal."""
    if doc.get("operation_kind") == "dismissal":
        return []
    from beeone_app.payroll.insurance import employment_on

    ssc_kinds = _ssc_kinds()
    out, seen = [], set()
    for row in doc.get(TABLE) or []:
        employee = row.get("employee")
        if not employee or employee in seen:
            continue
        seen.add(employee)
        day = frappe.utils.getdate(row.get("effective_date") or doc.posting_date)
        employment = row.get("employment_type") or employment_on(employee, day)
        civil = employment == "civil_contract"
        individual = frappe.db.get_value("Employee", employee, "individual")

        if frappe.utils.flt(row.get("salary_amount")) > 0 and frappe.db.exists("Earning Deduction Kind", "indexation"):
            out.append({"employee": employee, "earning_kind": "indexation", "rate_percent": None,
                "basis": "Автоматично в розрахунку зарплати: щомісяця, коли індекс споживчих цін від базового місяця "
                         "перевищує 103 % (до прожиткового мінімуму)"})

        rates = _rates("pit", day)
        if rates:
            if not (individual and frappe.db.get_value("Individual", individual, "social_benefit")):
                psp = "ПСП не заявлено"
            elif employment != "main":
                psp = "ПСП не застосовується: не основне місце роботи"
            else:
                psp = "ПСП застосовується (заява у фізособі), якщо дохід місяця не більший за граничний"
            out.append({"employee": employee, "earning_kind": "pit", "rate_percent": rates["rate"],
                "basis": f"З оподатковуваного доходу; {psp}"})

        rates = _rates("military_levy", day)
        if rates:
            out.append({"employee": employee, "earning_kind": "military_levy", "rate_percent": rates["rate"],
                "basis": "З оподатковуваного доходу"})

        chosen = [r.earning_kind for r in doc.get("earnings") or []
                  if r.get("employee") == employee and r.get("earning_kind") in ssc_kinds]
        kind = chosen[0] if chosen else "ssc"
        rates = _rates(kind, day)
        if not rates:
            continue
        disability = _disability_basis(employee, day)
        if chosen:
            basis = "Вид ЄСВ обрано в «Нарахуваннях» наказу" + (f"; інвалідність: {disability}" if disability else "")
        elif disability and not civil:
            rates = {**rates, "rate": DISABLED_SSC_RATE}
            basis = f"Автоматично 8,41 % без мінімальної бази: інвалідність — {disability}"
        elif civil:
            basis = "Договір ЦПД: з фактичного доходу, без мінімальної бази"
        else:
            basis = "Загальна ставка" + (
                f"; мінімальна база {_money(rates['min_base'])} грн — за основним місцем роботи за повний місяць"
                if rates.get("min_base") and employment == "main" else "")
        out.append({"employee": employee, "earning_kind": kind, "rate_percent": rates["rate"], "basis": basis})
    for r in out:
        if r["rate_percent"] is not None:
            r["rate_percent"] = frappe.utils.flt(r["rate_percent"])
    return out


MANUAL_NOTE = "ставку змінено вручну"


def merged_withholding_rows(doc):
    """`withholding_rows` merged with the rows the order already has: a rate the accountant corrected (is_manual, or a
    rate that differs from the automatic one) stays for the same employee and kind, the row is marked manual and the
    basis says so. Rows of employees and kinds the order no longer has disappear, so rows added by hand are dropped."""
    existing = {(r.get("employee"), r.get("earning_kind")): r for r in doc.get("withholdings") or []}
    out = []
    for row in withholding_rows(doc):
        row["is_manual"] = 0
        old = existing.get((row["employee"], row["earning_kind"]))
        if old is not None and row["rate_percent"] is not None:
            rate = frappe.utils.flt(old.get("rate_percent"), 2)
            if frappe.utils.cint(old.get("is_manual")) or rate != frappe.utils.flt(row["rate_percent"], 2):
                row.update(rate_percent=rate, is_manual=1, basis=f"{row['basis']}; {MANUAL_NOTE}")
        out.append(row)
    return out


def fill_withholdings(doc):
    doc.set("withholdings", merged_withholding_rows(doc))


def validate_ssc_rows(doc):
    """ЄСВ у «Нарахуваннях»: один вид на співробітника; «за осіб з інвалідністю» — лише з довідкою на дату."""
    ssc_kinds = _ssc_kinds()
    dates = {r.get("employee"): frappe.utils.getdate(r.get("effective_date") or doc.posting_date)
             for r in doc.get(TABLE) or [] if r.get("employee")}
    seen = set()
    for r in doc.get("earnings") or []:
        if r.get("earning_kind") not in ssc_kinds or not r.get("employee"):
            continue
        if r.employee in seen:
            frappe.throw(f"Для співробітника „{_title(r.employee)}“ можна обрати лише один вид ЄСВ")
        seen.add(r.employee)
        day = dates.get(r.employee) or frappe.utils.getdate(doc.posting_date)
        if r.earning_kind == DISABLED_SSC_KIND and not _disability_basis(r.employee, day):
            title = frappe.db.get_value("Earning Deduction Kind", r.earning_kind, "title") or r.earning_kind
            frappe.throw(f"Вид „{title}“: у фізособи співробітника „{_title(r.employee)}“ немає довідки про "
                         f"інвалідність, чинної на {_day(day)}")


def refill_withholdings(name):
    """Rewrite «Утримання і внески» of a saved order (patch, 1C exchange): the rows only, the order is not reposted;
    rates corrected by hand are kept (`merged_withholding_rows`)."""
    doc = frappe.get_doc(DOCTYPE, name)
    rows = merged_withholding_rows(doc)
    frappe.db.delete("Hire Transfer Dismissal Withholding", {"parent": name, "parenttype": DOCTYPE,
        "parentfield": "withholdings"})
    for idx, values in enumerate(rows, 1):
        child = frappe.get_doc({"doctype": "Hire Transfer Dismissal Withholding", "parent": name,
            "parenttype": DOCTYPE, "parentfield": "withholdings", "idx": idx, **values})
        child.db_insert()
    return len(rows)
