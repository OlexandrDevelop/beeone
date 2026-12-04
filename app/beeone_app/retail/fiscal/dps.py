# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider of the DPS software cash register, PRRO (ROZ-035): FiscalDevice over the API of the DPS fiscal server.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (ПРРО ДПС), docs/роздріб/перерахування.md. The protocol is
the official «Опис АРІ фіскального сервера контролюючого органу» (v.08.08.2025):

- `POST <url>/doc` — an XML document (CHECK, ZREP; windows-1251) signed with the KEP; the answer is a TICKET signed by the
  server with the fiscal number or ERRORCODE / ERRORTEXT;
- `POST <url>/cmd` — a JSON command (TransactionsRegistrarState, LastShiftTotals, DocumentInfoByLocalNum), signed;
- the signature is ДСТУ 4145, CAdES-E-T attached (the data inside, the signer certificate, the signature time stamp),
  given by `DstuServerSignature` of the signing service;
- there is no test server: the test mode puts <TESTING>true</TESTING> into every document.

The key and its password live only for one call: they are never stored, logged or shown in `repr`. The offline session
of the API (OfflineBegin / OfflineEnd, `/pck`) is not implemented: when the server is not reachable a receipt raises
`FiscalOffline` and the cash module keeps it.
"""

import json
import uuid

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from frappe.beeone.providers import log_call
from frappe.beeone.providers.fiscal import CARD, CASH, FiscalError, FiscalOffline
from frappe.beeone.providers.signature import ProviderKey, SignatureError
from beeone_app.retail.fiscal import dps_xml
from beeone_app.retail.fiscal.base import BaseFiscalDevice
from beeone_app.retail.fiscal.http import TransportDown

DEFAULT_URL = "https://fs.tax.gov.ua:8643/fs"
SIGNED_TYPE = "application/octet-stream"
SIGNATURE_LEVEL = "CAdES-T"  # the signature time stamp is required for the online documents
TIMEOUT = 15
# HTTP codes of a server that is down (503 is «Сервер недоступний» of the API; 502/504 are the proxy in front of it)
DOWN_STATUSES = (502, 503, 504)
NO_CONTENT = 204
# ErrorCode of the API: «Некоректний локальний номер чека»
LOCAL_NUMBER_INVALID = 7
CACHE_PREFIX = "beeone_dps_prro"
HEADER_TTL = 12 * 3600
# the page of a receipt in the cabinet of the taxpayer (not part of the API description; to be checked)
CHECK_URL = "https://cabinet.tax.gov.ua/cashregs/check?fn={registrar}&id={fiscal}&date={date}&time={time}&sm={sum}"

OFFLINE_MESSAGE = "Немає зв'язку з сервером ПРРО"
# CheckDocumentSubType names of DocumentInfoByLocalNum
SUB_TYPE_NAMES = {dps_xml.CHECK_GOODS: "CheckGoods", dps_xml.CHECK_RETURN: "CheckReturn"}


def load_kep_key(kep_setting) -> ProviderKey:
    """The KEP key of a Reporting Setting (the key container, its password and the certificates); tests replace it."""
    if not kep_setting:
        raise FiscalError(_("Для ПРРО не вказано ключ КЕП"))
    from beeone_app.tax_reporting.integrations.sign_service import kep_key

    try:
        return kep_key(kep_setting)
    except SignatureError as exc:
        raise FiscalError(_("Не вдалося прочитати ключ КЕП: {0}").format(exc)) from None


def default_signature():
    from beeone_app.tax_reporting.integrations.sign_service import DstuServerSignature

    return DstuServerSignature()


class DpsTicketError(FiscalError):
    """The server refused a document: `code` is the ErrorCode of the TICKET."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class DpsDevice(BaseFiscalDevice):
    name = "dps_prro"

    def __init__(self, config: dict, transport, signature=None):
        super().__init__(config, transport)
        self.signature = signature or default_signature()

    def __repr__(self):
        return f"<DpsDevice {self.config.get('fiscal_number')}>"

    # --- transport -------------------------------------------------------------------------------------------------

    @property
    def base_url(self) -> str:
        return (self.config.get("api_url") or "").rstrip("/") or DEFAULT_URL

    @property
    def fiscal_number(self):
        return self.config.get("fiscal_number")

    @property
    def testing(self) -> bool:
        return bool(self.config.get("test_mode"))

    def _key(self) -> ProviderKey:
        return load_kep_key(self.config.get("kep_setting"))

    def _sign(self, data: bytes) -> bytes:
        try:
            return self.signature.sign(self._key(), data, SIGNATURE_LEVEL)
        except SignatureError as exc:
            raise FiscalError(self._scrub(_("Не вдалося підписати запит КЕП: {0}").format(exc))) from None

    def _request(self, path, body: bytes, offline_ok):
        url = f"{self.base_url}{path}"
        try:
            response = self.transport.request("POST", url, headers={"Content-Type": SIGNED_TYPE}, data=body, timeout=TIMEOUT)
        except TransportDown as exc:
            if offline_ok:
                raise FiscalOffline(_(OFFLINE_MESSAGE)) from exc
            raise FiscalError(_(OFFLINE_MESSAGE)) from exc
        if response.status in DOWN_STATUSES:
            raise (FiscalOffline if offline_ok else FiscalError)(_(OFFLINE_MESSAGE))
        if response.status >= 400:
            raise FiscalError(self._scrub(self._error_text(response)))
        return response

    @staticmethod
    def _error_text(response) -> str:
        """The server gives «Код помилки: <код> <назва>\\r\\n<опис>» as text."""
        body = response.json or {}
        message = body.get("ErrorMessage") or body.get("message") or _answer_bytes(response).decode("utf-8", "replace").strip()
        return message or _("Помилка сервера ПРРО: HTTP {0}").format(response.status)

    def _command(self, command, offline_ok=False, **params) -> dict:
        """A JSON command signed with the KEP; the answer is JSON ({} for «204 No Content»)."""
        payload = {"Command": command, "UID": str(uuid.uuid4()), **params}
        log_call(self.name, "cmd", url=f"{self.base_url}/cmd", body=self._scrub(payload))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        response = self._request("/cmd", self._sign(body), offline_ok)
        if response.status == NO_CONTENT:
            return {}
        answer = response.json
        if answer is None:
            try:
                answer = json.loads(_answer_bytes(response) or b"{}")
            except ValueError:
                raise FiscalError(_("Сервер ПРРО дав відповідь не у форматі JSON")) from None
        if not isinstance(answer, dict):
            raise FiscalError(_("Сервер ПРРО дав відповідь не у форматі JSON"))
        if answer.get("ErrorCode"):
            raise FiscalError(self._scrub(answer.get("ErrorMessage") or _("Помилка ПРРО ДПС: код {0}").format(answer["ErrorCode"])))
        return answer

    def _send(self, xml: bytes, offline_ok=False) -> dict:
        """Signs the XML document, sends it to /doc and returns the parsed TICKET; ERRORCODE raises DpsTicketError."""
        log_call(self.name, "doc", url=f"{self.base_url}/doc", size=len(xml))
        response = self._request("/doc", self._sign(xml), offline_ok)
        try:
            data, _signer = self.signature.verify(_answer_bytes(response))  # noqa: RUF059
            ticket = dps_xml.parse_ticket(data)
        except (SignatureError, ValueError, TypeError, SyntaxError):
            raise FiscalError(_("Квитанція ДПС має недійсний підпис")) from None
        if ticket["error_code"]:
            raise DpsTicketError(self._scrub(ticket["error_text"] or _("Помилка ПРРО ДПС: код {0}").format(ticket["error_code"])), ticket["error_code"])
        if not ticket["fiscal_number"]:
            raise FiscalError(_("Квитанція ДПС не містить фіскального номера"))
        self._keep_offline_session(ticket)
        return ticket

    # --- state of the registrar: seller data and the local numbers ------------------------------------------------

    def _cache_key(self, name) -> str:
        return f"{CACHE_PREFIX}:{self.fiscal_number}:{name}"

    def _state(self, offline_ok=False) -> dict:
        """TransactionsRegistrarState with the tax object: keeps the head of the documents and the next local number."""
        answer = self._command("TransactionsRegistrarState", offline_ok, NumFiscal=_number(self.fiscal_number), IncludeTaxObject=True)
        if not answer:
            raise FiscalError(_("ПРРО {0} не знайдено на фіскальному сервері").format(self.fiscal_number))
        header = self._header_of(answer)
        frappe.cache().set_value(self._cache_key("header"), header, expires_in_sec=HEADER_TTL)
        if answer.get("NextLocalNum"):
            frappe.cache().set_value(self._cache_key("local_number"), int(answer["NextLocalNum"]))
        return answer

    def _header_of(self, state) -> dict:
        tax_object = state.get("TaxObject") or {}
        if not tax_object.get("Tin"):
            raise FiscalError(_("Фіскальний сервер не дав даних господарської одиниці ПРРО {0}").format(self.fiscal_number))
        local = self.config.get("serial_number")
        for registrar in tax_object.get("TransactionsRegistrars") or []:
            if str(registrar.get("NumFiscal")) == str(self.fiscal_number) and registrar.get("NumLocal"):
                local = registrar["NumLocal"]
        if not local:
            raise FiscalError(_("Невідомий локальний номер ПРРО {0}").format(self.fiscal_number))
        return {
            "TIN": tax_object.get("Tin"),
            "IPN": tax_object.get("Ipn") or None,
            "ORGNM": tax_object.get("OrgName"),
            "POINTNM": tax_object.get("Name"),
            "POINTADDR": tax_object.get("Address") or None,
            "CASHDESKNUM": int(local),
            "CASHREGISTERNUM": _number(self.fiscal_number),
            "CASHIER": state.get("Name") or None,
        }

    def _header(self, offline_ok=False) -> dict:
        header = frappe.cache().get_value(self._cache_key("header"))
        if not header:
            self._state(offline_ok)
            header = frappe.cache().get_value(self._cache_key("header"))
        return header

    def next_local_number(self, offline_ok=False) -> int:
        """The local number of the next document: continuous on the registrar for every class (checks, Z reports)."""
        number = frappe.cache().get_value(self._cache_key("local_number"))
        if not number:
            self._state(offline_ok)
            number = frappe.cache().get_value(self._cache_key("local_number")) or 1
        frappe.cache().set_value(self._cache_key("local_number"), int(number) + 1)
        return int(number)

    def _receipt_key(self, receipt_id) -> str:
        return self._cache_key(f"receipt:{receipt_id}")

    def _keep_offline_session(self, ticket):
        """The offline session and its secret number of the answer to «Відкриття зміни», for the offline mode."""
        if ticket.get("offline_session_id"):
            frappe.cache().set_value(
                self._cache_key("offline_session"), {"id": ticket["offline_session_id"], "seed": ticket.get("offline_seed")}
            )

    # --- documents -------------------------------------------------------------------------------------------------

    def _register(self, build, receipt_id=None, offline_ok=False, moment=None, **head) -> dict:
        """Builds the document with the next local number and sends it. A refused local number (another device used
        the registrar) reloads the state of the registrar and the document goes once more with the new number."""
        moment = moment or now_datetime()
        for attempt in (1, 2):
            header = self._header(offline_ok)
            number = self.next_local_number(offline_ok)
            if receipt_id:
                frappe.cache().set_value(self._receipt_key(receipt_id), number)
            uid = str(receipt_id or uuid.uuid4())
            values = dps_xml.head_values(header, number, moment, uid, self.testing, **head)
            try:
                return self._send(build(values), offline_ok)
            except DpsTicketError as exc:
                if exc.code != LOCAL_NUMBER_INVALID or attempt == 2:
                    raise
                frappe.cache().delete_value(self._cache_key("local_number"))
                self._state(offline_ok)
        raise FiscalError(_("Помилка ПРРО ДПС"))  # not reached

    def _registered(self, receipt_id, sub_type, offline_ok) -> dict | None:
        """A receipt sent before (its answer lost): the document of its local number on the server, if registered."""
        number = frappe.cache().get_value(self._receipt_key(receipt_id)) if receipt_id else None
        if not number:
            return None
        answer = self._command("DocumentInfoByLocalNum", offline_ok, NumFiscal=_number(self.fiscal_number), NumLocal=int(number))
        if not answer.get("NumFiscal") or answer.get("Revoked") in (True, "true"):
            return None
        if answer.get("DocClass") not in (None, "Check") or answer.get("CheckDocSubType") not in (None, sub_type):
            return None  # the number went to another document
        return {"fiscal_number": str(answer["NumFiscal"]), "datetime": None}

    def _receipt(self, receipt: dict, sub_type: int) -> dict:
        receipt_id = receipt.get("id")
        moment = get_datetime(receipt["created_at"]).replace(tzinfo=None) if receipt.get("created_at") else now_datetime()
        ticket = self._registered(receipt_id, SUB_TYPE_NAMES[sub_type], offline_ok=True)
        if ticket is None:
            head = {"ORDERRETNUM": str(receipt["related_id"])} if sub_type == dps_xml.CHECK_RETURN else {}
            ticket = self._register(
                lambda values: dps_xml.receipt_check(values, sub_type, receipt), receipt_id, offline_ok=True, moment=moment, **head
            )
        when = ticket["datetime"] or moment
        return {
            "fiscal_code": ticket["fiscal_number"],
            "fiscal_datetime": when.isoformat(),
            "qr": CHECK_URL.format(
                registrar=self.fiscal_number, fiscal=ticket["fiscal_number"], date=when.strftime("%Y%m%d"),
                time=when.strftime("%H:%M:%S"), sum=dps_xml.money(receipt.get("total")),
            ),
        }

    # --- contract --------------------------------------------------------------------------------------------------

    def ping(self) -> dict:
        state = self._state(offline_ok=True)
        header = self._header_of(state)
        return {"fiscal_number": self.fiscal_number, "serial_number": str(header["CASHDESKNUM"])}

    def open_shift(self) -> dict:
        self._state()
        ticket = self._register(lambda values: dps_xml.service_check(values, dps_xml.OPEN_SHIFT))
        try:
            self._state()  # the cashier of the shift for the next documents
        except (FiscalError, FiscalOffline):
            pass
        when = ticket["datetime"] or now_datetime()
        return {"shift_id": ticket["fiscal_number"], "opened_at": when.isoformat(sep=" ")}

    def sell(self, receipt: dict) -> dict:
        return self._receipt(receipt, dps_xml.CHECK_GOODS)

    def refund(self, receipt: dict) -> dict:
        if not receipt.get("related_id"):
            raise FiscalError(_("Для видаткового чека потрібен фіскальний номер чека продажу"))
        return self._receipt(receipt, dps_xml.CHECK_RETURN)

    def _service(self, sub_type, amount) -> dict:
        ticket = self._register(lambda values: dps_xml.cash_check(values, sub_type, int(amount)))
        return {"fiscal_code": ticket["fiscal_number"]}

    def service_in(self, amount: int) -> dict:
        return self._service(dps_xml.SERVICE_DEPOSIT, amount)

    def service_out(self, amount: int) -> dict:
        return self._service(dps_xml.SERVICE_ISSUE, amount)

    def _totals(self) -> dict:
        answer = self._command("LastShiftTotals", NumFiscal=_number(self.fiscal_number))
        if not answer or str(answer.get("ShiftState")) != "1":
            raise FiscalError(_("Зміну ПРРО не відкрито"))
        return answer

    def x_report(self) -> dict:
        return report_keys(self._totals().get("Totals"))

    def close_shift(self) -> dict:
        """Z report of the totals of the server, then «Закриття зміни». A Z report registered by an earlier attempt
        (the closing failed after it) is not sent again."""
        answer = self._totals()
        totals = answer.get("Totals")
        z_number = answer.get("ZRepFiscalNum") if answer.get("ZRepPresent") in (True, "true") else None
        if not z_number:
            z_number = self._register(lambda values: dps_xml.z_report(values, totals))["fiscal_number"]
        self._register(lambda values: dps_xml.service_check(values, dps_xml.CLOSE_SHIFT))
        result = report_keys(totals)
        result["z_report_no"] = str(z_number)
        return result


