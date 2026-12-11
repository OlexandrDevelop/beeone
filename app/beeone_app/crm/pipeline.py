# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2803: the workplace «Воронка продажів» (docs/crm/робоче-місце-воронка.md).

The page keeps no data and repeats no rule: every change saves the Lead (Lead.validate / on_update: register of the
funnel, A2, A3), runs its commands `set_state` / `convert_to_counterparty` or writes CRM Event / Task Entry.
`get_board` reads everything with a fixed number of queries (no query per lead).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime

from beeone_app.crm.doctype.lead.lead import CLOSED_STATUSES, set_state
from beeone_app.crm.lead_capture import phone_variants

QUICK_FILTERS = ("all", "mine", "overdue", "large")
OPEN_TASK_STATES = ("new", "in_progress")
LARGE_PERCENTILE = 0.75
# the fields of the passport the drawer edits in place (everything else is read only or changed by commands)
EDITABLE_FIELDS = (
    "lead_name", "contact_name", "position", "main_phone", "main_email", "expected_amount", "expected_close_date",
    "source", "responsible", "interest", "comment",
)
LOST_REASONS = ("Дорого", "Обрали конкурента", "Не відповідає", "Не актуально")
MERGED_REASON = "Об'єднано з лідом {0}"
CUSTOMER_REGISTER = "Customer Settlements"


# ---- helpers ----

def _check_read():
    if not frappe.has_permission("Lead", "read"):
        frappe.throw(_("Недостатньо прав для перегляду лідів"), frappe.PermissionError)


def _writable(lead):
    doc = frappe.get_doc("Lead", lead)
    doc.check_permission("write")
    return doc


def my_employee(user=None):
    user = user or frappe.session.user
    rows = frappe.get_all("Employee", filters={"user": user}, pluck="name", limit_page_length=1, ignore_permissions=True)
    return rows[0] if rows else None


def initials(title):
    parts = [p for p in (title or "").replace(".", " ").split() if p]
    return "".join(p[0] for p in parts[:2]).upper()


def stages():
    """All stages by sort order: {name: {title, stage_kind, sort_order, probability, color, is_inactive}}."""
    rows = frappe.get_all(
        "Lead Stage", filters={"deletion_mark": 0},
        fields=["name", "title", "stage_kind", "sort_order", "probability", "color", "is_inactive"],
        order_by="sort_order asc, name asc", ignore_permissions=True)
    return {row.name: row for row in rows}


def _first_stage(kind):
    rows = frappe.get_all("Lead Stage", filters={"stage_kind": kind, "is_inactive": 0, "deletion_mark": 0}, pluck="name",
                          order_by="sort_order asc", limit_page_length=1, ignore_permissions=True)
    return rows[0] if rows else None


def contacts_of(leads):
    """{lead: {"phone": first phone, "email": first e-mail, "digits": [phone digits]}} — one query."""
    out = {name: {"phone": "", "email": "", "digits": []} for name in leads}
    if not leads:
        return out
    rows = frappe.get_all(
        "Contact Info", filters={"owner_type": "lead", "owner": ["in", list(leads)], "type": ["in", ["phone", "email"]]},
        fields=["owner", "type", "presentation", "phone_digits"], order_by="line_no asc", ignore_permissions=True)
    for row in rows:
        item = out.get(row.owner)
        if item is None:
            continue
        if row.type == "phone":
            item["phone"] = item["phone"] or row.presentation or ""
            if row.phone_digits:
                item["digits"].append(row.phone_digits)
        elif row.type == "email":
            item["email"] = item["email"] or row.presentation or ""
    return out


def next_steps(leads):
    """{lead: {"at", "kind", "name", "subject"}} — the nearest open task / planned event of each lead (two queries)."""
    out = {}
    if not leads:
        return out
    tasks = frappe.get_all(
        "Task Entry", filters={"lead": ["in", list(leads)], "state": ["in", list(OPEN_TASK_STATES)]},
        fields=["name", "lead", "subject", "due_date"], ignore_permissions=True)
    events = frappe.get_all(
        "CRM Event", filters={"lead": ["in", list(leads)], "state": "planned"},
        fields=["name", "lead", "subject", "start_at"], ignore_permissions=True)
    candidates = [("task", t.name, t.lead, t.subject, t.due_date) for t in tasks if t.due_date]
    candidates += [("event", e.name, e.lead, e.subject, e.start_at) for e in events if e.start_at]
    for kind, name, lead, subject, at in candidates:
        at = get_datetime(at)
        current = out.get(lead)
        if current is None or at < current["at"]:
            out[lead] = {"at": at, "kind": kind, "name": name, "subject": subject}
    return out


