# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Journal of the cashier workplace (ROZ-300): reception of the events, masking of the secrets, server events.

Single source of truth: docs/роздріб/журнал-дій-каси.md («Хто пише», «Маскування», «Права»).

* `write(events)` — the page of the cashier workplace and the cash program send their events in batches (≤ 200);
  the server sets `user`, `ip` and `server_time` itself and never trusts the values of the client.
* `log_event(...)` — an event of the server methods of the workplace (source «Сервер»); a failure of the journal
  never interrupts the work of the cash desk.
* `mask(value)` — the secrets (passwords, PINs, tokens, keys, authorization) become «••••», a card number keeps its
  last four digits; applied to `data` and `message` on the server whatever the client did.
"""

import json
import re

import frappe
from frappe.utils import cint, get_datetime, now_datetime

DOCTYPE = "POS Event Log"
MAX_BATCH = 200
MAX_DATA = 64 * 1024
MASK = "••••"
SOURCES = ("page", "agent", "server")
LEVELS = ("info", "warning", "error")
WIDE_ROLES = {"Адміністратор", "Керівник", "System Manager"}
TOO_MANY = "Забагато подій в одному пакеті"
NOT_CASHIER = "Користувач не є касиром каси „{0}“"

# a key is secret when its name contains one of these words (case-insensitive)
SECRET_KEYS = re.compile(r"pass|pswd|pin\b|^pin|token|secret|authorization|api[_-]?key|license_key|agent_key|^key$|_key$", re.I)
CARD_KEYS = re.compile(r"card(_?number)?$|pan$", re.I)
CARD_NUMBER = re.compile(r"\b(\d[ -]?){12,15}(\d{4})\b")
# the credentials of an authorization header run to the end of the line
AUTH_HEADER = re.compile(r"\b(Digest|Basic|Bearer)\s+[^\n]*", re.I)

LENGTHS = {"event": 60, "message": 500, "session_id": 36, "versions": 140, "client": 250}


# ---------------------------------------------------------------- masking


def _mask_text(text):
    if not isinstance(text, str):
        return text
    text = AUTH_HEADER.sub(lambda m: m.group(1) + " " + MASK, text)
    return CARD_NUMBER.sub(lambda m: "**** " + m.group(2), text)


def _mask_card(value):
    digits = re.sub(r"\D", "", str(value or ""))
    return f"**** {digits[-4:]}" if len(digits) >= 4 else MASK


def mask(value, key=None):
    """A copy of `value` without secrets (any nesting)."""
    if key is not None and SECRET_KEYS.search(str(key)):
        return MASK if value not in (None, "") else value
    if key is not None and CARD_KEYS.search(str(key)) and value not in (None, ""):
        return _mask_card(value)
    if isinstance(value, dict):
        return {k: mask(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask(v) for v in value]
    return _mask_text(value)


def _data_json(data):
    if data in (None, "", {}, []):
        return None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = {"text": data}
    text = json.dumps(mask(data), ensure_ascii=False, default=str)
    if len(text.encode("utf-8")) > MAX_DATA:
        text = json.dumps({"truncated": True, "head": text[: MAX_DATA // 2]}, ensure_ascii=False)
    return text


# ---------------------------------------------------------------- context


def _ip():
    try:
        return (getattr(frappe.local, "request_ip", None) or "")[:45] or None
    except Exception:
        return None


def _agent_register():
    """The register of the cash program that sent the request (ROZ-306), None for a browser session."""
    try:
        from hivefirm.retail.agent import authenticated_agent
    except ImportError:
        return None
    agent = authenticated_agent()
    return agent.pos_register if agent else None


def _is_cashier(user, pos_register) -> bool:
    return bool(frappe.db.exists("POS Register Cashier", {"parent": pos_register, "parenttype": "POS Register", "user": user}))


def _check_register(user, pos_register, agent_register):
    if not pos_register:
        return
    if agent_register:
        if pos_register != agent_register:
            frappe.throw(NOT_CASHIER.format(pos_register), frappe.PermissionError)
        return
    if WIDE_ROLES.intersection(frappe.get_roles(user)) or user == "Administrator":
        return
    if not _is_cashier(user, pos_register):
        frappe.throw(NOT_CASHIER.format(pos_register), frappe.PermissionError)


def _clip(field, value):
    if value in (None, ""):
        return None
    value = str(value)
    limit = LENGTHS.get(field)
    return value[:limit] if limit else value


def _row(event: dict, defaults: dict) -> dict:
    row = {
        "doctype": DOCTYPE,
        "server_time": now_datetime(),
        "client_time": None,
        "seq": cint(event.get("seq")) or None,
        "session_id": _clip("session_id", event.get("session_id")),
        "source": event.get("source") or defaults.get("source"),
        "level": event.get("level") or "info",
        "event": _clip("event", event.get("event")),
        "message": _clip("message", mask(event.get("message"))),
        "pos_register": event.get("pos_register") or defaults.get("pos_register"),
        "shift": event.get("shift") or None,
        "document_type": event.get("document_type") or None,
        "document": event.get("document") or None,
        "fiscal_device": event.get("fiscal_device") or None,
        "data": _data_json(event.get("data")),
        "duration_ms": cint(event.get("duration_ms")) or None,
        "versions": _clip("versions", event.get("versions") or defaults.get("versions")),
        "client": _clip("client", event.get("client") or defaults.get("client")),
    }
    if event.get("client_time"):
        try:
            row["client_time"] = get_datetime(event["client_time"])
        except Exception:
            row["client_time"] = None
    return row


def _reason(row) -> str | None:
    if row["source"] not in SOURCES:
        return f"Невідоме джерело «{row['source']}»"
    if row["level"] not in LEVELS:
        return f"Невідомий рівень «{row['level']}»"
    if not row["event"]:
        return "Не вказано подію"
    for field, doctype in (("pos_register", "POS Register"), ("shift", "POS Shift"), ("fiscal_device", "Fiscal Device Setting")):
        if row[field] and not frappe.db.exists(doctype, row[field]):
            row[field] = None
    if row["document_type"] and (not frappe.db.exists("DocType", row["document_type"]) or not row["document"]):
        row["document_type"] = row["document"] = None
    return None


def _insert(row: dict, user: str, ip):
    doc = frappe.get_doc(row)
    doc.user = user if frappe.db.exists("User", user) else None
    doc.ip = ip
    doc.flags.ignore_permissions = True
    doc.flags.ignore_links = True
    doc.db_insert()


# ---------------------------------------------------------------- API


@frappe.whitelist(methods=["POST"])
def write(events=None, versions=None, client=None):
    """Write a batch of events of the page or of the cash program; returns {"written": n, "rejected": [...]}."""
    if isinstance(events, str):
        events = json.loads(events or "[]")
    events = events or []
    if not isinstance(events, list):
        frappe.throw("Події мають бути списком")
    if len(events) > MAX_BATCH:
        frappe.throw(TOO_MANY)
    user = frappe.session.user
    agent_register = _agent_register()
    if user == "Guest" and not agent_register:
        frappe.throw("Потрібен вхід", frappe.PermissionError)
    defaults = {"source": "agent" if agent_register else "page", "pos_register": agent_register, "versions": versions, "client": client}
    for register in {e.get("pos_register") for e in events if isinstance(e, dict) and e.get("pos_register")}:
        _check_register(user, register, agent_register)
    ip = _ip()
    written, rejected = 0, []
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            rejected.append({"index": index, "reason": "Подія має бути об'єктом"})
            continue
        row = _row(event, defaults)
        if agent_register and row["source"] == "server":
            row["source"] = "agent"
        reason = _reason(row)
        if reason:
            rejected.append({"index": index, "reason": reason})
            continue
        _insert(row, user, ip)
        written += 1
    return {"written": written, "rejected": rejected}


def log_event(event, level="info", message=None, data=None, **context):
    """An event of the server (source «Сервер»); never raises."""
    try:
        row = _row(
            {"event": event, "level": level, "message": message, "data": data, "source": "server", **context},
            {"source": "server"},
        )
        if _reason(row):
            return
        _insert(row, context.get("user") or frappe.session.user, _ip())
    except Exception:
        try:
            frappe.log_error(title="POS Event Log", message=frappe.get_traceback())
        except Exception:
            pass
