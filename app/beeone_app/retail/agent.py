# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""ROZ-306. Source: docs/роздріб/програма-каси.md.

Guest endpoints authenticate only X-HiveFirm-Agent-ID / X-HiveFirm-Agent-Key.
They never establish a Frappe session or grant the paired user's permissions.
The only log endpoint for agents is write(), scoped to the paired register.
"""
import hashlib
import hmac
import secrets
import time
from contextvars import ContextVar
from pathlib import Path
from uuid import UUID

import frappe
from frappe import _
from frappe.utils import now_datetime

from beeone_app.retail.pos_log import log_event

SERVER_WRITE = ContextVar("pos_agent_server_write", default=False)
INVALID_KEY = "Недійсний ключ програми каси"
INVALID_TOKEN = "Ключ сполучення недійсний або прострочений"
DEVICE_CONFLICT = "Пристрій уже використовується іншою касою або має зміни"
INSTALLERS = {"windows": "HiveFirm-Kasa-{version}.exe", "linux": "HiveFirm-Kasa-{version}.deb", "linux-appimage": "HiveFirm-Kasa-{version}.AppImage"}


def server_version():
    from beeone_app import __version__
    return __version__


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _token_key(token):
    return "beeone_app:pos_pair:" + _hash(token)


def _cashier(user, register):
    return user not in (None, "Guest") and frappe.db.get_value("User", user, "enabled") and frappe.db.exists(
        "POS Register Cashier", {"parent": register, "parenttype": "POS Register", "user": user}
    ) and not frappe.db.get_value("POS Register", register, "deletion_mark")


@frappe.whitelist(methods=["POST"])
def pairing_token(pos_register):
    if not _cashier(frappe.session.user, pos_register):
        frappe.throw(_("Сполучення дозволено лише касиру цієї каси"), frappe.PermissionError)
    token = secrets.token_urlsafe(32)
    frappe.cache().set_value(_token_key(token), {"user": frappe.session.user, "register": pos_register, "expires": time.time() + 300}, expires_in_sec=300)
    return token


@frappe.whitelist(allow_guest=True, methods=["POST"])
def pair(token, agent_id, version, os, host):
    try:
        agent_id = str(UUID(agent_id))
    except (ValueError, TypeError, AttributeError):
        frappe.throw(_("Ідентифікатор програми має бути UUID"))
    if os not in ("windows", "linux"):
        frappe.throw(_("Операційна система не підтримується"))
    key_name = _token_key(token)
    # Redis lock makes the check/consume atomic across workers; only a hash is cached.
    with frappe.cache().lock(key_name + ":lock", timeout=15):
        context = frappe.cache().get_value(key_name)
        if not context or context["expires"] <= time.time() or not _cashier(context["user"], context["register"]):
            frappe.throw(_(INVALID_TOKEN), frappe.PermissionError)
        if frappe.db.exists("POS Agent", agent_id):
            frappe.throw(_("Програму каси вже сполучено"), frappe.PermissionError)
        frappe.cache().delete_value(key_name)
        key = secrets.token_urlsafe(32)
        marker = SERVER_WRITE.set(True)
        try:
            frappe.get_doc({"doctype": "POS Agent", "agent_id": agent_id, "pos_register": context["register"],
                            "paired_by": context["user"], "key_hash": _hash(key), "version": version,
                            "os": os, "host": host, "last_seen": now_datetime()}).insert(ignore_permissions=True)
        finally:
            SERVER_WRITE.reset(marker)
    log_event("agent.pair", pos_register=context["register"], user=context["user"], data={"agent_id": agent_id})
    return {"agent_id": agent_id, "key": key}


def authenticated_agent(required=False):
    """Resolve headers without impersonation; no headers is a normal browser request."""
    request = getattr(frappe.local, "request", None)
    agent_id = request.headers.get("X-HiveFirm-Agent-ID") if request else None
    key = request.headers.get("X-HiveFirm-Agent-Key") if request else None
    if not agent_id and not key and not required:
        return None
    doc = frappe.get_doc("POS Agent", agent_id) if agent_id and frappe.db.exists("POS Agent", agent_id) else None
    if not doc or doc.revoked or not key or not hmac.compare_digest(doc.key_hash, _hash(key)):
        log_event("agent.auth", level="warning", message=INVALID_KEY, pos_register=doc.pos_register if doc else None)
        # Denial must survive Frappe's exception rollback (no prior mutation in these endpoints).
        frappe.db.commit()
        frappe.local.response["http_status_code"] = 401
        raise frappe.AuthenticationError(_(INVALID_KEY))
    return doc


def _touch(doc, **values):
    frappe.db.set_value("POS Agent", doc.name, {"last_seen": now_datetime(), **values}, update_modified=False)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def heartbeat(version):
    doc = authenticated_agent(required=True)
    if not isinstance(version, str) or len(version) > 64:
        frappe.throw(_("Неприпустима версія програми каси"))
    _touch(doc, version=version)
    return {"version": server_version()}


def _locked_register(doc):
    table = frappe.qb.DocType("POS Register")
    frappe.qb.from_(table).select(table.name).where(table.name == doc.pos_register).for_update().run()
    return frappe.get_doc("POS Register", doc.pos_register)


def _unused(device, register):
    registers = frappe.get_all("POS Register", filters={"fiscal_device": device}, pluck="name")
    return not any(name != register for name in registers) and not (
        registers and frappe.db.exists("POS Shift", {"pos_register": ["in", registers]})
    )


def _own_device(agent, register):
    if not register.fiscal_device:
        frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
    device = frappe.get_doc("Fiscal Device Setting", register.fiscal_device)
    if (device.provider != "mg_helpmicro" or device.agent_id != agent.agent_id or device.organization != register.organization
            or frappe.db.exists("POS Register", {"fiscal_device": device.name, "name": ["!=", register.name]})):
        frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
    return device


@frappe.whitelist(allow_guest=True, methods=["POST"])
def register_device(info):
    agent = authenticated_agent(required=True)
    info = frappe.parse_json(info) if isinstance(info, str) else info
    if not isinstance(info, dict) or not info.get("serial") or not info.get("model") or not info.get("address"):
        frappe.throw(_("Вкажіть модель, заводський номер та адресу апарата"))
    # Keep the serial lock until transaction completion, including other workers.
    frappe.db.sql("SELECT pg_advisory_xact_lock(%s)", (int(_hash(str(info["serial"]))[:15], 16),))
    # Serialize registration of the same physical device across different registers.
    with frappe.cache().lock("beeone_app:mg_serial:" + _hash(str(info["serial"])), timeout=30):
        register = _locked_register(agent)
        if register.fiscal_device:
            current = frappe.get_doc("Fiscal Device Setting", register.fiscal_device)
            if current.provider == "mg_helpmicro":
                if current.serial_number != info["serial"] or current.agent_id != agent.agent_id:
                    frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
            elif not _unused(current.name, register.name):
                frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
        matches = frappe.get_all("Fiscal Device Setting", filters={"provider": "mg_helpmicro", "serial_number": info["serial"]}, pluck="name")
        if len(matches) > 1:
            frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
        if matches:
            device = frappe.get_doc("Fiscal Device Setting", matches[0])
            if (device.organization != register.organization or device.agent_id != agent.agent_id
                    or frappe.db.exists("POS Register", {"fiscal_device": device.name, "name": ["!=", register.name]})):
                frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
        else:
            device = frappe.get_doc({"doctype": "Fiscal Device Setting", "provider": "mg_helpmicro",
                                    "organization": register.organization, "title": f"MG {info['model']} {info['serial']}",
                                    "serial_number": info["serial"], "fiscal_number": info.get("fiscal_number") or info["serial"]})
        device.device_address = info["address"]
        device.device_operator = info.get("operator", 1)
        if "password" in info:
            device.device_password = info["password"]
        device.agent_id = agent.agent_id
        device.save(ignore_permissions=True)
        frappe.db.set_value("POS Register", register.name, "fiscal_device", device.name)
    _touch(agent)
    log_event("agent.register_device", pos_register=register.name, fiscal_device=device.name)
    return {"fiscal_device": device.name}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def update_device(address):
    agent = authenticated_agent(required=True)
    register = _locked_register(agent)
    device = _own_device(agent, register)
    if not isinstance(address, str) or not address or len(address) > 100:
        frappe.throw(_("Неприпустима адреса апарата"))
    frappe.db.set_value("Fiscal Device Setting", device.name, {"device_address": address, "agent_id": agent.agent_id})
    _touch(agent)
    log_event("agent.device_found", pos_register=register.name, fiscal_device=device.name, data={"address": address})
    return {"fiscal_device": device.name}


def scope_events(events, pos_register):
    """Shared by the documented pos_log.write endpoint and the agent alias."""
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict):
                continue
            if event.get("pos_register") and event["pos_register"] != pos_register:
                frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
            if event.get("shift") and frappe.db.get_value("POS Shift", event["shift"], "pos_register") != pos_register:
                frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
            if event.get("fiscal_device") and frappe.db.get_value("POS Register", pos_register, "fiscal_device") != event["fiscal_device"]:
                frappe.throw(_(DEVICE_CONFLICT), frappe.PermissionError)
        events = [{**event, "source": "agent"} if isinstance(event, dict) else event for event in events]
    return events


@frappe.whitelist(allow_guest=True, methods=["POST"])
def write(events=None, versions=None, client=None):
    agent = authenticated_agent(required=True)
    from beeone_app.retail.pos_log import write as write_events
    events = frappe.parse_json(events) if isinstance(events, str) else events
    result = write_events(events, versions, client)
    _touch(agent)
    return result


@frappe.whitelist(allow_guest=True, methods=["GET"])
def installer(os):
    filename = INSTALLERS.get(os)
    if not filename:
        frappe.throw(_("Операційна система не підтримується"))
    filename = filename.format(version=server_version())
    path = Path(frappe.get_app_path("beeone_app", "public", "agent", filename))
    if not path.is_file():
        frappe.local.response["http_status_code"] = 404
        frappe.throw(_("Інсталятор програми каси ще не опубліковано"), frappe.DoesNotExistError)
    frappe.local.response.update({"filename": filename, "filecontent": path.read_bytes(), "type": "download"})