def light(step, now=None):
    """Traffic light of the next step: green — later than today, yellow — today and not passed, red — passed / none."""
    if not step:
        return "red"
    now = now or now_datetime()
    at = get_datetime(step["at"])
    if at < now:
        return "red"
    return "yellow" if getdate(at) == getdate(now) else "green"


def percentile(values, share):
    values = sorted(v for v in values if v > 0)
    if not values:
        return None
    position = (len(values) - 1) * share
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def _names(doctype, names, field="title"):
    names = [n for n in set(names) if n]
    if not names:
        return {}
    rows = frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], ignore_permissions=True)
    return {row.name: row.get(field) or row.name for row in rows}


LEAD_FIELDS = [
    "name", "code", "lead_name", "is_company", "contact_name", "source", "stage", "status", "responsible",
    "expected_amount", "expected_close_date", "counterparty", "created_on", "last_activity", "existing_client",
    "capture_channel", "capture_form", "utm_source", "utm_medium", "utm_campaign", "interest", "comment",
]


def _load(filters):
    """Leads the user may read (the RLS of Lead applies) with contacts, next step and the names of links."""
    rows = frappe.get_list("Lead", filters=filters, fields=LEAD_FIELDS, order_by="creation desc", limit_page_length=0)
    names = [row.name for row in rows]
    contacts = contacts_of(names)
    steps = next_steps(names)
    employees = _names("Employee", [row.responsible for row in rows])
    sources = _names("Lead Source", [row.source for row in rows])
    counterparties = _names("Counterparty", [row.counterparty for row in rows], "counterparty_name")
    now = now_datetime()
    cards = []
    for row in rows:
        step = steps.get(row.name)
        contact = contacts[row.name]
        responsible = employees.get(row.responsible) or row.responsible or ""
        cards.append({
            "name": row.name,
            "code": row.code,
            "lead_name": row.lead_name,
            "is_company": cint(row.is_company),
            "contact_name": row.contact_name or "",
            "counterparty": row.counterparty or "",
            "counterparty_name": counterparties.get(row.counterparty) or "",
            "phone": contact["phone"],
            "email": contact["email"],
            "digits": contact["digits"],
            "source": row.source or "",
            "source_title": sources.get(row.source) or row.source or "",
            "utm_source": row.utm_source or "",
            "utm_campaign": row.utm_campaign or "",
            "stage": row.stage,
            "status": row.status,
            "responsible": row.responsible or "",
            "responsible_name": responsible,
            "initials": initials(responsible),
            "expected_amount": flt(row.expected_amount),
            "expected_close_date": row.expected_close_date,
            "created_on": row.created_on,
            "last_activity": row.last_activity,
            "existing_client": cint(row.existing_client),
            "capture_channel": row.capture_channel or "",
            "interest": row.interest or "",
            "comment": row.comment or "",
            "next_step": ({"at": step["at"], "kind": step["kind"], "name": step["name"], "subject": step["subject"]}
                          if step else None),
            "light": light(step, now),
        })
    return cards


def _matches(card, search):
    if not search:
        return True
    needle = search.strip().lower()
    if not needle:
        return True
    haystack = " ".join(str(card.get(k) or "") for k in (
        "lead_name", "contact_name", "phone", "email", "source_title", "utm_source", "code", "counterparty_name")).lower()
    if needle in haystack:
        return True
    digits = "".join(ch for ch in needle if ch.isdigit())
    return len(digits) >= 3 and any(digits in d for d in card["digits"])


def _base_filters(source=None):
    filters = {"deletion_mark": 0, "status": ["not in", list(CLOSED_STATUSES)]}
    if source:
        filters["source"] = source
    return filters


def _quick(card, quick, employee, threshold):
    if quick == "mine":
        return bool(employee) and card["responsible"] == employee
    if quick == "overdue":
        return card["light"] == "red"
    if quick == "large":
        return threshold is not None and card["expected_amount"] >= threshold
    return True


