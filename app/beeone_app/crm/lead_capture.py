# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2795: automatic intake of leads — a form for any site, a general webhook, the glue of duplicates.

Source of truth: docs/crm/автоприйом-заявок.md. The guest endpoint `submit` follows the approach of retail/agent.py: POST only,
no session, no permissions of a user. Every request is written to «Журнал прийому заявок», also a rejected one; a rejection is
an answer (`ok: false` + HTTP status), not an exception, so the log row is committed with the request.
"""

import json
import re
import time
from contextlib import contextmanager
from functools import wraps
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime, validate_email_address

from beeone_app.counterparties import contact_info as ci

FORM = "Lead Capture Form"
LOG = "Lead Capture Log"
HONEYPOT = "hp_url"
# (requests, seconds): per IP and per token of a form; `frappe.conf` keys lead_capture_ip_limit / lead_capture_token_limit override
IP_LIMIT = (30, 60)
TOKEN_LIMIT = (120, 60)
OPEN_STATUSES_EXCLUDED = ("converted", "lost")
RAW_LIMIT = 4000
VALUE_LIMIT = 300

TARGETS = (
    "name", "phone", "email", "comment", "company", "interest",
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "page_url", "referrer",
)
# names under which services usually send a field; lower case, compared without regard to case
ALIASES = {
    "name": ("name", "full_name", "fullname", "first_name", "contact_name", "client_name", "customer_name", "fio", "ім'я", "імя", "піб", "имя"),
    "phone": ("phone", "tel", "telephone", "mobile", "phone_number", "phonenumber", "телефон"),
    "email": ("email", "e-mail", "mail", "email_address", "пошта"),
    "comment": ("comment", "message", "text", "textarea", "note", "notes", "question", "коментар", "повідомлення"),
    "company": ("company", "company_name", "organization", "компанія"),
    "interest": ("interest", "product", "service", "товар", "послуга"),
    "page_url": ("page_url", "page", "url", "landing_page"),
    "referrer": ("referrer", "referer"),
}
for _utm in ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"):
    ALIASES[_utm] = (_utm,)
SYSTEM_KEYS = {"cmd", "token", HONEYPOT, "redirect_to", "doctype", "formid", "tranid", "cookies", "_lang"}
LEAD_FIELD_LIMITS = {"utm_source": 250, "utm_medium": 250, "utm_campaign": 250, "utm_term": 250, "utm_content": 250}


class Rejected(Exception):
    """The request is not taken: `code` for the log / tests, `status` — the HTTP status, `text` — the answer."""

    def __init__(self, code, text, status=400):
        super().__init__(text)
        self.code, self.text, self.status = code, text, status
        self.logged = False  # written to the journal already (by run_process)
        self.first = True


# ---- request helpers ----

@contextmanager
def system_user():
    """A guest request is processed as the system: the documents it writes (Lead, Contact Info, ...) check the rights of the session.

    `frappe.set_user` clears the form of the request and the session id: both are put back.
    """
    local = frappe.local
    previous, form, sid, data = local.session.user, local.form_dict, local.session.sid, local.session.data
    frappe.set_user("Administrator")
    local.form_dict = form
    try:
        yield
    finally:
        frappe.set_user(previous)
        local.form_dict, local.session.sid, local.session.data = form, sid, data


def as_system(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        with system_user():
            return function(*args, **kwargs)
    return wrapper


def _header(name):
    request = getattr(frappe.local, "request", None)
    headers = getattr(request, "headers", None)
    return (headers.get(name) if headers is not None else None) or ""


def request_ip():
    return getattr(frappe.local, "request_ip", None) or getattr(getattr(frappe.local, "request", None), "remote_addr", None) or ""


def _limit(key, default):
    value = frappe.conf.get(key)
    return tuple(value) if value else default


def _hit(scope, key, window):
    bucket = int(time.time() // window)
    name = frappe.cache.make_key(f"lead_capture:{scope}:{key}:{bucket}")
    count = frappe.cache.incrby(name, 1)
    if count == 1:
        frappe.cache.expire(name, window)
    return count


def check_rate(scope, key, limit):
    """Raises Rejected(429) over the limit; `first` marks the first rejection of a window (a flood is logged once)."""
    allowed, window = limit
    count = _hit(scope, key or "-", window)
    if count > allowed:
        exc = Rejected("rate_limit", _("Забагато запитів, спробуйте пізніше"), 429)
        exc.first = count == allowed + 1
        raise exc


def host_of(value):
    value = (value or "").strip()
    if not value:
        return ""
    if "://" not in value:
        value = "//" + value
    return (urlparse(value).hostname or "").lower()


def domain_allowed(origin, allowed_domains):
    """`example.com` allows example.com and www.example.com; `*.example.com` — any subdomain; the port is not compared."""
    host = host_of(origin)
    if not host:
        return False
    for entry in re.split(r"[\s,;]+", (allowed_domains or "").lower()):
        if entry.startswith("*."):
            base = host_of(entry[2:])
            if base and host.endswith("." + base):
                return True
        elif entry:
            base = host_of(entry)
            if base and host in (base, "www." + base):
                return True
    return False


def request_origin():
    origin = _header("Origin")
    if origin and origin != "null":
        return origin
    referer = _header("Referer")
    if referer:
        parsed = urlparse(referer)
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else ""
    return ""


# ---- the data of a request ----

def flatten(data, prefix=""):
    out = {}
    for key, value in (data or {}).items():
        key = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, key + "."))
        elif isinstance(value, (list, tuple)):
            parts = [str(v) for v in value if v is not None and not isinstance(v, (dict, list))]
            out[key] = ", ".join(parts)
        elif value is not None:
            out[key] = str(value)
    return out


def extract(fields, field_map=()):
    """The fields of a request → ({target: value}, the rest). Mapping of the setting wins over the usual names.

    A name of a nested field (`contact.first_name`) is found by its last part too, when the full one is not a known name.
    """
    lowered = {str(k).strip().lower(): str(v).strip() for k, v in fields.items() if str(k).strip().lower() not in SYSTEM_KEYS}
    index = dict.fromkeys(lowered)
    for key in lowered:
        index.setdefault(key.rsplit(".", 1)[-1], key)
    index.update({key: key for key in lowered})
    used, values, collected = set(), {}, {}

    def found(name):
        origin = index.get(name)
        return origin, lowered.get(origin, "") if origin else ""

    for row in field_map or []:
        origin, value = found((row.incoming or "").strip().lower())
        if value:
            collected.setdefault(row.target, []).append(value)
            used.add(origin)
    for target, items in collected.items():
        values[target] = (" " if target == "name" else "\n").join(items) if target in ("name", "comment") else items[0]
    for target in TARGETS:
        if target in values:
            continue
        for alias in ALIASES.get(target, ()):
            origin, value = found(alias)
            if value:
                values[target] = value
                used.add(origin)
                break
    # a name sent in two fields (first / last name)
    first, last = found("first_name"), found("last_name")
    if values.get("name") and values["name"] == first[1] and last[1]:
        values["name"] += " " + last[1]
        used.add(last[0])
    rest = {k: v for k, v in lowered.items() if k not in used and v}
    return values, rest


def canonical_phone(digits):
    if len(digits) == 10 and digits.startswith("0"):
        return "38" + digits
    if len(digits) == 11 and digits.startswith("80"):
        return "3" + digits
    return digits


def phone_variants(digits):
    variants = {digits, canonical_phone(digits)}
    canonical = canonical_phone(digits)
    if len(canonical) == 12 and canonical.startswith("380"):
        variants.add("0" + canonical[3:])
    return variants


def clean_contacts(values):
    """Phone / e-mail of a request: at least one valid; a given but invalid one is a refusal. Returns (phone, digits, email)."""
    phone = (values.get("phone") or "").strip()[:100]
    email = (values.get("email") or "").strip()[:100]
    digits = ""
    if phone:
        digits = canonical_phone(ci.phone_digits({"type": "phone", "presentation": phone}))
        if not 9 <= len(digits) <= 15:
            raise Rejected("bad_phone", _("Невірний формат телефону"), 422)
        phone = "+" + digits
    if email and not validate_email_address(email):
        raise Rejected("bad_email", _("Невірний формат e-mail"), 422)
    if not phone and not email:
        raise Rejected("no_contact", _("Вкажіть телефон або e-mail"), 422)
    return phone, digits, email.lower()


# ---- duplicates ----

def _lock_contact(*keys):
    """Two identical requests at the same moment must not make two leads: a transaction lock per phone / e-mail (PostgreSQL)."""
    if frappe.db.db_type != "postgres":
        return
    for key in sorted(k for k in keys if k):
        frappe.db.sql("select pg_advisory_xact_lock(hashtext(%s))", ("lead_capture:" + key,))


def _contact_match(alias, digits, email):
    conditions, values = [], {}
    if digits:
        conditions.append(f"{alias}.phone_digits in %(digits)s")
        values["digits"] = tuple(phone_variants(digits))
    if email:
        conditions.append(f"({alias}.type = 'email' and lower({alias}.presentation) = %(email)s)")
        values["email"] = email
    return "(" + " or ".join(conditions) + ")", values


def find_open_lead(digits, email):
    match, values = _contact_match("c", digits, email)
    rows = frappe.db.sql(
        f"select l.name from `tabLead` l join `tabContact Info` c on c.owner_type = 'lead' and c.owner = l.name "
        f"where l.status not in %(closed)s and coalesce(l.deletion_mark, 0) = 0 and {match} "
        f"order by l.creation desc limit 1",
        {**values, "closed": OPEN_STATUSES_EXCLUDED})
    return rows[0][0] if rows else None


def find_counterparty(digits, email):
    match, values = _contact_match("c", digits, email)
    meta = frappe.get_meta("Counterparty")
    alive = " and coalesce(p.deletion_mark, 0) = 0" if meta.has_field("deletion_mark") else ""
    rows = frappe.db.sql(
        f"select p.name from `tabCounterparty` p join `tabContact Info` c on c.owner_type = 'counterparty' and c.owner = p.name "
        f"where {match}{alive} order by p.creation limit 1", values)
    if rows:
        return rows[0][0]
    rows = frappe.db.sql(
        f"select p.name from `tabCounterparty` p join `tabContact Person` cp on cp.counterparty = p.name "
        f"join `tabContact Info` c on c.owner_type = 'contact_person' and c.owner = cp.name "
        f"where {match}{alive} order by p.creation limit 1", values)
    return rows[0][0] if rows else None


# ---- responsible ----

def _working(employee):
    return bool(employee) and frappe.db.get_value("Employee", employee, "state") == "working"


def pick_responsible(setting):
    """«Відповідальний» of a form / connection: the single one or the next working one of the queue."""
    if setting.distribution != "round_robin":
        if not _working(setting.responsible):
            raise Rejected("no_responsible", _("Відповідальний форми не працює або не вказаний"), 422)
        return setting.responsible
    queue = [row.employee for row in setting.get("assignees") or []]
    if not any(_working(e) for e in queue):
        raise Rejected("no_responsible", _("У черзі розподілу немає працюючого співробітника"), 422)
    # the pointer is moved under a row lock: two requests never take the same turn
    frappe.db.sql(f"select name from `tab{setting.doctype}` where name = %s for update", setting.name)
    last = frappe.db.get_value(setting.doctype, setting.name, "last_assigned")
    start = queue.index(last) + 1 if last in queue else 0
    for offset in range(len(queue)):
        candidate = queue[(start + offset) % len(queue)]
        if _working(candidate):
            frappe.db.set_value(setting.doctype, setting.name, "last_assigned", candidate, update_modified=False)
            return candidate


# ---- reaction ----

def notify(employee, subject, text, lead):
    user = frappe.db.get_value("Employee", employee, "user")
    if not user or user in ("Administrator", "Guest"):
        return
    try:
        frappe.get_doc({
            "doctype": "Notification Log", "for_user": user, "type": "Alert", "subject": subject[:140],
            "email_content": text, "document_type": "Lead", "document_name": lead,
        }).insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(title="Lead capture notification")


def _summary(values, rest, setting, channel):
    labels = [("name", "Ім'я"), ("company", "Компанія"), ("phone", "Телефон"), ("email", "E-mail"), ("comment", "Коментар"),
              ("interest", "Потреба"), ("utm_source", "utm_source"), ("utm_medium", "utm_medium"),
              ("utm_campaign", "utm_campaign"), ("utm_term", "utm_term"), ("utm_content", "utm_content"),
              ("page_url", "Сторінка"), ("referrer", "Звідки")]
    lines = [f"{label}: {values[key]}" for key, label in labels if values.get(key)]
    lines += [f"{key}: {value}" for key, value in rest.items()]
    lines.append(f"{setting.doctype}: {setting.get('title') or setting.name} ({channel})")
    return "\n".join(lines)[:2000]


def _first_open_stage():
    stage = frappe.get_all("Lead Stage", filters={"stage_kind": "open", "is_inactive": 0}, pluck="name",
                           order_by="sort_order asc", limit_page_length=1)
    if not stage:
        raise Rejected("no_stage", _("У воронці немає відкритого етапу"), 500)
    return stage[0]


def _add_repeat_event(lead, summary):
    now = now_datetime()
    responsible = frappe.db.get_value("Lead", lead, "responsible")
    event = frappe.get_doc({
        "doctype": "CRM Event", "subject": "Повторна заявка", "event_kind": "other", "direction": "incoming",
        "start_at": now, "end_at": now, "lead": lead, "responsible": responsible,
        "description": summary, "result": summary,
    })
    event.flags.lead_capture = True
    event.insert(ignore_permissions=True)
    return event.name


def _create_task(lead, employee, name, summary, hours):
    now = now_datetime()
    return frappe.get_doc({
        "doctype": "Task Entry", "subject": f"Зв'язатися із заявником: {name}"[:250], "posting_date": now,
        "due_date": add_to_date(now, hours=max(cint(hours), 1)), "author_employee": employee, "assignee": employee,
        "priority": "high", "state": "new", "lead": lead, "description": summary,
    }).insert(ignore_permissions=True).name


def process_lead(setting, channel, fields):
    """The decision of the intake (docs «Склеювання дублів»): a repeated request / a lead of a known client / a new lead.

    `setting` is a Lead Capture Form or a Meta Lead Ads Settings; returns {"result": created|appended, "lead": name, ...}.
    """
    values, rest = extract(fields, setting.get("field_map"))
    phone, digits, email = clean_contacts(values)
    summary = _summary({**values, "phone": phone or values.get("phone"), "email": email or values.get("email")}, rest, setting, channel)
    for key in ("comment", "interest"):
        values[key] = (values.get(key) or "")[:4000]
    _lock_contact(digits, email)

    open_lead = find_open_lead(digits, email)
    if open_lead:
        event = _add_repeat_event(open_lead, summary)
        responsible = frappe.db.get_value("Lead", open_lead, "responsible")
        notify(responsible, _("Повторна заявка: {0}").format(values.get("name") or phone or email), summary, open_lead)
        return {"result": "appended", "lead": open_lead, "event": event}

    responsible = pick_responsible(setting)
    counterparty = find_counterparty(digits, email)
    company = (values.get("company") or "").strip()[:150]
    person = (values.get("name") or "").strip()[:150]
    title = company or person or _("Заявка {0}").format(phone or email)
    comment = (values.get("comment") or "").strip()
    if rest:
        comment = (comment + "\n\n" if comment else "") + "\n".join(f"{k}: {v[:VALUE_LIMIT]}" for k, v in rest.items())
    lead = frappe.get_doc({
        "doctype": "Lead", "lead_name": title[:150], "is_company": 1 if company else 0,
        "contact_name": person or company, "main_phone": phone, "main_email": email,
        "source": setting.source, "stage": _first_open_stage(), "responsible": responsible,
        "interest": values.get("interest") or "", "comment": comment[:4000],
        "capture_channel": channel, "capture_form": setting.name if setting.doctype == FORM else None,
        "existing_client": 1 if counterparty else 0, "counterparty": counterparty,
        "landing_page": (values.get("page_url") or "")[:2000], "referrer": (values.get("referrer") or "")[:2000],
        **{k: (values.get(k) or "")[:LEAD_FIELD_LIMITS[k]] for k in LEAD_FIELD_LIMITS},
    })
    lead.flags.skip_duplicate_warning = True
    lead.insert(ignore_permissions=True)
    task = _create_task(lead.name, responsible, title, summary, setting.task_hours)
    subject = _("Нова заявка: {0}").format(title)
    if counterparty:
        subject += " (" + _("наявний клієнт") + ")"
    notify(responsible, subject, summary, lead.name)
    return {"result": "created", "lead": lead.name, "task": task, "counterparty": counterparty}


# ---- the journal ----

def _raw(fields):
    cleaned = {str(k)[:100]: str(v)[:VALUE_LIMIT] for k, v in fields.items() if str(k).lower() not in SYSTEM_KEYS}
    text = json.dumps(cleaned, ensure_ascii=False)
    return text[:RAW_LIMIT]


def write_log(channel, result, reason="", fields=None, form=None, meta_connection=None, lead=None, external_id=None, origin=""):
    return frappe.get_doc({
        "doctype": LOG, "received_at": now_datetime(), "channel": channel, "form": form, "meta_connection": meta_connection,
        "result": result, "lead": lead, "reason": (reason or "")[:250], "external_id": (external_id or "")[:100],
        "ip_address": request_ip()[:64], "origin": (origin or "")[:250], "raw_data": _raw(fields or {}),
    }).insert(ignore_permissions=True).name


def run_process(setting, channel, fields, external_id=None, origin=""):
    """process_lead inside a savepoint with the journal: returns (result, log name); a failure is rolled back and logged."""
    key = "form" if setting.doctype == FORM else "meta_connection"
    savepoint = "lead_capture"
    frappe.db.savepoint(savepoint)
    try:
        outcome = process_lead(setting, channel, fields)
    except Rejected as exc:
        frappe.db.rollback(save_point=savepoint)
        write_log(channel, "rejected", exc.text, fields, external_id=external_id, origin=origin, **{key: setting.name})
        exc.logged = True
        raise
    except Exception as exc:
        frappe.db.rollback(save_point=savepoint)
        reason = _error_text(exc)
        write_log(channel, "rejected", reason, fields, external_id=external_id, origin=origin, **{key: setting.name})
        if not isinstance(exc, frappe.ValidationError):
            frappe.log_error(title="Lead capture")
            error = Rejected("error", _("Заявку не прийнято: внутрішня помилка"), 500)
            error.logged = True
            raise error from exc
        error = Rejected("invalid", reason, 422)
        error.logged = True
        raise error from exc
    write_log(channel, outcome["result"], "", fields, lead=outcome["lead"], external_id=external_id, origin=origin, **{key: setting.name})
    return outcome


def _error_text(exc):
    frappe.clear_messages()
    text = re.sub(r"<[^>]+>", "", str(exc))
    return text.strip()[:250] or exc.__class__.__name__


# ---- the endpoint ----

def _reply(ok, message, status=200, **extra):
    frappe.local.response["http_status_code"] = status
    return {"ok": ok, ("message" if ok else "error"): message, **extra}


def _payload():
    data = dict(frappe.local.form_dict or {})
    return flatten({k: v for k, v in data.items() if k != "cmd"})


def _token(payload):
    token = payload.get("token") or _header("X-Lead-Token")
    bearer = _header("Authorization")
    if not token and bearer.lower().startswith("bearer "):
        token = bearer[7:].strip()
    return (token or "").strip()


def _safe_redirect(url, allowed_domains):
    parsed = urlparse(url or "")
    if parsed.scheme in ("http", "https") and domain_allowed(url, allowed_domains):
        return url
    return None


@frappe.whitelist(allow_guest=True, methods=["POST"])
@as_system
def submit():
    """Guest endpoint: a form of any site (multipart / urlencoded / JSON) or a webhook of a service; the token of a «Форма заявок»."""
    payload = _payload()
    origin = request_origin()
    channel = "form" if origin else "webhook"
    form = None
    try:
        check_rate("ip", request_ip(), _limit("lead_capture_ip_limit", IP_LIMIT))
        token = _token(payload)
        name = frappe.db.get_value(FORM, {"token": token}, "name") if token else None
        if not name:
            raise Rejected("bad_token", _("Недійсний ключ форми"), 401)
        form = frappe.get_doc(FORM, name)
        check_rate("token", form.token, _limit("lead_capture_token_limit", TOKEN_LIMIT))
        if not form.is_active:
            raise Rejected("inactive", _("Форму вимкнено"), 403)
        if origin:
            if not domain_allowed(origin, form.allowed_domains):
                raise Rejected("origin", _("Домен не дозволено"), 403)
            frappe.local.allow_cors = [origin]
        if (payload.get(HONEYPOT) or "").strip():
            raise Rejected("honeypot", _("Запит відхилено"), 400)
        run_process(form, channel, payload, origin=origin)
    except Rejected as exc:
        if not exc.logged and exc.first:
            write_log(channel, "rejected", exc.text, payload, form=form.name if form else None, origin=origin)
        return _reply(False, exc.text, exc.status)
    redirect = _safe_redirect(payload.get("redirect_to"), form.allowed_domains)
    if redirect:
        frappe.local.response["type"] = "redirect"
        frappe.local.response["location"] = redirect
        return None
    return _reply(True, form.thanks_text or _("Дякуємо! Заявку прийнято"))