def report_keys(totals) -> dict:
    """ShiftTotals of the server (hryvnias) -> the Z keys of the contract (kopecks): cash is the pay form 0."""
    totals = totals or {}
    result = {}
    for prefix, block in (("sell", totals.get("Real")), ("return", totals.get("Ret"))):
        cash = card = 0
        for pay in (block or {}).get("PayForm") or []:
            amount = dps_xml.to_kopecks(pay.get("Sum"))
            if int(pay.get("PayFormCode") or 0) == dps_xml.PAY_CASH:
                cash += amount
            else:
                card += amount
        result[f"{prefix}_{CASH}"] = cash
        result[f"{prefix}_{CARD}"] = card
    result["service_in"] = dps_xml.to_kopecks(totals.get("ServiceInput"))
    result["service_out"] = dps_xml.to_kopecks(totals.get("ServiceOutput"))
    result["receipts_count"] = int((totals.get("Real") or {}).get("OrdersCount") or 0)
    result["returns_count"] = int((totals.get("Ret") or {}).get("OrdersCount") or 0)
    return result


def _number(value):
    """The fiscal number of the registrar as a JSON number, as in the examples of the API."""
    text = str(value or "").strip()
    return int(text) if text.isdigit() else text


def _answer_bytes(response) -> bytes:
    """The body as bytes: `content` of the transport, else the text (a stub gives only the text)."""
    content = getattr(response, "content", None)
    if isinstance(content, (bytes, bytearray)) and content:
        return bytes(content)
    text = response.text or ""
    return text.encode("utf-8") if isinstance(text, str) else bytes(text)
