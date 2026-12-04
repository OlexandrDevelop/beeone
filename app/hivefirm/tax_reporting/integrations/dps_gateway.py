# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Transport to the DPS Electronic Cabinet (ZVT-029, steps A4-A6).

Single source of truth: docs/звітність/подання-звітності.md

Endpoint, send/receipts paths, protocol and authorization come only from the
reporting setting; nothing about the current DPS protocol is hardcoded. The
HTTP layer is an injected `transport` callable so the real protocol is
confirmed on a working key at deployment. A timeout is never retried here:
the document may already be accepted, so the caller must reconcile receipts.
"""

import base64

try:
    import frappe
    from frappe import _

    _BaseError = frappe.ValidationError
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    _BaseError = ValueError

ENVIRONMENTS = ("production", "staging", "sandbox")
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class GatewayError(_BaseError):
    """Gateway call failed with a definite outcome (nothing was accepted)."""


class GatewayTimeout(GatewayError):
    """Outcome unknown: the request may have been processed. Never auto-resend."""


class GatewayUnavailable(GatewayError):
    """The gateway does not offer this capability."""


class GatewayConfig:
    """Endpoint data taken from the reporting setting."""

    def __init__(self, environment, base_url, send_path, receipts_path,
                 incoming_path=None, timeout=TIMEOUT_SECONDS, max_response=MAX_RESPONSE_BYTES):
        if environment not in ENVIRONMENTS:
            raise GatewayError(_("Невідоме середовище шлюзу {0}").format(environment))
        if not (base_url and str(base_url).lower().startswith("https://")):
            raise GatewayError(_("Адреса шлюзу ДПС має бути HTTPS і задана в налаштуванні подання"))
        if not (send_path and receipts_path):
            raise GatewayError(_("У налаштуванні подання не задано шляхи send / receipts"))
        self.environment = environment
        self.base_url = base_url.rstrip("/")
        self.send_path = send_path
        self.receipts_path = receipts_path
        self.incoming_path = incoming_path or None
        self.timeout = min(timeout or TIMEOUT_SECONDS, TIMEOUT_SECONDS)
        self.max_response = min(max_response or MAX_RESPONSE_BYTES, MAX_RESPONSE_BYTES)

    @classmethod
    def from_setting(cls, setting):
        """`setting`: dict or document with the gateway fields."""
        get = setting.get if isinstance(setting, dict) else (lambda k: getattr(setting, k, None))
        return cls(get("environment"), get("gateway_url"), get("send_path"), get("receipts_path"),
                   incoming_path=get("incoming_path"))

    def url(self, path):
        return f"{self.base_url}/{path.lstrip('/')}"

    @property
    def supports_incoming(self):
        return bool(self.incoming_path)


class DpsGateway:
    """`transport(method, url, json, timeout) -> (status_code, body_bytes, parsed_json)`.

    Raises TimeoutError on timeout and OSError on other network failures.
    """

    def __init__(self, config, transport, authorizer=None):
        self.config = config
        self.transport = transport
        self.authorizer = authorizer  # callable(payload) -> signed EDRPOU auth block

    def _call(self, path, payload):
        try:
            status, body, data = self.transport("POST", self.config.url(path), payload, self.config.timeout)
        except TimeoutError:
            raise GatewayTimeout(_("Шлюз ДПС не відповів вчасно; стан невідомий, спершу оновіть квитанції")) from None
        except OSError:
            raise GatewayError(_("Обрив зв'язку зі шлюзом ДПС")) from None
        if body is not None and len(body) > self.config.max_response:
            raise GatewayError(_("Відповідь шлюзу перевищує допустимий розмір"))
        if status >= 500:
            raise GatewayError(_("Шлюз ДПС тимчасово недоступний (код {0})").format(status))
        return status, data

    def send(self, signed_xml, file_name, edrpou):
        """One POST, no retry. Returns {"accepted": bool, "message": str}.

        accepted=False means the gateway explicitly rejected the file.
        """
        payload = {
            "edrpou": edrpou,
            "file_name": file_name,
            "document": base64.b64encode(signed_xml).decode("ascii"),
        }
        if self.authorizer:
            payload["auth"] = self.authorizer(payload)
        status, data = self._call(self.config.send_path, payload)
        data = data or {}
        if status >= 400 or data.get("status") == "rejected":
            return {"accepted": False, "message": str(data.get("message") or _("Шлюз відхилив документ"))[:500]}
        return {"accepted": True, "message": ""}

    def fetch_receipts(self, edrpou, xml_hashes):
        """Raw receipts (unverified) for the given sent documents."""
        payload = {"edrpou": edrpou, "xml_hashes": list(xml_hashes)}
        if self.authorizer:
            payload["auth"] = self.authorizer(payload)
        status, data = self._call(self.config.receipts_path, payload)
        if status >= 400:
            raise GatewayError(_("Шлюз ДПС не віддав квитанції (код {0})").format(status))
        return list((data or {}).get("receipts") or [])

    def fetch_incoming(self, edrpou, date_from, date_to):
        """Registered incoming tax invoices; only if the gateway confirms the capability."""
        if not self.config.supports_incoming:
            raise GatewayUnavailable(_("Недоступно: шлюз не віддає реєстр отриманих ПН"))
        payload = {"edrpou": edrpou, "date_from": str(date_from), "date_to": str(date_to)}
        if self.authorizer:
            payload["auth"] = self.authorizer(payload)
        status, data = self._call(self.config.incoming_path, payload)
        if status >= 400:
            raise GatewayError(_("Шлюз ДПС не віддав реєстр ПН (код {0})").format(status))
        return list((data or {}).get("documents") or [])
