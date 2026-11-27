# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The REST API of the Electronic Cabinet of ДПС for reports, applications and the registration of tax invoices.

Single source of truth: docs/звітність/подання-звітності.md; the API: https://cabinet.tax.gov.ua/help/api.html
(«Подання звітності, заяв, запитів та реєстрація податкових і акцизних накладних»).

- `POST {base}/report` — a list of `{contentBase64, fname}`: the XML signed and encrypted in the transport container of
  ДПС (наказ ДПА № 499), the file name by наказ Міндоходів № 729; the answer `ReturnReport` (`id`, `status`, `message`,
  `kvt1Base64` / `kvt1Fname`, `kvtList`);
- `POST {base}/kvt_by_id` — `{encryptedId}`: the receipts of a sent document, `kvtList` of `ReturnKvt` (`numKvt`,
  `finalKvt`, `status` −1 error / 0 not determined / 1 accepted, `kvtBase64`, `kvtFname`).

The API has no separate authorization: the signed container names the sender. The receipts come signed (and encrypted
for the key of the sender): `sign_service.unwrap` opens them. A timeout is never resent automatically: the document may
already be accepted (the caller asks for the receipts by `id`).
"""

import base64

import frappe
from frappe import _

BASE_URL = "https://cabinet.tax.gov.ua/cabinet/public/api/exchange"
TIMEOUT_SECONDS = 60
# ReturnReport.status
STATUS_OK = "OK"
STATUS_TEXT = {
    "ERROR": "Помилка обробки",
    "ERROR_DECRYPT": "ДПС не розшифрувала документ: перевірте сертифікат ДПС для шифрування",
    "ERROR_STRUCT_REPORT": "Помилка структури звіту",
    "ERROR_LINKED_DOCS": "Помилка пов'язаних документів (додатків)",
    "ERROR_DB": "Помилка бази даних ДПС",
    "ERROR_SERTIF_ORG": "Сертифікат не належить організації",
    "ERROR_SERTIF": "Помилка сертифіката підписувача",
    "ERROR_XSD": "Документ не відповідає схемі XSD",
    "NOT_KVT": "Квитанцій ще немає",
}
# ReturnKvt.status
KVT_ERROR, KVT_UNKNOWN, KVT_ACCEPTED = -1, 0, 1


class CabinetError(frappe.ValidationError):
    """The cabinet refused or the call failed with a known outcome (nothing was accepted)."""


class CabinetTimeout(CabinetError):
    """The outcome is unknown: the document may be accepted. Never resend automatically."""


def _b64(data) -> str:
    return base64.b64encode(bytes(data)).decode("ascii")


def base_url(setting=None) -> str:
    """The production address; a test address of the setting (`api_url`, a .gov.ua https host) replaces it."""
    url = (setting.get("api_url") if setting is not None else None) or frappe.conf.get("hivefirm_dps_cabinet_url") or BASE_URL
    return url.rstrip("/")


def _post(url, payload, timeout=TIMEOUT_SECONDS):
    import requests

    try:
        response = requests.post(url, json=payload, timeout=timeout, headers={"Accept": "application/json"})
    except requests.Timeout:
        raise CabinetTimeout(_("Електронний кабінет ДПС не відповів вчасно; стан невідомий, оновіть квитанції")) from None
    except requests.RequestException as exc:
        raise CabinetError(_("Немає зв'язку з Електронним кабінетом ДПС: {0}").format(type(exc).__name__)) from None
    if response.status_code in (401, 403):
        raise CabinetError(_("Електронний кабінет ДПС відмовив у доступі (код {0})").format(response.status_code))
    if response.status_code >= 400:
        raise CabinetError(_("Електронний кабінет ДПС відповів кодом {0}").format(response.status_code))
    try:
        return response.json()
    except ValueError:
        raise CabinetError(_("Електронний кабінет ДПС повернув не JSON")) from None


def _report(data) -> dict:
    # an array in, an array out (one ReturnReport per file) or a single object
    if isinstance(data, list):
        data = data[0] if data else {}
    return data or {}


def status_text(status, message=None) -> str:
    text = _(STATUS_TEXT.get(status, status or ""))
    return f"{text}: {message}" if message and message != text else (text or message or "")


def receipt(kvt) -> dict:
    """A ReturnKvt as a dict: number, final, status, file_name, content (bytes of the signed receipt)."""
    return {
        "number": int(kvt.get("numKvt") or 0),
        "final": bool(kvt.get("finalKvt")),
        "status": int(kvt.get("status") if kvt.get("status") is not None else KVT_UNKNOWN),
        "file_name": kvt.get("kvtFname") or "",
        "content": base64.b64decode(kvt["kvtBase64"]) if kvt.get("kvtBase64") else b"",
    }


def send_report(container: bytes, file_name: str, setting=None, appendices=()) -> dict:
    """One POST of a signed and encrypted document (with the containers of its appendices: [(container, file name)] —
    a package goes in one request). {id, status, message, receipts} of the main file; raises CabinetError on a refusal of
    any file."""
    files = [{"contentBase64": _b64(container), "fname": file_name}]
    files += [{"contentBase64": _b64(data), "fname": name} for data, name in appendices]
    answer = _post(f"{base_url(setting)}/report", files)
    if isinstance(answer, list):
        for item in answer[1:]:
            if (item or {}).get("status") not in (None, STATUS_OK):
                raise CabinetError(status_text(item.get("status"), item.get("message")))
    data = _report(answer)
    status = data.get("status") or ""
    receipts = [receipt(kvt) for kvt in data.get("kvtList") or []]
    if data.get("kvt1Base64"):
        receipts.insert(0, receipt({"numKvt": 1, "status": KVT_ACCEPTED if status == STATUS_OK else KVT_ERROR,
                                    "kvtBase64": data["kvt1Base64"], "kvtFname": data.get("kvt1Fname")}))
    if status != STATUS_OK:
        raise CabinetError(status_text(status, data.get("message")) or _("ДПС не прийняла документ"))
    if not data.get("id"):
        raise CabinetError(_("ДПС не повернула ідентифікатор документа"))
    return {"id": str(data["id"]), "status": status, "message": data.get("message") or "", "receipts": receipts}


def receipts(document_id, setting=None) -> dict:
    """{status, message, receipts} of a sent document; NOT_KVT — no receipts yet."""
    data = _report(_post(f"{base_url(setting)}/kvt_by_id", {"encryptedId": str(document_id)}))
    return {
        "status": data.get("status") or "",
        "message": data.get("message") or "",
        "receipts": [receipt(kvt) for kvt in data.get("kvtList") or []],
    }
