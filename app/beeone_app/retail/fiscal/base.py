# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Base of the real fiscal providers (ROZ-030): a call through the transport with logging, masking and error mapping.

Single source of truth: docs/роздріб/фіскальні-пристрої.md. Secrets of the config never reach a log or a message.
"""

from frappe import _

from frappe.beeone.providers import MASK, log_call
from frappe.beeone.providers.fiscal import FiscalDevice, FiscalError, FiscalOffline
from beeone_app.retail.fiscal.http import TransportDown

SECRET_KEYS = ("license_key", "provider_login", "provider_password")


class BaseFiscalDevice(FiscalDevice):
    """`config`: fiscal_number, serial_number, license_key, provider_login, provider_password, api_url, test_mode, kep_setting."""

    name = ""

    def __init__(self, config: dict, transport):
        self.config = config
        self.transport = transport

    def ping(self) -> dict:
        """{fiscal_number, serial_number} of the device as the provider knows it."""
        raise NotImplementedError

    def _secrets(self) -> list[str]:
        values = {self.config.get(key) for key in SECRET_KEYS}
        # longest first so that a secret containing another one is replaced whole
        return sorted((v for v in values if v and isinstance(v, str)), key=len, reverse=True)

    def _scrub(self, value):
        """A copy of the value where every secret of the config is replaced with ***."""
        if isinstance(value, str):
            for secret in self._secrets():
                value = value.replace(secret, MASK)
            return value
        if isinstance(value, dict):
            return {self._scrub(k): self._scrub(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._scrub(v) for v in value]
        return value

    def _call(self, name, method, url, headers=None, json=None, data=None, timeout=15, offline_ok=False):
        """One request to the provider; returns the JSON of the answer ({} when there is none)."""
        log_call(self.name, name, http_method=method, url=url, headers=self._scrub(headers), body=self._scrub(json if json is not None else data))
        try:
            response = self.transport.request(method, url, headers=headers, json=json, data=data, timeout=timeout)
        except TransportDown as exc:
            if offline_ok:
                raise FiscalOffline(_("Немає зв'язку з сервером ПРРО")) from exc
            raise FiscalError(_("Немає зв'язку з сервером ПРРО")) from exc
        if response.status >= 400:
            raise FiscalError(self._scrub(self._error_text(response)))
        return response.json or {}

    @staticmethod
    def _error_text(response) -> str:
        body = response.json or {}
        message = body.get("message") or body.get("detail") or body.get("error")
        if isinstance(message, (dict, list)):
            message = str(message)
        return message or response.text or _("Помилка сервера ПРРО: HTTP {0}").format(response.status)
