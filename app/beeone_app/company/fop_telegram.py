# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Telegram-сповіщення ФОП (T17): бот BeeOne через адмінку або власний бот сайту.

Пріоритет каналу: власний бот → бот BeeOne → немає; на хмарному сайті власний бот заборонений.
Прив'язка користувача лежить у його user defaults: `beeone_telegram_ref` (випадковий ідентифікатор для бота BeeOne)
і `beeone_telegram_chat` (лише для власного бота). Токен бота ніколи не потрапляє у відповідь чи журнал.
"""

from __future__ import annotations

import hmac
import json
import secrets

import frappe
import requests
from frappe import _
from frappe.utils import cint, get_url

from beeone_app.company.fop_mode import fop_premium
from beeone_app.company.settings import ADMIN_ROLE, DOCTYPE, clear_settings_cache

REF_KEY = "beeone_telegram_ref"
CHAT_KEY = "beeone_telegram_chat"
CODE_TTL = 900
MAX_TEXT = 3500
TIMEOUT = 20
OWN, BEEONE = "own", "beeone"
BEEONE_PATH = "/api/method/beeone_admin.api.telegram."
WEBHOOK_METHOD = "beeone_app.company.fop_telegram.webhook"
NOT_PREMIUM = "Telegram-сповіщення недоступні для цієї інсталяції"
STATUS_KINDS = {401: "key", 402: "subscription", 404: "not_linked", 410: "unlinked", 429: "limit", 503: "unavailable"}
KIND_MESSAGES = {
    "key": "Сервер BeeOne не прийняв ключ інсталяції",
    "subscription": "Бот BeeOne доступний у підписці BeeOne з функцією Telegram",
    "not_linked": "Telegram не підключено",
    "unlinked": "Бот заблоковано в Telegram: підключіть його знову",
    "limit": "Ліміт Telegram-повідомлень на сьогодні вичерпано",
    "unavailable": "Бот Telegram зараз недоступний",
}


class TelegramError(Exception):
    def __init__(self, kind, message=None):
        super().__init__(kind)
        self.kind = kind
        self.message = message or KIND_MESSAGES.get(kind) or KIND_MESSAGES["unavailable"]


def _cloud() -> bool:
    # T-3116 D7: a demo site is a site of BeeOne's own cloud: its visitor has no server of their own, no own bot
    from frappe.beeone import demo_mode

    return bool(frappe.conf.get("beeone_cloud")) or demo_mode.enabled()


def _own_token() -> str:
    doc = frappe.get_single(DOCTYPE)
    return doc.get_password("telegram_bot_token", raise_exception=False) or ""


def _account():
    from frappe.beeone import subscription

    doc = frappe.get_single(subscription.DOCTYPE)
    key = doc.get_password("installation_key", raise_exception=False) if doc.installation_key else None
    return doc, key


def channel() -> str | None:
    if not _cloud() and _own_token():
        return OWN
    from frappe.beeone import subscription

    if _account()[1] and subscription.has_feature("telegram"):
        return BEEONE
    return None


def _require_premium() -> None:
    if not fop_premium():
        frappe.throw(_(NOT_PREMIUM), frappe.PermissionError)


def user_ref(user: str | None = None) -> str:
    user = user or frappe.session.user
    ref = frappe.db.get_default(REF_KEY, parent=user)
    if not ref:
        ref = secrets.token_hex(16)
        frappe.db.set_default(REF_KEY, ref, parent=user)
    return ref


# ---- бот BeeOne (адмінка) ----


def _beeone(method: str, **payload) -> dict:
    """Відповідь адмінки; помилка — TelegramError з видом (key, subscription, not_linked, unlinked, limit, unavailable)."""
    from frappe.beeone import subscription

    doc, key = _account()
    if not key:
        raise TelegramError("key")
    url = (doc.server_url or subscription.DEFAULT_SERVER).rstrip("/") + BEEONE_PATH + method
    try:
        response = requests.post(url, json=payload, headers={subscription.KEY_HEADER: key}, timeout=subscription.TIMEOUT)
    except requests.RequestException as e:
        raise TelegramError("unavailable") from e
    try:
        body = response.json().get("message") or {}
    except (ValueError, AttributeError):
        body = {}
    if response.status_code != 200 or body.get("error"):
        kind = body.get("error") or STATUS_KINDS.get(response.status_code)
        raise TelegramError(kind or "unavailable", None)
    return body


# ---- Bot API власного бота ----


def _bot_call(token: str, method: str, payload: dict | None = None) -> tuple[int, dict]:
    """(HTTP-код, JSON) виклику Bot API; текст винятку містить адресу з токеном, тому не використовується."""
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload or {}, timeout=TIMEOUT)
    except requests.RequestException:
        return 0, {}
    try:
        body = response.json()
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def _settings_value(field: str) -> str:
    return frappe.get_single(DOCTYPE).get_password(field, raise_exception=False) or ""


def _code_key(code: str) -> str:
    return frappe.cache.make_key(f"beeone_app:tg_link:{code}")


def _log(what: str, status=None) -> None:
    frappe.log_error(title="ФОП Telegram", message=f"{what}: {status if status is not None else 'помилка'}")


# ---- API сторінки ----


@frappe.whitelist()
def state() -> dict:
    _require_premium()
    user = frappe.session.user
    kind = channel()
    result = {
        "channel": kind,
        "linked": False,
        "cloud": _cloud(),
        "own_bot": bool(_own_token()) and not _cloud(),
        "bot_username": frappe.db.get_single_value(DOCTYPE, "telegram_bot_username") if kind == OWN else None,
        "can_manage_bot": _is_admin() and not _cloud(),
        "email": frappe.db.get_value("User", user, "email"),
        "error": None,
    }
    if kind == OWN:
        result["linked"] = bool(frappe.db.get_default(CHAT_KEY, parent=user))
    elif kind == BEEONE:
        try:
            result["linked"] = bool(_beeone("status", user_ref=user_ref(user)).get("linked"))
        except TelegramError as e:
            result["error"] = _(e.message)
    return result


@frappe.whitelist()
def link() -> dict:
    _require_premium()
    user = frappe.session.user
    kind = channel()
    if not kind:
        frappe.throw(_("Бот Telegram не підключено: потрібна підписка BeeOne з функцією Telegram або власний бот"))
    if kind == OWN:
        code = secrets.token_urlsafe(24)
        frappe.cache.set_value(_code_key(code), user, expires_in_sec=CODE_TTL)
        username = frappe.db.get_single_value(DOCTYPE, "telegram_bot_username")
        url, expires = f"https://t.me/{username}?start={code}", CODE_TTL
    else:
        try:
            body = _beeone("link", user_ref=user_ref(user))
        except TelegramError as e:
            frappe.throw(_(e.message))
        url, expires = body.get("url"), cint(body.get("expires_in")) or CODE_TTL
    from beeone_app.sales.print_format.qr_jinja import qr

    return {"channel": kind, "url": url, "expires_in": expires, "qr": qr(url)}


@frappe.whitelist()
def unlink() -> dict:
    _require_premium()
    user = frappe.session.user
    kind = channel()
    if kind == OWN:
        _unbind(user)
    elif kind == BEEONE:
        try:
            _beeone("unlink", user_ref=user_ref(user))
        except TelegramError as e:
            frappe.throw(_(e.message))
    return {"ok": True}


@frappe.whitelist()
def send_test() -> dict:
    _require_premium()
    if not send(frappe.session.user, _("Тестове сповіщення BeeOne: Telegram підключено")):
        frappe.throw(_("Не вдалося надіслати: підключіть Telegram або спробуйте пізніше"))
    return {"ok": True}


# ---- надсилання ----


def _text_of(text, url) -> tuple[str, str | None]:
    text = (text if isinstance(text, str) else str(text or ""))[:MAX_TEXT]
    if url:
        url = str(url)
        if not url.startswith(("http://", "https://")):
            url = get_url(url)
    return text, url or None


def send(user: str, text: str, url: str | None = None) -> bool:
    """Надсилає сповіщення користувачу; ніколи не кидає виняток, у журнал не пише токен."""
    try:
        if not fop_premium():
            return False
        text, url = _text_of(text, url)
        if not text.strip():
            return False
        kind = channel()
        if kind == OWN:
            return _send_own(user, text, url)
        if kind == BEEONE:
            return _send_beeone(user, text, url)
    except Exception as e:
        _log("send", type(e).__name__)
    return False


def _send_beeone(user, text, url) -> bool:
    payload = {"user_ref": user_ref(user), "text": text}
    if url:
        payload["url"] = url
    try:
        _beeone("send", **payload)
    except TelegramError as e:
        if e.kind not in ("not_linked", "unlinked"):
            _log("beeone send", e.kind)
        return False
    return True


def _send_own(user, text, url) -> bool:
    chat = frappe.db.get_default(CHAT_KEY, parent=user)
    if not chat:
        return False
    if url:
        text = f"{text[: MAX_TEXT - len(url) - 1]}\n{url}"
    code, _body = _bot_call(_own_token(), "sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": True})
    if code == 403:
        _unbind(user)
        return False
    if code != 200:
        _log("sendMessage", code)
        return False
    return True


# ---- власний бот ----


def _is_admin() -> bool:
    return frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & {ADMIN_ROLE, "System Manager"})


@frappe.whitelist(allow_guest=True, methods=["POST"])
def webhook():
    expected = _settings_value("telegram_webhook_secret") if fop_premium() and not _cloud() else ""
    given = frappe.get_request_header("X-Telegram-Bot-Api-Secret-Token") or ""
    if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
        frappe.local.response["http_status_code"] = 403
        return {"error": "forbidden"}
    message = _update()
    chat_id = str((message.get("chat") or {}).get("id") or "")
    raw = message.get("text")
    text = raw.strip() if isinstance(raw, str) else ""
    token = _own_token()
    if not chat_id or not token:
        return {"ok": True}
    frappe.local.lang = "uk"
    parts = text.split(maxsplit=1)
    command = parts[0].split("@")[0] if parts else ""
    if command == "/start" and len(parts) > 1:
        reply = _bind(parts[1].strip(), chat_id)
    elif command == "/stop":
        for user in frappe.get_all("DefaultValue", {"defkey": CHAT_KEY, "defvalue": chat_id}, pluck="parent"):
            _unbind(user)
        reply = _("Відключено")
    else:
        reply = _("Це бот сповіщень BeeOne. Підключіть його на сторінці «Сповіщення» вашого сайту; /stop відключає")
    code, _body = _bot_call(token, "sendMessage", {"chat_id": chat_id, "text": reply})
    if code != 200:
        _log("reply", code)
    return {"ok": True}


def _update() -> dict:
    message = frappe.form_dict.get("message")
    if message is None:
        data = frappe.request.get_json(silent=True) if frappe.request else None
        message = (data or {}).get("message")
    if isinstance(message, str):
        try:
            message = json.loads(message)
        except ValueError:
            message = None
    return message if isinstance(message, dict) else {}


def _unbind(user: str) -> None:
    """Знімає прив'язку власного бота: chat_id не зберігається далі."""
    frappe.db.delete("DefaultValue", {"parent": user, "defkey": CHAT_KEY})
    frappe.clear_cache(user=user)


