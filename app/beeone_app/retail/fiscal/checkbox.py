# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Checkbox provider (ROZ-031): the FiscalDevice contract over the HTTP transport.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
The exchange format is the one accepted in tasks/роздріб/ROZ-031-prov-checkbox.md.
"""

from frappe import _

from frappe.beeone.providers import log_call
from frappe.beeone.providers.fiscal import Z_KEYS, FiscalError
from beeone_app.retail.fiscal.base import BaseFiscalDevice
from beeone_app.retail.fiscal.http import TransportDown

BASE_URL = "https://api.checkbox.in.ua/api/v1"
TEST_URL = "https://dev-api.checkbox.in.ua/api/v1"
QR_URL = "https://check.checkbox.in.ua/{0}"


class CheckboxDevice(BaseFiscalDevice):
    name = "checkbox"

    def __init__(self, config: dict, transport):
        super().__init__(config, transport)
        self._token = None

    # --- transport -------------------------------------------------------

    def _base_url(self) -> str:
        url = self.config.get("api_url")
        if url:
            return url.rstrip("/")
        return TEST_URL if self.config.get("test_mode") else BASE_URL

    def _sign_in(self):
        body = {"login": self.config.get("provider_login"), "password": self.config.get("provider_password")}
        answer = self._call("signin", "POST", f"{self._base_url()}/cashier/signin", json=body)
        token = answer.get("access_token")
        if not token:
            raise FiscalError(_("Checkbox не повернув токен доступу"))
        self._token = token

    def _headers(self) -> dict:
        return {"X-License-Key": self.config.get("license_key"), "Authorization": f"Bearer {self._token}"}

    def _api(self, name, method, path, json=None, offline_ok=False) -> dict:
        """A call with the license and the token; a 401 makes one new sign-in and one repeat."""
        url = f"{self._base_url()}{path}"
        for attempt in (0, 1):
            if not self._token:
                self._sign_in()
            headers = self._headers()
            log_call(self.name, name, http_method=method, url=url, headers=self._scrub(headers), body=self._scrub(json))
            try:
                response = self.transport.request(method, url, headers=headers, json=json, timeout=15)
            except TransportDown as exc:
                message = _("Немає зв'язку з сервером ПРРО")
                if offline_ok:
                    from frappe.beeone.providers.fiscal import FiscalOffline

                    raise FiscalOffline(message) from exc
                raise FiscalError(message) from exc
            if response.status == 401 and attempt == 0:
                self._token = None
                continue
            if response.status >= 400:
                raise FiscalError(self._scrub(self._error_text(response)))
            return response.json or {}
        return {}

    # --- shift -----------------------------------------------------------

    def open_shift(self) -> dict:
        answer = self._api("open_shift", "POST", "/shifts")
        return {"shift_id": answer.get("id"), "opened_at": answer.get("opened_at")}

    def close_shift(self) -> dict:
        answer = self._api("close_shift", "POST", "/shifts/close")
        report = answer.get("z_report") or {}
        result = self._z_keys(report)
        result["z_report_no"] = report.get("serial")
        return result

    def x_report(self) -> dict:
        return self._z_keys(self._api("x_report", "POST", "/reports"))

    @staticmethod
    def _z_keys(report: dict) -> dict:
        rows = {row.get("type"): row for row in report.get("payments") or []}
        cash, cashless = rows.get("CASH", {}), rows.get("CASHLESS", {})
        result = {
            "sell_cash": cash.get("sell_sum", 0),
            "sell_card": cashless.get("sell_sum", 0),
            "return_cash": cash.get("return_sum", 0),
            "return_card": cashless.get("return_sum", 0),
            "service_in": cash.get("service_in", 0),
            "service_out": cash.get("service_out", 0),
            "receipts_count": report.get("sell_receipts_count", 0),
            "returns_count": report.get("return_receipts_count", 0),
        }
        assert set(result) == set(Z_KEYS)
        return result

    # --- receipts --------------------------------------------------------

    @staticmethod
    def _receipt_body(receipt: dict) -> dict:
        goods = [
            {
                "good": {"code": item["code"], "name": item["name"], "price": item["price"]},
                "quantity": item["quantity"],
                "taxes": [item["vat_group"]],
            }
            for item in receipt.get("goods") or []
        ]
        payments = receipt.get("payments") or {}
        rows = []
        if payments.get("cash"):
            rows.append({"type": "CASH", "value": payments["cash"]})
        if payments.get("card"):
            rows.append({"type": "CASHLESS", "value": payments["card"]})
        return {"id": receipt["id"], "goods": goods, "payments": rows}

    @staticmethod
    def _receipt_result(answer: dict) -> dict:
        return {
            "fiscal_code": answer.get("fiscal_code"),
            "fiscal_datetime": answer.get("fiscal_date"),
            "qr": QR_URL.format(answer.get("id")),
        }

    def sell(self, receipt: dict) -> dict:
        answer = self._api("sell", "POST", "/receipts/sell", json=self._receipt_body(receipt), offline_ok=True)
        return self._receipt_result(answer)

    def refund(self, receipt: dict) -> dict:
        body = self._receipt_body(receipt)
        body["related_receipt_id"] = receipt.get("related_id")
        answer = self._api("refund", "POST", "/receipts/return", json=body, offline_ok=True)
        return self._receipt_result(answer)

    def _service(self, name, value) -> dict:
        answer = self._api(name, "POST", "/receipts/service", json={"payment": {"type": "CASH", "value": value}})
        return {"fiscal_code": answer.get("fiscal_code")}

    def service_in(self, amount: int) -> dict:
        return self._service("service_in", abs(amount))

    def service_out(self, amount: int) -> dict:
        return self._service("service_out", -abs(amount))

    def send_receipt_email(self, receipt_id, email) -> dict:
        return self._api("send_receipt_email", "POST", f"/receipts/{receipt_id}/email", json={"email": email})

    # --- device ----------------------------------------------------------

    def ping(self) -> dict:
        self._api("ping", "GET", "/cashier/me")
        fiscal_number = self.config.get("fiscal_number")
        serial_number = self.config.get("serial_number")
        if not (fiscal_number and serial_number):
            register = self._api("cash_register_info", "GET", "/cash-registers/info").get("cash_register") or {}
            fiscal_number = fiscal_number or register.get("fiscal_number")
            serial_number = serial_number or register.get("number")
        return {"fiscal_number": fiscal_number, "serial_number": serial_number}