def avg_cycle_days(search=None, source=None, responsible=None):
    """Average days from `created_on` to the first «Перетворений» row of the funnel register, over converted leads."""
    filters = {"status": "converted", "deletion_mark": 0}
    if source:
        filters["source"] = source
    if responsible:
        filters["responsible"] = responsible
    rows = frappe.get_list("Lead", filters=filters, fields=["name", "created_on", "lead_name", "contact_name", "utm_source",
                                                            "source", "code"], limit_page_length=0)
    if search:
        contacts = contacts_of([r.name for r in rows])
        sources = _names("Lead Source", [r.source for r in rows])
        rows = [r for r in rows if _matches({**r, **contacts[r.name], "source_title": sources.get(r.source, ""),
                                             "counterparty_name": ""}, search)]
    if not rows:
        return None
    won = frappe.get_all(
        "Lead Stage Register", filters={"lead": ["in", [r.name for r in rows]], "status": "converted"},
        fields=["lead", {"MIN": "period", "as": "won_at"}], group_by="lead", ignore_permissions=True)
    won_at = {row.lead: row.won_at for row in won}
    days = []
    for row in rows:
        if row.name in won_at and row.created_on and won_at[row.name]:
            delta = get_datetime(won_at[row.name]) - get_datetime(row.created_on)
            days.append(max(delta.total_seconds(), 0) / 86400)
    if not days:
        return None
    return round(sum(days) / len(days), 1)


def _is_unsorted(card):
    return bool(card["capture_channel"]) and card["status"] == "new"


# ---- the board ----

@frappe.whitelist()
def get_board(search=None, source=None, quick="all"):
    """Columns (open stages), cards with the traffic light, KPI and the counters of the pills / the queue."""
    _check_read()
    quick = quick if quick in QUICK_FILTERS else "all"
    employee = my_employee()
    all_stages = stages()
    cards = [c for c in _load(_base_filters(source)) if _matches(c, search)]
    threshold = percentile([c["expected_amount"] for c in cards], LARGE_PERCENTILE)
    counts = {
        "all": len(cards),
        "mine": sum(1 for c in cards if _quick(c, "mine", employee, threshold)),
        "overdue": sum(1 for c in cards if c["light"] == "red"),
        "large": sum(1 for c in cards if _quick(c, "large", employee, threshold)),
        "unsorted": sum(1 for c in cards if _is_unsorted(c)),
    }
    cards = [c for c in cards if _quick(c, quick, employee, threshold)]
    for card in cards:
        stage = all_stages.get(card["stage"])
        card["stage_title"] = stage.title if stage else card["stage"]
        card["stage_color"] = (stage.color if stage else "") or ""
        card["probability"] = flt(stage.probability) if stage else 0.0

    total = sum(c["expected_amount"] for c in cards)
    columns = []
    for name, stage in all_stages.items():
        if stage.stage_kind != "open" or cint(stage.is_inactive):
            continue
        in_column = [c for c in cards if c["stage"] == name]
        amount = sum(c["expected_amount"] for c in in_column)
        columns.append({
            "name": name, "title": stage.title, "color": stage.color or "", "probability": flt(stage.probability),
            "count": len(in_column), "amount": amount, "share": (amount / total * 100) if total else 0.0,
        })
    kpi = {
        "open_count": len(cards),
        "amount": total,
        "weighted": sum(c["expected_amount"] * c["probability"] / 100 for c in cards),
        "avg_cycle_days": avg_cycle_days(search, source, employee if quick == "mine" else None),
    }
    return {
        "columns": columns,
        "cards": cards,
        "kpi": kpi,
        "counts": counts,
        "large_threshold": threshold,
        "employee": employee,
        "won_stage": _first_stage("won"),
        "lost_stage": _first_stage("lost"),
        "lost_reasons": [_(r) for r in LOST_REASONS],
        "can_create": bool(frappe.has_permission("Lead", "create")),
        "sources": frappe.get_all("Lead Source", filters={"is_inactive": 0, "deletion_mark": 0}, fields=["name", "title"],
                                  order_by="title asc", ignore_permissions=True),
    }


def _card(lead):
    cards = _load({"name": lead})
    if not cards:
        return None
    card = cards[0]
    stage = stages().get(card["stage"])
    card["stage_title"] = stage.title if stage else card["stage"]
    card["stage_color"] = (stage.color if stage else "") or ""
    card["probability"] = flt(stage.probability) if stage else 0.0
    return card


