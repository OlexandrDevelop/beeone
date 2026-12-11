# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2795: Facebook / Instagram Lead Ads — the `leadgen` webhook of Meta, the signature, the fetch of a lead from the Graph API.

Source of truth: docs/crm/автоприйом-заявок.md («Facebook / Instagram Lead Ads»). The emulator of Meta (mode «emulator» of the
connection) needs no key: it keeps the emulated leads in the cache and signs its own webhook, so the whole path — signature,
fetch, mapping, duplicates, journal — is the same as for the real Meta.
"""

import hashlib
import hmac
import json
import secrets

import frappe
from frappe import _

from beeone_app.crm import lead_capture as capture

SETTING = "Meta Lead Ads Settings"
SIGNATURE_HEADER = "X-Hub-Signature-256"
GRAPH_URL = "https://graph.facebook.com/{version}/{leadgen_id}"
GRAPH_FIELDS = "created_time,field_data,form_id,ad_id,ad_name,adset_name,campaign_id,campaign_name,platform"
EMULATOR_TTL = 86400


class MetaError(Exception):
    pass


def sign(secret, body):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def signature_valid(secret, body, header):
    return bool(secret and header) and hmac.compare_digest(sign(secret, body), header.strip())


def active_connections():
    return [frappe.get_doc(SETTING, name) for name in frappe.get_all(SETTING, filters={"is_active": 1}, pluck="name")]


def _secret(connection, field):
    return connection.get_password(field, raise_exception=False) or ""


# ---- Graph API / emulator ----

def graph_get(url, params):
    """The only network call of the module (replaced in tests)."""
    import requests

    response = requests.get(url, params=params, timeout=10)
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not response.ok or data.get("error"):
        error = (data.get("error") or {}).get("message") or f"HTTP {response.status_code}"
        raise MetaError(error)
    return data


def fetch_lead(connection, leadgen_id):
    if connection.mode == "emulator":
        return emulated_lead(leadgen_id)
    token = _secret(connection, "page_access_token")
    secret = _secret(connection, "app_secret")
    if not token:
        raise MetaError(_("Не вказано токен доступу сторінки"))
    params = {"access_token": token, "fields": GRAPH_FIELDS,
              "appsecret_proof": hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()}
    return graph_get(GRAPH_URL.format(version=connection.graph_version or "v21.0", leadgen_id=leadgen_id), params)


def lead_fields(data):
    """The answer of the Graph API → the flat fields of a request; UTM is taken from the ad when the form has none."""
    fields = {}
    for item in data.get("field_data") or []:
        name = str(item.get("name") or "").strip()
        if name:
            fields[name] = ", ".join(str(v) for v in item.get("values") or [])
    platform = "instagram" if str(data.get("platform") or "").lower() in ("ig", "instagram") else "facebook"
    fields.setdefault("utm_source", platform)
    fields.setdefault("utm_medium", "lead_ads")
    for key, target in (("campaign_name", "utm_campaign"), ("adset_name", "utm_term"), ("ad_name", "utm_content")):
        if data.get(key):
            fields.setdefault(target, str(data[key]))
    return fields


def emulated_lead(leadgen_id):
    stored = frappe.cache.get_value(f"lead_capture_meta_emulator:{leadgen_id}")
    if not stored:
        raise MetaError(_("Лід {0} не знайдено в емуляторі").format(leadgen_id))
    return stored


def emulator_register(fields=None, platform="fb", campaign="Emulator campaign"):
    """A lead of the emulated Meta form: returns its `leadgen_id`."""
    leadgen_id = "emu" + "".join(secrets.choice("0123456789") for _i in range(12))
    sample = {"full_name": "Тест Емулятор", "phone_number": "+38050" + "".join(secrets.choice("0123456789") for _i in range(7)),
              "email": f"meta-{leadgen_id}@example.test"}
    data = {"id": leadgen_id, "created_time": frappe.utils.now(), "platform": platform, "campaign_name": campaign,
            "adset_name": "Emulator adset", "ad_name": "Emulator ad", "form_id": "emu-form",
            "field_data": [{"name": k, "values": [v]} for k, v in (fields or sample).items()]}
    frappe.cache.set_value(f"lead_capture_meta_emulator:{leadgen_id}", data, expires_in_sec=EMULATOR_TTL)
    return leadgen_id


def delivery_body(leadgen_id, page_id="emu-page"):
    return json.dumps({"object": "page", "entry": [{"id": page_id, "time": 0, "changes": [{
        "field": "leadgen", "value": {"leadgen_id": leadgen_id, "page_id": page_id, "form_id": "emu-form", "created_time": 0}}]}]}).encode()


def emulate_delivery(connection, fields=None, platform="fb"):
    """Registers an emulated lead and delivers its signed `leadgen` webhook to the intake; returns the answer."""
    leadgen_id = emulator_register(fields, platform)
    body = delivery_body(leadgen_id, connection.page_id or "emu-page")
    return handle_delivery(body, sign(_secret(connection, "app_secret"), body))


# ---- webhook ----

def _page_matches(connection, page_ids):
    return not connection.page_id or connection.page_id in page_ids


def _processed(leadgen_id):
    return frappe.db.exists(capture.LOG, {"external_id": leadgen_id, "channel": "meta", "result": ["in", ["created", "appended"]]})


@capture.as_system
def handle_delivery(body, signature):
    """The POST of Meta: checks the signature with the secrets of the active connections, takes every `leadgen` change."""
    signed = [c for c in active_connections() if signature_valid(_secret(c, "app_secret"), body, signature)]
    if not signed:
        try:
            capture.check_rate("meta_bad", capture.request_ip(), capture._limit("lead_capture_ip_limit", capture.IP_LIMIT))
        except capture.Rejected:
            return {"ok": False, "error": _("Забагато запитів"), "status": 429}
        capture.write_log("meta", "rejected", _("Невірний підпис вебхука"), {}, origin="")
        return {"ok": False, "error": _("Невірний підпис вебхука"), "status": 403}
    try:
        payload = json.loads(body.decode("utf-8"))
    except ValueError:
        capture.write_log("meta", "rejected", _("Тіло запиту не є JSON"), {}, meta_connection=signed[0].name)
        return {"ok": False, "error": _("Тіло запиту не є JSON"), "status": 400}
    results, status = [], 200
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            if change.get("field") != "leadgen" or not value.get("leadgen_id"):
                continue
            outcome = _take(signed, str(value["leadgen_id"]), {str(entry.get("id") or ""), str(value.get("page_id") or "")})
            results.append(outcome)
            if outcome.get("retry"):
                status = 502
    return {"ok": status == 200, "status": status, "results": results}


def _take(connections, leadgen_id, page_ids, data=None):
    """One `leadgen`: the connection of its page → the lead (from the Graph API, or `data` already fetched) → the intake."""
    connection = next((c for c in connections if _page_matches(c, page_ids)), None)
    if not connection:
        capture.write_log("meta", "rejected", _("Сторінку не підключено"), {"page_ids": ", ".join(sorted(page_ids))},
                          meta_connection=connections[0].name, external_id=leadgen_id)
        return {"leadgen_id": leadgen_id, "result": "rejected"}
    if _processed(leadgen_id):
        return {"leadgen_id": leadgen_id, "result": "duplicate_delivery"}
    try:
        fields = lead_fields(data if data is not None else fetch_lead(connection, leadgen_id))
    except MetaError as exc:
        capture.write_log("meta", "rejected", _("Graph API: {0}").format(exc), {}, meta_connection=connection.name, external_id=leadgen_id)
        return {"leadgen_id": leadgen_id, "result": "rejected", "retry": True}
    try:
        outcome = capture.run_process(connection, "meta", fields, external_id=leadgen_id)
    except capture.Rejected as exc:
        # a refusal of the data (no phone, no responsible) is final: Meta is answered 200 and does not repeat it
        return {"leadgen_id": leadgen_id, "result": "rejected", "reason": exc.text, "retry": exc.status >= 500}
    return {"leadgen_id": leadgen_id, "result": outcome["result"], "lead": outcome["lead"]}


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def webhook():
    """Callback URL of the Meta app: GET — the verification (hub.challenge), POST — the `leadgen` events."""
    request = frappe.local.request
    if request.method == "GET":
        form = frappe.local.form_dict
        challenge = form.get("hub.challenge")
        if form.get("hub.mode") == "subscribe" and challenge and verify_token_known(form.get("hub.verify_token")):
            frappe.local.response.update({"type": "download", "filename": "challenge.txt", "content_type": "text/plain",
                                          "display_content_as": "inline", "filecontent": str(challenge)})
            return None
        frappe.local.response["http_status_code"] = 403
        return {"ok": False, "error": _("Невірний токен перевірки")}
    answer = handle_delivery(request.get_data(), request.headers.get(SIGNATURE_HEADER, ""))
    frappe.local.response["http_status_code"] = answer.pop("status", 200)
    return answer


def verify_token_known(token):
    token = token or ""
    return any(_secret(c, "verify_token") and hmac.compare_digest(_secret(c, "verify_token"), token) for c in active_connections())


# ---- the central mode (T-2812): the one Meta app of BeeOne in the admin ----
#
# The admin (admin.beeone.tech) keeps the app secret and the page tokens, takes the `leadgen` webhook of Meta, fetches
# the lead and hands it here signed with Ed25519 — the key whose public half is built into the platform
# (frappe.beeone.subscription). The site keeps no secret of Meta in this mode.

ADMIN_PATH = "/api/method/beeone_admin.api.meta."
CENTRAL_MAX_AGE = 600
ADMIN_SIGNATURE = "Невірний підпис адмінки BeeOne"


def admin_key():
    from frappe.beeone import subscription

    doc = frappe.get_single(subscription.DOCTYPE)
    key = doc.get_password("installation_key", raise_exception=False) if doc.installation_key else None
    return key, (doc.server_url or subscription.DEFAULT_SERVER).rstrip("/")


def central_available():
    """The site has the installation key of BeeOne: it can connect Facebook through the admin."""
    return bool(admin_key()[0])


def admin_post(url, body, headers):
    """The only network call of the central mode (replaced in tests): (HTTP status, answer)."""
    import requests

    try:
        response = requests.post(url, json=body, headers=headers, timeout=20)
    except requests.RequestException as exc:
        raise MetaError(_("Немає зв'язку з сервером BeeOne: {0}").format(exc)) from exc
    try:
        answer = response.json()
    except ValueError:
        answer = {}
    message = answer.get("message") if isinstance(answer, dict) else None
    return response.status_code, message if isinstance(message, dict) else {}


class AdminError(frappe.ValidationError):
    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


def admin_call(method, body=None, missing_ok=False):
    """A call of the admin with the installation key; a refusal is AdminError (shown to the user) with the HTTP status.
    `missing_ok`: 404 (the admin does not know the page for this site) returns None."""
    from frappe.beeone import subscription

    key, server = admin_key()
    if not key:
        frappe.throw(_("Сайт не підключено до BeeOne: немає ключа встановлення"), AdminError)
    try:
        status, answer = admin_post(server + ADMIN_PATH + method, body or {}, {subscription.KEY_HEADER: key})
    except MetaError as exc:
        frappe.throw(str(exc), AdminError)
    if status == 404 and missing_ok:
        return None
    if status != 200:
        texts = {401: _("Сервер BeeOne не прийняв ключ встановлення"),
                 503: _("Підключення Facebook зараз недоступне на сервері BeeOne"),
                 400: _("Сервер BeeOne не прийняв адресу цього сайту"),
                 404: _("Сторінку не підключено цим сайтом")}
        text = texts.get(status) or _("Немає зв'язку з сервером BeeOne: {0}").format(f"HTTP {status}")
        frappe.msgprint(text, title=_("Сервер BeeOne"), indicator="red")
        raise AdminError(text, status)
    return answer


def admin_signature_valid(payload, signature):
    from frappe.beeone.subscription import verify

    return isinstance(payload, dict) and verify(payload, signature or "")


def _fresh(issued_at):
    try:
        age = frappe.utils.time_diff_in_seconds(frappe.utils.now_datetime(), frappe.utils.get_datetime(issued_at))
    except Exception:
        return False
    return -CENTRAL_MAX_AGE < age < CENTRAL_MAX_AGE


@capture.as_system
def handle_central(body):
    """A lead from the admin: its signature, this installation, a fresh time, a connected page → the same intake."""
    try:
        message = json.loads(body.decode("utf-8"))
        payload, signature = message["payload"], message["signature"]
    except (ValueError, KeyError, TypeError, AttributeError):
        capture.write_log("meta", "rejected", _("Тіло запиту не є JSON"), {})
        return {"ok": False, "error": _("Тіло запиту не є JSON"), "status": 400}
    own = frappe.db.get_single_value("BeeOne Account", "instance_id")
    if not admin_signature_valid(payload, signature) or (own and payload.get("instance_id") != own) or not _fresh(payload.get("issued_at")):
        try:
            capture.check_rate("meta_bad", capture.request_ip(), capture._limit("lead_capture_ip_limit", capture.IP_LIMIT))
        except capture.Rejected:
            return {"ok": False, "error": _("Забагато запитів"), "status": 429}
        capture.write_log("meta", "rejected", _(ADMIN_SIGNATURE), {})
        return {"ok": False, "error": _(ADMIN_SIGNATURE), "status": 403}
    page_id, leadgen_id = str(payload.get("page_id") or ""), str(payload.get("leadgen_id") or "")
    connections = [c for c in active_connections() if c.mode == "central" and page_id and c.page_id == page_id]
    if not connections or not leadgen_id:
        capture.write_log("meta", "rejected", _("Сторінку не підключено"), {"page_ids": page_id}, external_id=leadgen_id or None)
        return {"ok": False, "error": _("Сторінку не підключено"), "status": 404}
    outcome = _take(connections, leadgen_id, {page_id}, data=payload.get("lead") or {})
    status = 502 if outcome.get("retry") else 200
    return {"ok": status == 200, "status": status, "results": [outcome]}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def central_delivery():
    """The admin of BeeOne hands over a lead of a Facebook page connected by this site."""
    answer = handle_central(frappe.local.request.get_data())
    frappe.local.response["http_status_code"] = answer.pop("status", 200)
    return answer


def emulate_central(connection, fields=None, platform="fb"):
    """«Надіслати тестову заявку» of the central mode: an emulated lead taken as the admin would hand it over."""
    leadgen_id = emulator_register(fields, platform)
    page_id = connection.page_id or "emu-page"
    return {"ok": True, "results": [capture.as_system(_take)([connection], leadgen_id, {page_id}, data=emulated_lead(leadgen_id))]}
