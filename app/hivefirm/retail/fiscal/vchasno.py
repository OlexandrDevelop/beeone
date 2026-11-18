# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider Vchasno.Kasa (ROZ-033): FiscalDevice over one endpoint, authorised by the token of the register.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
The exchange format is an assumption to be checked against the documentation of the service.
"""

from frappe import _

from frappe.beeone.providers.fiscal import COUNT_KEYS, MONEY_KEYS, FiscalError
from hivefirm.retail.fiscal.base import BaseFiscalDevice

DEFAULT_API_URL = "https://kasa.vchasno.ua/api/v3"
ENDPOINT = "/fiscal/execute"

OPEN_SHIFT, SELL, RETURN, SERVICE_IN, SERVICE_OUT, X_REPORT, CLOSE_SHIFT, PING = 0, 1, 2, 3, 4, 10, 11, 100
PAY_TYPES = {"cash": 0, "card": 1}


class VchasnoDevice(BaseFiscalDevice):
    name = "vchasno_kasa"

    def _url(self) -> str:
        base = (self.config.get("api_url") or DEFAULT_API_URL).rstrip("/")
        return base + ENDPOINT

    def _execute(self, call_name, task, receipt=None, offline_ok=False) -> dict:
        body = {"fiscal": {"task": task}}
        if receipt is not None:
            body["fiscal"]["receipt"] = receipt
        headers = {"Authorization": self.config.get("license_key") or "", "Content-Type": "application/json"}
        answer = self._call(call_name, "POST", self._url(), headers=headers, json=body, offline_ok=offline_ok)
        error = answer.get("errortxt")
        if error:
            raise FiscalError(self._scrub(str(error)))
        return answer.get("info") or {}

    @staticmethod
    def _error_text(response) -> str:
        if response.status == 401:
            return _("Невірний токен каси")
        return BaseFiscalDevice._error_text(response)

    def open_shift(self) -> dict:
        info = self._execute("open_shift", OPEN_SHIFT)
        return {"shift_id": info.get("shift_id"), "opened_at": info.get("opened_at")}

    @staticmethod
    def _receipt(receipt: dict) -> dict:
        rows = [
            {
                "code": row.get("code"),
                "name": row.get("name"),
                "cnt": row.get("quantity"),
                "price": row.get("price"),
                "taxgrp": row.get("vat_group"),
            }
            for row in receipt.get("goods") or []
        ]
        payments = receipt.get("payments") or {}
        pays = [{"type": PAY_TYPES[kind], "sum": int(payments[kind])} for kind in PAY_TYPES if payments.get(kind)]
        return {"id": receipt.get("id"), "rows": rows, "pays": pays, "sum": receipt.get("total")}

    def _sale(self, call_name, task, receipt) -> dict:
        body = self._receipt(receipt)
        if task == RETURN:
            body["related_id"] = receipt.get("related_id")
        info = self._execute(call_name, task, body, offline_ok=True)
        return {key: info.get(key) for key in ("fiscal_code", "fiscal_datetime", "qr")}

    def sell(self, receipt: dict) -> dict:
        return self._sale("sell", SELL, receipt)

    def refund(self, receipt: dict) -> dict:
        return self._sale("refund", RETURN, receipt)

    def service_in(self, amount: int) -> dict:
        info = self._execute("service_in", SERVICE_IN, {"sum": amount})
        return {"fiscal_code": info.get("fiscal_code")}

    def service_out(self, amount: int) -> dict:
        info = self._execute("service_out", SERVICE_OUT, {"sum": amount})
        return {"fiscal_code": info.get("fiscal_code")}

    @staticmethod
    def _z_keys(info: dict) -> dict:
        return {key: int(info.get(key) or 0) for key in MONEY_KEYS + COUNT_KEYS}

    def x_report(self) -> dict:
        return self._z_keys(self._execute("x_report", X_REPORT))

    def close_shift(self) -> dict:
        info = self._execute("close_shift", CLOSE_SHIFT)
        return {**self._z_keys(info), "z_report_no": info.get("z_report_no")}

    def ping(self) -> dict:
        info = self._execute("ping", PING)
        return {"fiscal_number": info.get("fiscal_number"), "serial_number": info.get("serial_number")}