@frappe.whitelist()
def move_lead(lead, stage, lost_reason=None):
    """Drag and drop: `stage` through Lead.save — the register, A3, «Виграно» → A2, «Втрачено» needs the reason."""
    doc = _writable(lead)
    if not frappe.db.exists("Lead Stage", stage):
        frappe.throw(_("Етап воронки „{0}“ не знайдений").format(stage))
    kind = frappe.db.get_value("Lead Stage", stage, "stage_kind")
    if kind == "lost":
        doc.lost_reason = (lost_reason or "").strip()[:250]
    doc.stage = stage
    doc.save()
    doc.reload()
    return {"name": doc.name, "stage": doc.stage, "status": doc.status, "counterparty": doc.get("counterparty"),
            "card": _card(doc.name)}


@frappe.whitelist()
def create_lead(lead_name, source, responsible=None, contact_name=None, phone=None, email=None, expected_amount=None,
                stage=None, is_company=0):
    """«Новий лід»: an ordinary Lead; a chosen stage above the first one is a second save (register row)."""
    if not frappe.has_permission("Lead", "create"):
        frappe.throw(_("Недостатньо прав для створення ліда"), frappe.PermissionError)
    doc = frappe.get_doc({
        "doctype": "Lead", "lead_name": lead_name, "source": source,
        "responsible": responsible or my_employee(), "is_company": cint(is_company),
        "contact_name": contact_name or "", "main_phone": phone or "", "main_email": email or "",
        "expected_amount": flt(expected_amount) or None,
    })
    doc.insert()
    if stage and stage != doc.stage:
        info = frappe.db.get_value("Lead Stage", stage, "stage_kind")
        if info == "open":
            doc.reload()
            doc.stage = stage
            doc.save()
    return doc.name


# ---- the drawer ----

@frappe.whitelist()
def get_lead(lead):
    doc = frappe.get_doc("Lead", lead)
    doc.check_permission("read")
    card = _card(lead)
    events = frappe.get_all(
        "CRM Event", filters={"lead": lead},
        fields=["name", "subject", "event_kind", "direction", "state", "start_at", "result", "description", "responsible"],
        ignore_permissions=True)
    tasks = frappe.get_all(
        "Task Entry", filters={"lead": lead},
        fields=["name", "subject", "state", "due_date", "completed_at", "result", "assignee", "description"],
        ignore_permissions=True)
    employees = _names("Employee", [e.responsible for e in events] + [t.assignee for t in tasks])
    feed = [{"doctype": "CRM Event", "kind": e.event_kind, "direction": e.direction, "name": e.name, "subject": e.subject,
             "state": e.state, "at": e.start_at, "text": e.result or e.description or "",
             "who": employees.get(e.responsible, "")} for e in events]
    feed += [{"doctype": "Task Entry", "kind": "task", "name": t.name, "subject": t.subject, "state": t.state,
              "at": t.due_date, "completed_at": t.completed_at, "text": t.result or t.description or "",
              "who": employees.get(t.assignee, "")} for t in tasks]
    feed.sort(key=lambda r: get_datetime(r["at"]) if r["at"] else get_datetime("1900-01-01"), reverse=True)
    values = {f: doc.get(f) for f in EDITABLE_FIELDS}
    values.update({"main_phone": card["phone"] if card else "", "main_email": card["email"] if card else ""})
    return {
        "card": card,
        "values": values,
        "is_company": cint(doc.is_company),
        "status": doc.status,
        "lost_reason": doc.get("lost_reason") or "",
        "marketing": {f: doc.get(f) or "" for f in (
            "capture_channel", "capture_form", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "landing_page", "referrer")},
        "feed": feed,
        "can_write": bool(doc.has_permission("write")) and doc.status != "converted",
        "can_convert": bool(doc.has_permission("write")) and doc.status not in CLOSED_STATUSES,
        "counterparty": doc.get("counterparty") or "",
        "debt": counterparty_debt(doc.get("counterparty")) if doc.status == "converted" else None,
        "can_order": bool(doc.get("counterparty")) and doc.status == "converted"
        and bool(frappe.has_permission("Customer Order", "create")),
    }


def counterparty_debt(counterparty):
    """Debt of the customer: Σ amount of «Розрахунки з покупцями» without advances; None — no right or no register."""
    if not counterparty or not frappe.db.exists("DocType", CUSTOMER_REGISTER):
        return None
    if not frappe.has_permission(CUSTOMER_REGISTER, "read"):
        return None
    rows = frappe.get_list(CUSTOMER_REGISTER, filters={"counterparty": counterparty, "settlement_type": ["!=", "advance"]},
                           fields=["counterparty", {"SUM": "amount", "as": "amount"}], group_by="counterparty",
                           order_by="counterparty asc", limit_page_length=0)
    return flt(rows[0].amount) if rows else 0.0