def _bind(code: str, chat_id: str) -> str:
    """Відповідь на /start <код>: код одноразовий."""
    key = _code_key(code)
    user = frappe.cache.get_value(key)
    frappe.cache.delete_value(key)
    if not user or not frappe.db.exists("User", user):
        return _("Код недійсний")
    _unbind(user)
    frappe.db.set_default(CHAT_KEY, chat_id, parent=user)
    return _("Telegram підключено до BeeOne")


@frappe.whitelist()
def set_own_bot(token=None) -> dict:
    _require_premium()
    if not _is_admin():
        frappe.throw(_("Недостатньо прав для налаштування бота"), frappe.PermissionError)
    if _cloud():
        frappe.throw(_("На хмарному сайті власний бот недоступний"), frappe.PermissionError)
    token = (token or "").strip() if isinstance(token, str) else ""
    refused = _("Telegram відхилив токен")
    if not token:
        frappe.throw(refused)
    code, body = _bot_call(token, "getMe")
    username = (body.get("result") or {}).get("username")
    if code != 200 or not body.get("ok") or not username:
        frappe.throw(refused)
    secret = secrets.token_urlsafe(32)
    code, body = _bot_call(
        token,
        "setWebhook",
        {"url": get_url() + "/api/method/" + WEBHOOK_METHOD, "secret_token": secret, "allowed_updates": ["message"]},
    )
    if code != 200 or not body.get("ok"):
        frappe.throw(refused)
    _store(token, username, secret)
    return {"username": username}


@frappe.whitelist()
def remove_own_bot() -> dict:
    _require_premium()
    if not _is_admin():
        frappe.throw(_("Недостатньо прав для налаштування бота"), frappe.PermissionError)
    token = _own_token()
    if token:
        _bot_call(token, "deleteWebhook")
    _store("", "", "")
    return {"ok": True}


def _store(token: str, username: str, secret: str) -> None:
    from frappe.utils.password import set_encrypted_password

    for field, value in (("telegram_bot_token", token), ("telegram_webhook_secret", secret)):
        if value:
            set_encrypted_password(DOCTYPE, DOCTYPE, value, field)
            frappe.db.set_single_value(DOCTYPE, field, "*" * 8)
        else:
            frappe.db.delete("__Auth", {"doctype": DOCTYPE, "name": DOCTYPE, "fieldname": field})
            frappe.db.set_single_value(DOCTYPE, field, "")
    frappe.db.set_single_value(DOCTYPE, "telegram_bot_username", username)
    frappe.clear_document_cache(DOCTYPE, DOCTYPE)
    clear_settings_cache()
