# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""MG client tasks, never HTTP calls from the server. See the MG contract in docs.

Money/quantity at the FiscalDevice boundary are kopecks/thousandths. The wire
uses hryvnias/units. Task checksums belong to HiveFirm, not to the MG protocol.
"""

import copy
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalError

from beeone_app.retail.fiscal.base import BaseFiscalDevice

INVALID = "Некоректна відповідь апарата MG"
PAPER = "Вставте папір — чек допечатається"
TAX_MISSING = "Ставку ПДВ {0} не запрограмовано в апараті"
ERRORS = {
    "x25": "Немає паперу в апараті: вставте папір і повторіть",
    "x8A": "Немає паперу в апараті: вставте папір і повторіть",
    "x8B": "Немає паперу в апараті: вставте папір і повторіть",
    "xD3": "Зміна апарата перевищила 24 години: закрийте зміну",
}


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def checksum(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _signature(value):
    # A File is editable by document writers. An HMAC prevents replacing a task
    # or result attachment with client-created JSON. No server secret is exposed.
    return hmac.new(
        frappe.local.conf.encryption_key.encode(),
        canonical(value).encode(),
        hashlib.sha256,
    ).hexdigest()


def read_record(doc, filename):
    names = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": doc.doctype,
            "attached_to_name": doc.name,
            "file_name": filename,
            "is_private": 1,
        },
        pluck="name",
    )
    if not names:
        return None
    if len(names) != 1:
        raise FiscalError(_(INVALID))
    try:
        envelope = json.loads(frappe.get_doc("File", names[0]).get_content())
        value = envelope["value"]
        if not hmac.compare_digest(envelope["signature"], _signature(value)):
            raise ValueError
        return value
    except (ValueError, KeyError, TypeError) as exc:
        raise FiscalError(_(INVALID)) from exc


def write_record(doc, filename, value):
    frappe.get_doc(
        {
            "doctype": "File",
            "file_name": filename,
            "is_private": 1,
            "attached_to_doctype": doc.doctype,
            "attached_to_name": doc.name,
            "content": canonical({"value": value, "signature": _signature(value)}),
        }
    ).insert(ignore_permissions=True)


def number(value, places=2):
    try:
        if isinstance(value, bool):
            raise TypeError
        result = Decimal(str(value)).quantize(
            Decimal(10) ** -places, rounding=ROUND_HALF_UP
        )
        if not result.is_finite():
            raise ValueError
        return float(result)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise FiscalError(_(INVALID)) from exc


@dataclass(frozen=True)
class ClientTask:
    """Deliberately not a dict: callers must distinguish a task from a result."""

    operation: str
    method: str
    path: str
    body: dict | None = None

    def as_dict(self):
        return {
            "type": "client_task",
            "provider": "mg_helpmicro",
            "operation": self.operation,
            "method": self.method,
            "path": self.path,
            "body": copy.deepcopy(self.body),
        }


def tax_number(group, tax):
    if group == "Г":
        return (
            0  # manufacturer: tax=0 means no tax, distinct from the programmed 0% rate
        )
    rate = {"А": 20, "Б": 7, "В": 0}.get(group)
    matches = [
        row
        for row in tax
        if number(row.get("Prc")) == rate and not number(row.get("Extra", 0))
    ]
    if rate is None or len(matches) != 1:
        raise FiscalError(_(TAX_MISSING).format(rate if rate is not None else group))
    no = matches[0].get("Id", matches[0].get("id"))
    if not isinstance(no, int) or isinstance(no, bool) or no <= 0:
        raise FiscalError(_(TAX_MISSING).format(rate))
    return no


def card_number(pay):
    matches = [
        row
        for row in pay
        if str(row.get("Name", "")).strip().casefold() in ("картка", "безготівкова")
        and int(row.get("Param", 0)) & 1
    ]
    if len(matches) != 1 or not isinstance(matches[0].get("id"), int):
        raise FiscalError(_("Вид оплати «Картка» не запрограмовано в апараті"))
    return matches[0]["id"]


def receipt_json(receipt, kind="F"):
    rows = [
        {"C": {"cm": f"HiveFirm: {receipt.get('document_number') or receipt['id']}"}},
        {"C": {"cm": f"Касир: {receipt.get('cashier') or ''}"}},
    ]
    for item in receipt["goods"]:
        barcode = str(item.get("barcode") or "")
        code = barcode if re.fullmatch(r"[0-9]{1,13}", barcode) else str(item["code"])
        if not re.fullmatch(r"[0-9]{1,13}", code):
            raise FiscalError(
                _("Код номенклатури для MG має містити не більше 13 цифр")
            )
        rows.append(
            {
                "S": {
                    "code": int(code),
                    "name": item["name"],
                    "qty": number(Decimal(str(item["quantity"])) / 1000, 3),
                    "price": number(Decimal(str(item["price"])) / 100),
                    "tax": tax_number(item["vat_group"], receipt.get("Tax", [])),
                }
            }
        )
        if item.get("discount"):
            rows.append({"D": {"sum": -number(Decimal(str(item["discount"])) / 100)}})
    payments = receipt.get("payment_rows") or [
        {"payment_kind": kind, "amount_minor": amount}
        for kind, amount in receipt["payments"].items()
        if amount
    ]
    for payment in payments:
        row = {"sum": number(Decimal(str(payment["amount_minor"])) / 100)}
        if payment["payment_kind"] == "card":
            row["no"] = card_number(receipt.get("Pay", []))
            if payment.get("rrn"):
                row["rrn"] = payment["rrn"]
            if payment.get("card_mask"):
                row["card"] = payment["card_mask"]
        elif payment["payment_kind"] != "cash":
            raise FiscalError(_("MG підтримує лише готівку та картку"))
        rows.append({"P": row})
    return {kind: rows}


class MGDevice(BaseFiscalDevice):
    name = "mg_helpmicro"

    def sell(self, receipt):
        return ClientTask("sell", "POST", "/cgi/chk", receipt_json(receipt))

    def refund(self, receipt):
        return ClientTask("refund", "POST", "/cgi/chk", receipt_json(receipt, "R"))

    def service_in(self, amount):
        return ClientTask(
            "service_in",
            "POST",
            "/cgi/chk",
            {"IO": [{"IO": {"sum": number(Decimal(str(amount)) / 100)}}]},
        )

    def service_out(self, amount):
        return ClientTask(
            "service_out",
            "POST",
            "/cgi/chk",
            {"IO": [{"IO": {"sum": -number(Decimal(str(amount)) / 100)}}]},
        )

    def copy_receipt(self):
        return ClientTask("copy", "POST", "/cgi/chk", {"L": []})

    def ping(self):
        return ClientTask("status", "GET", "/cgi/state")

    def open_shift(self):
        return ClientTask("open_shift", "GET", "/cgi/state")

    def x_report(self):
        return ClientTask("x_report", "GET", "/cgi/proc/printreport?1")

    def close_shift(self):
        return ClientTask("close_shift", "GET", "/cgi/proc/printreport?0")


def error_message(error):
    if isinstance(error, list):
        return "; ".join(error_message(e) for e in error)
    text = str(error.get("e", error) if isinstance(error, dict) else error)
    if text in ERRORS:
        return _(ERRORS[text])
    lowered = text.casefold()
    if "крыш" in lowered or "криш" in lowered or "cover" in lowered:
        return _("Закрийте кришку апарата і повторіть")
    if "бумаг" in lowered or "папір" in lowered or "paper" in lowered:
        return _(ERRORS["x25"])
    return _("Помилка апарата MG: {0}").format(text)


def parse_result(task, response):
    try:
        return _parse_result(task, response)
    except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
        raise FiscalError(_(INVALID)) from exc


def _parse_result(task, response):
    """Validate the agent envelope and the MG tape object, not just HTTP success.

    Returned D rows differ from submitted D rows (sum/tax/subt); validate actual
    totals separately. The comment binds the tape object to the HiveFirm receipt.
    """
    if (
        not isinstance(response, dict)
        or response.get("checksum") != task["checksum"]
        or response.get("task_id") != task["task_id"]
    ):
        raise FiscalError(_(INVALID))
    body = response.get("body")
    if not isinstance(body, dict):
        raise FiscalError(_(INVALID))
    if body.get("err"):
        raise FiscalError(error_message(body["err"]))
    if (
        response.get("http_status") != 200
        or response.get("fiscal_number") != task["fiscal_number"]
    ):
        raise FiscalError(_(INVALID))
    kind = next(iter(task["body"]))
    rows = body.get(kind)
    if (
        not isinstance(rows, list)
        or not rows
        or not all(
            isinstance(r, dict)
            and len(r) == 1
            and isinstance(next(iter(r.values())), dict)
            for r in rows
        )
    ):
        raise FiscalError(_(INVALID))
    if any(next(iter(row)) not in ("C", "S", "D", "P") for row in rows):
        raise FiscalError(_(INVALID))
    expected = task["body"][kind]
    comments = [r["C"].get("cm") for r in rows if "C" in r]
    if expected[0]["C"]["cm"] not in comments:
        raise FiscalError(_(INVALID))
    sales, expected_sales = (
        [r["S"] for r in rows if "S" in r],
        [r["S"] for r in expected if "S" in r],
    )
    if len(sales) != len(expected_sales):
        raise FiscalError(_(INVALID))
    gross = Decimal(0)
    for row, original in zip(sales, expected_sales, strict=True):
        if (
            any(str(row.get(k)) != str(original[k]) for k in ("code", "tax"))
            or row.get("name") != original["name"]
        ):
            raise FiscalError(_(INVALID))
        if (
            number(row.get("qty", 1), 3) != original["qty"]
            or number(row.get("price")) != original["price"]
        ):
            raise FiscalError(_(INVALID))
        line_sum = number(Decimal(str(row.get("qty", 1))) * Decimal(str(row["price"])))
        if "sum" in row and number(row["sum"]) != line_sum:
            raise FiscalError(_(INVALID))
        gross += Decimal(str(line_sum))
    discount = sum(
        (Decimal(str(r["D"].get("sum", 0))) for r in rows if "D" in r), Decimal(0)
    )
    pays = [r["P"] for r in rows if "P" in r]
    expected_pays = [r["P"] for r in expected if "P" in r]
    if len(pays) != len(expected_pays):
        raise FiscalError(_(INVALID))
    for row, original in zip(pays, expected_pays, strict=True):
        if (
            number(row.get("sum")) != original["sum"]
            or row.get("no", 1) != original.get("no", 1)
            or row.get("rrn") != original.get("rrn")
        ):
            raise FiscalError(_(INVALID))
    if number(gross + discount) != number(Decimal(task["total"]) / 100) or number(
        sum(Decimal(str(p["sum"])) for p in pays)
    ) != number(gross + discount):
        raise FiscalError(_(INVALID))
    if response.get("Tax") != task["Tax"] or response.get("Pay") != task["Pay"]:
        raise FiscalError(_(INVALID))
    if not re.fullmatch(
        r"[1-9][0-9]{0,39}", str(body.get("DI", ""))
    ) or not re.fullmatch(r"[1-9][0-9]*", str(body.get("no", ""))):
        raise FiscalError(_(INVALID))
    pending = body.get("pending", body.get("Pending", 0))
    if pending not in (0, 1):
        raise FiscalError(_(INVALID))
    try:
        from frappe.utils import get_system_timezone

        moment = (
            datetime.fromtimestamp(body["datetime"], timezone.utc)
            .astimezone(ZoneInfo(get_system_timezone()))
            .replace(tzinfo=None)
        )
    except (KeyError, ValueError, TypeError, OverflowError, OSError) as exc:
        raise FiscalError(_(INVALID)) from exc
    return {
        "fiscal_code": str(body["DI"]),
        "fiscal_datetime": moment,
        "qr": body.get("qr"),
        "receipt_number": body["no"],
        "pending": pending,
        "warning": _(PAPER) if pending else None,
    }


NOT_FISCAL = "Апарат MG не у фіскальному режимі: друк неможливий"


def task_payload(task, setting, **extra):
    """The ClientTask for the cash program: the target device (no password), `task_id` and the checksum (ROZ-307 §3)."""
    from uuid import uuid4

    payload = task.as_dict()
    payload.update(
        frappe.db.get_value(
            "Fiscal Device Setting",
            setting,
            ["fiscal_number", "serial_number", "device_address", "device_operator", "agent_id"],
            as_dict=True,
        )
    )
    payload.update({"task_id": str(uuid4()), "setting": setting, **extra})
    payload["checksum"] = checksum(payload)
    return payload


def parse_service_result(task, response):
    """The envelope of the cash program for a task without a receipt (open the shift, X-report, Z-report).

    Bound to the task by `task_id` and checksum, from the same device, HTTP 200 and no `err` of the device;
    opening the shift also needs the fiscal mode. Returns the body of the device.
    """
    if (
        not isinstance(response, dict)
        or response.get("task_id") != task["task_id"]
        or response.get("checksum") != task["checksum"]
        or response.get("operation", task["operation"]) != task["operation"]
    ):
        raise FiscalError(_(INVALID))
    body = response.get("body")
    if not isinstance(body, dict):
        raise FiscalError(_(INVALID))
    if body.get("err"):
        raise FiscalError(error_message(body["err"]))
    if response.get("http_status") != 200 or response.get("fiscal_number") != task["fiscal_number"]:
        raise FiscalError(_(INVALID))
    if task["operation"] == "open_shift" and body.get("FskMode") != 1:
        raise FiscalError(_(NOT_FISCAL))
    if response.get("ok") is False:
        raise FiscalError(_(INVALID))
    return body