@frappe.whitelist()
def update_lead(lead, field, value=None):
    if field not in EDITABLE_FIELDS:
        frappe.throw(_("Поле „{0}“ не редагується на цій сторінці").format(field))
    doc = _writable(lead)
    if field == "expected_amount":
        value = flt(value) if value not in (None, "") else None
    doc.set(field, value)
    doc.save()
    return get_lead(lead)


def _responsible_for(doc):
    return my_employee() or doc.responsible


@frappe.whitelist()
def add_activity(lead, kind, text, due_date=None, subject=None):
    """The composer of the drawer: «Примітка» / «Дзвінок» — a done CRM Event, «Завдання» — a Task Entry."""
    doc = _writable(lead)
    text = (text or "").strip()
    if not text:
        frappe.throw(_("Введіть текст"))
    now = now_datetime()
    if kind in ("note", "call"):
        event = frappe.get_doc({
            "doctype": "CRM Event", "subject": (subject or (_("Примітка") if kind == "note" else _("Дзвінок")))[:140],
            "event_kind": "other" if kind == "note" else "call", "direction": "outgoing" if kind == "call" else None,
            "state": "done", "start_at": now, "end_at": now, "lead": doc.name, "counterparty": doc.get("counterparty"),
            "responsible": _responsible_for(doc), "description": text, "result": text,
        })
        event.insert()
        return event.name
    if kind == "task":
        return _new_task(doc, subject or text, due_date, text)
    frappe.throw(_("Невідомий вид запису"))


def _new_task(doc, subject, due_date, description=""):
    if not due_date:
        frappe.throw(_("Не заповнено поле „Строк виконання“"))
    now = now_datetime()
    due = get_datetime(due_date)
    task = frappe.get_doc({
        "doctype": "Task Entry", "subject": (subject or "").strip()[:140], "posting_date": min(now, due), "due_date": due,
        "author_employee": my_employee() or doc.responsible, "assignee": doc.responsible, "priority": "normal",
        "state": "new", "lead": doc.name, "counterparty": doc.get("counterparty"), "description": description or "",
    })
    task.insert()
    return task.name


@frappe.whitelist()
def set_next_step(lead, subject=None, due_date=None, close_task=None, result=None):
    """«Наступний крок»: closes the current task of the lead (with the result) and / or plans a new one."""
    doc = _writable(lead)
    closed = None
    if close_task:
        task = frappe.get_doc("Task Entry", close_task)
        if task.get("lead") != doc.name:
            frappe.throw(_("Завдання не належить ліду"))
        task.state = "done"
        task.result = (result or "").strip()
        task.completed_at = now_datetime()
        task.save(ignore_permissions=True)
        closed = task.name
    created = _new_task(doc, subject, due_date) if (subject or "").strip() else None
    if not closed and not created:
        frappe.throw(_("Вкажіть тему й строк наступного кроку"))
    return {"closed": closed, "created": created, "card": _card(doc.name)}


# ---- «Нерозібране» ----

@frappe.whitelist()
def get_unsorted(search=None, source=None):
    """New requests of the automatic intake: a channel, «Новий», no deletion mark; with the details of each one."""
    _check_read()
    filters = _base_filters(source)
    filters.update({"status": "new", "capture_channel": ["is", "set"]})
    cards = [c for c in _load(filters) if _matches(c, search)]
    names = [c["name"] for c in cards]
    if not names:
        return []
    details = frappe.get_all(
        "Lead", filters={"name": ["in", names]},
        fields=["name", "utm_medium", "utm_term", "utm_content", "landing_page", "referrer", "capture_form"],
        ignore_permissions=True)
    details = {row.name: row for row in details}
    repeats = frappe.get_all(
        "CRM Event", filters={"lead": ["in", names]}, fields=["name", "lead", "subject", "start_at", "result"],
        order_by="start_at desc", ignore_permissions=True)
    logs = frappe.get_all(
        "Lead Capture Log", filters={"lead": ["in", names]}, fields=["lead", "raw_data", "received_at"],
        order_by="received_at desc", ignore_permissions=True)
    raw = {}
    for row in logs:
        raw.setdefault(row.lead, row.raw_data)
    for card in cards:
        extra = details.get(card["name"]) or {}
        card.update({k: extra.get(k) or "" for k in ("utm_medium", "utm_term", "utm_content", "landing_page", "referrer",
                                                       "capture_form")})
        card["raw_data"] = raw.get(card["name"]) or ""
        card["repeats"] = [r for r in repeats if r.lead == card["name"]]
    return cards


