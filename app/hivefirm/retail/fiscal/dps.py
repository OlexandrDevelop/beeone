# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider of the DPS software cash register, PRRO (ROZ-035): FiscalDevice over the JSON API of the DPS cabinet.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
Every request body is the JSON signed with the KEP through the platform `SignatureProvider`; the answer is a signed JSON
that is verified. The key and its password live only for one call: they are never stored, logged or shown in `repr`.
The format is accepted in the task and has to be checked against the official DPS API for PRRO.
"""

import json

import frappe
from frappe import _

from frappe.beeone.providers import get_signature_provider, log_call
from frappe.beeone.providers.fiscal import CARD, CASH, FiscalError, FiscalOffline
from frappe.beeone.providers.signature import ProviderKey, SignatureError
from hivefirm.retail.fiscal.base import BaseFiscalDevice
from hivefirm.retail.fiscal.http import TransportDown

DEFAULT_URL = "https://cabinet.tax.gov.ua/ws/api"
TEST_URL = "https://test-cabinet.tax.gov.ua/ws/api"
CONTENT_TYPE = "application/octet-stream"

# keys of the X/Z answer of the DPS -> keys of the platform contract
REPORT_KEYS = {
    "SellCash": "sell_cash",
    "SellCard": "sell_card",
    "ReturnCash": "return_cash",
    "ReturnCard": "return_card",
    "ServiceIn": "service_in",
    "ServiceOut": "service_out",
    "ReceiptsCount": "receipts_count",
    "ReturnsCount": "returns_count",
}
CACHE_PREFIX = "hivefirm_dps_prro"


def load_kep_key(kep_setting) -> ProviderKey:
    """The KEP key of a Reporting Setting. The adapter is given by the reporting subsystem (it reads the key of the submission
    setting); tests replace it."""
    raise NotImplementedError(_("Читання ключа КЕП із налаштування подання не підключено"))


class DpsDevice(BaseFiscalDevice):
    name = "dps_prro"

    def __init__(self, config: dict, transport, signature=None):
        super().__init__(config, transport)
        self.signature = signature or get_signature_provider()

    def __repr__(self):
        return f"<DpsDevice {self.config.get('fiscal_number')}>"

    # --- transport -------------------------------------------------------------------------------------------------

    @property
    def base_url(self) -> str:
        return (self.config.get("api_url") or "").rstrip("/") or (TEST_URL if self.config.get("test_mode") else DEFAULT_URL)

    @property
    def fiscal_number(self):
        return self.config.get("fiscal_number")

    def _key(self) -> ProviderKey:
        return load_kep_key(self.config.get("kep_setting"))

    def _post(self, path, payload: dict, offline_ok=False) -> dict:
        """Signs the payload, posts it and returns the verified JSON of the answer."""
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        try:
            signed = self.signature.sign(self._key(), body)
        except SignatureError as exc:
            raise FiscalError(self._scrub(_("Не вдалося підписати запит КЕП: {0}").format(exc))) from None
        url = f"{self.base_url}{path}"
        log_call(self.name, "post", url=url, body=self._scrub(payload))
        return self._open_answer(self._request(url, signed, offline_ok))

    def _request(self, url, signed: bytes, offline_ok):
        try:
            response = self.transport.request("POST", url, headers={"Content-Type": CONTENT_TYPE}, data=signed, timeout=15)
        except TransportDown as exc:
            if offline_ok:
                raise FiscalOffline(_("Немає зв'язку з сервером ПРРО")) from exc
            raise FiscalError(_("Немає зв'язку з сервером ПРРО")) from exc
        return response

    def _open_answer(self, response) -> dict:
        raw = _answer_bytes(response)
        if response.status >= 400 and not raw:
            raise FiscalError(self._scrub(self._error_text(response)))
        try:
            data, _signer = self.signature.verify(raw)  # noqa: RUF059
            answer = json.loads(data)
        except (SignatureError, ValueError, TypeError):
            raise FiscalError(_("Відповідь ДПС має недійсний підпис")) from None
        if not isinstance(answer, dict):
            raise FiscalError(_("Відповідь ДПС має недійсний підпис"))
        error = answer.get("Error")
        if error:
            message = error.get("Message") if isinstance(error, dict) else str(error)
            raise FiscalError(self._scrub(message or _("Помилка ПРРО ДПС")))
        return answer

    # --- local numbers ---------------------------------------------------------------------------------------------

    def _counter_key(self) -> str:
        return f"{CACHE_PREFIX}:{self.fiscal_number}:local_number"

    def _reset_local_number(self):
        frappe.cache().set_value(self._counter_key(), 0)

    def next_local_number(self) -> int:
        """Sequential number of a document on the device: 1, 2, ... within the shift."""
        number = int(frappe.cache().get_value(self._counter_key()) or 0) + 1
        frappe.cache().set_value(self._counter_key(), number)
        return number

    def _local_number_of(self, receipt_id) -> int:
        """The number given to a receipt; a repeated send of the same receipt keeps it, so it is not a duplicate."""
        key = f"{CACHE_PREFIX}:{self.fiscal_number}:receipt:{receipt_id}"
        number = frappe.cache().get_value(key)
        if not number:
            number = self.next_local_number()
            frappe.cache().set_value(key, number)
        return int(number)

    # --- commands --------------------------------------------------------------------------------------------------

    def ping(self) -> dict:
        answer = self._post("/fs/cmd", {"Command": "Ping"})
        return {"fiscal_number": answer.get("FiscalNumber"), "serial_number": answer.get("SerialNumber")}

    def open_shift(self) -> dict:
        answer = self._post("/fs/cmd", {"Command": "OpenShift", "FiscalNumber": self.fiscal_number})
        self._reset_local_number()
        return {"shift_id": answer.get("ShiftId"), "opened_at": answer.get("OpenedAt")}

    def _document(self, doc_type, receipt) -> dict:
        payments = receipt.get("payments") or {}
        pay = [{"Type": kind_name, "Sum": int(payments[kind])} for kind, kind_name in ((CASH, "Cash"), (CARD, "Card")) if payments.get(kind)]
        rows = [
            {
                "Code": row.get("code"),
                "Name": row.get("name"),
                "Qty": row.get("quantity"),
                "Price": row.get("price"),
                "TaxGroup": row.get("vat_group"),
            }
            for row in receipt.get("goods") or []
        ]
        document = {
            "DocType": doc_type,
            "FiscalNumber": self.fiscal_number,
            "LocalNumber": self._local_number_of(receipt.get("id")),
            "Id": receipt.get("id"),
            "CreatedAt": receipt.get("created_at"),
            "Rows": rows,
            "Pay": pay,
            "Total": receipt.get("total"),
        }
        if doc_type == "Return":
            document["RelatedId"] = receipt.get("related_id")
        return document

    @staticmethod
    def _receipt_result(answer) -> dict:
        return {"fiscal_code": answer.get("FiscalCode"), "fiscal_datetime": answer.get("FiscalDate"), "qr": answer.get("Qr")}

    def sell(self, receipt: dict) -> dict:
        return self._receipt_result(self._post("/fs/doc", self._document("Sale", receipt), offline_ok=True))

    def refund(self, receipt: dict) -> dict:
        return self._receipt_result(self._post("/fs/doc", self._document("Return", receipt), offline_ok=True))

    def _service(self, doc_type, amount) -> dict:
        answer = self._post("/fs/doc", {"DocType": doc_type, "FiscalNumber": self.fiscal_number, "Sum": int(amount)})
        return {"fiscal_code": answer.get("FiscalCode")}

    def service_in(self, amount: int) -> dict:
        return self._service("ServiceIn", amount)

    def service_out(self, amount: int) -> dict:
        return self._service("ServiceOut", amount)

    @staticmethod
    def _report(answer) -> dict:
        return {key: int(answer.get(dps_key) or 0) for dps_key, key in REPORT_KEYS.items()}

    def x_report(self) -> dict:
        return self._report(self._post("/fs/cmd", {"Command": "XReport", "FiscalNumber": self.fiscal_number}))

    def close_shift(self) -> dict:
        answer = self._post("/fs/cmd", {"Command": "CloseShift", "FiscalNumber": self.fiscal_number})
        result = self._report(answer)
        result["z_report_no"] = None if answer.get("ZNumber") is None else str(answer["ZNumber"])
        return result


def _answer_bytes(response) -> bytes:
    """The signed answer as bytes: the stub and the transport give it as text of the body."""
    text = response.text or ""
    return text.encode("utf-8") if isinstance(text, str) else bytes(text)