@frappe.whitelist()
def take_in_work(lead):
    """«Взяти в роботу»: responsible = my employee, then a done event — A3 moves «Новий» → «В роботі»."""
    doc = _writable(lead)
    employee = my_employee()
    if employee and doc.responsible != employee:
        doc.responsible = employee
        doc.save()
    now = now_datetime()
    frappe.get_doc({
        "doctype": "CRM Event", "subject": _("Взято в роботу"), "event_kind": "other", "state": "done",
        "start_at": now, "end_at": now, "lead": doc.name, "responsible": employee or doc.responsible,
        "result": _("Взято в роботу"),
    }).insert()
    return frappe.db.get_value("Lead", doc.name, "status")


@frappe.whitelist()
def get_duplicates(lead):
    """Other leads (no deletion mark) with the same phone (0XX / 380XX) or e-mail."""
    doc = frappe.get_doc("Lead", lead)
    doc.check_permission("read")
    own = contacts_of([lead])[lead]
    rows = frappe.get_all("Contact Info", filters={"owner_type": "lead", "owner": lead, "type": ["in", ["phone", "email"]]},
                          fields=["type", "presentation", "phone_digits"], ignore_permissions=True)
    digits = set()
    for d in own["digits"]:
        digits |= phone_variants(d)
    emails = {(r.presentation or "").lower() for r in rows if r.type == "email" and r.presentation}
    owners = set()
    if digits:
        owners |= set(frappe.get_all("Contact Info", filters={"owner_type": "lead", "phone_digits": ["in", list(digits)]},
                                     pluck="owner", ignore_permissions=True))
    if emails:
        owners |= set(frappe.db.sql_list(
            "select owner from `tabContact Info` where owner_type = 'lead' and type = 'email' and lower(presentation) in %s",
            (tuple(emails),)))
    owners.discard(lead)
    if not owners:
        return []
    return frappe.get_list("Lead", filters={"name": ["in", list(owners)], "deletion_mark": 0},
                           fields=["name", "code", "lead_name", "status", "stage", "responsible", "created_on"],
                           order_by="created_on desc", limit_page_length=0)


@frappe.whitelist()
def merge_lead(lead, target):
    """«Об'єднати з наявним лідом»: the events / tasks of the request go to `target`, it gets a «Повторна заявка» event
    (like the intake: only `last_activity`), the request is closed «Втрачений» with the reason."""
    if lead == target:
        frappe.throw(_("Не можна об'єднати ліда з самим собою"))
    source = _writable(lead)
    main = _writable(target)
    if main.get("deletion_mark"):
        frappe.throw(_("Лід „{0}“ позначено на видалення").format(target))
    for doctype in ("CRM Event", "Task Entry"):
        frappe.db.set_value(doctype, {"lead": source.name}, "lead", main.name, update_modified=False)
    marketing = [f"{f}: {source.get(f)}" for f in ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                                                   "landing_page") if source.get(f)]
    contacts = contacts_of([source.name])[source.name]
    lines = [f"{_('Звернення')}: {source.lead_name} ({source.code})"]
    lines += [v for v in (contacts["phone"], contacts["email"], source.get("interest"), source.get("comment")) if v]
    summary = "\n".join(lines + marketing)[:2000]
    now = now_datetime()
    event = frappe.get_doc({
        "doctype": "CRM Event", "subject": _("Повторна заявка"), "event_kind": "other", "direction": "incoming",
        "state": "done", "start_at": now, "end_at": now, "lead": main.name, "counterparty": main.get("counterparty"),
        "responsible": main.responsible, "description": summary, "result": summary,
    })
    event.flags.lead_capture = True
    event.insert(ignore_permissions=True)
    set_state(source.name, "lose", _(MERGED_REASON).format(main.code or main.name))
    return main.name


@frappe.whitelist()
def reject_lead(lead, reason):
    if not (reason or "").strip():
        frappe.throw(_("Вкажіть причину втрати"))
    return set_state(lead, "lose", reason.strip()[:250])

