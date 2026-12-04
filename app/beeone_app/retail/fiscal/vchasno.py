# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider Vchasno.Kasa (ROZ-033): the Cloud API of kasa.vchasno.ua, authorised by the token of the register.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
The exchange format is the one of the Vchasno.Kasa Cloud API (https://wiki-kasa.vchasno.ua/uk/cloud/CloudAPI):
every operation is POST /api/v3/fiscal/execute with `fiscal.task`; money in hryvnias with 2 decimals;
a business error comes with HTTP 200 in `res` / `res_action` / `errortxt`; `tag` makes a retry idempotent.
"""

import time

import frappe
from frappe import _

from frappe.beeone.providers.fiscal import COUNT_KEYS, MONEY_KEYS, FiscalError, FiscalOffline
from beeone_app.retail.fiscal.base import BaseFiscalDevice

DEFAULT_API_URL = "https://kasa.vchasno.ua"
ENDPOINT = "/api/v3/fiscal/execute"
NOTIFY_ENDPOINT = "/api/v3/notifications/checks"
CABINET_TOKEN_HINT = "kasa.vchasno.ua → Дії з касою → Налаштування каси → Токен"
# the service waits for the tax office and the key centre up to ~25 s before it answers
TIMEOUT = 25

OPEN_SHIFT, SELL, RETURN, SERVICE_IN, SERVICE_OUT, X_REPORT, CLOSE_SHIFT, STATUS = 0, 1, 2, 3, 4, 10, 11, 18
CASH, CASHLESS, CARD = 0, 1, 2
PAY_TYPES = {"cash": CASH, "card": CARD}
# VAT group letter of the platform (beeone_app.retail.fiscal.mapping.vat_group) -> `taxgrp` of Vchasno.Kasa
TAX_GROUPS = {"А": 1, "Б": 4, "В": 5, "Г": 2}

# `res_action`: 0 done, 1 a passing error of the tax office (retry), 2 a collision (retry the same tag), 3 stop
RETRY_ACTIONS = {1: 1, 2: 3}
RETRY_PAUSE = 2
SHIFT_MUST_BE_OPEN = 2007

ERRORS = {
    401: "Токен каси не підходить. Скопіюйте новий токен у кабінеті: " + CABINET_TOKEN_HINT,
    1001: "Вчасно.Каса не прийняла дані чека: {detail}",
    1011: "Вчасно.Каса не знайшла документ",
    1015: "Каса ще виконує попередню операцію. Повторіть за кілька секунд",
    1016: "Вчасно.Каса не встигла обробити запит. Повторіть фіскалізацію — дубля не буде",
    1017: "Вчасно.Каса не дозволяє цю дію: {detail}",
    1019: "Ключ КЕП касира не зареєстровано в ДПС. Додайте ключ у кабінеті Вчасно.Каса → Сховище ключів",
    1020: "Касу скасовано в ДПС: зареєструйте нову касу в кабінеті Вчасно.Каса",
    1029: "Помилка ключа КЕП. Перевірте ключ у кабінеті Вчасно.Каса → Сховище ключів",
    1062: "Ключ КЕП відкликано центром сертифікації. Завантажте новий ключ у кабінеті Вчасно.Каса → Сховище ключів",
    1150: "Касою зараз працює інший сервіс (офлайн-режим іншої програми). Вимкніть його та повторіть",
    1170: "На Вчасно.Касі технічні роботи. Повторіть за кілька хвилин",
    2001: "Немає зв'язку Вчасно.Каси з ДПС. Повторіть за хвилину",
    2002: "ДПС не відповіла вчасно. Повторіть фіскалізацію — дубля не буде",
    2004: "ДПС відхилила документ: {detail}",
    2005: "Документ надіслано в ДПС, але відповіді ще немає. Повторіть фіскалізацію — дубля не буде",
    2008: "Зміну потрібно закрити: зробіть Z-звіт і відкрийте нову зміну",
    2009: "Касу заблоковано. Перевірте касу в кабінеті Вчасно.Каса",
    2012: "Останній чек каси зроблено з Device Manager: закрийте там зміну і повторіть",
}


def _money(minor) -> float:
    """Kopecks of the platform -> hryvnias of the API: 12345 -> 123.45."""
    return round(int(minor or 0) / 100, 2)


def _minor(value) -> int:
    from beeone_app.retail.fiscal.mapping import to_minor

    return to_minor(value or 0)


def _moment(dt):
    """YYYYMMDDHHMMSS of the API -> ISO date-time, or None."""
    dt = str(dt or "")
    if len(dt) != 14 or not dt.isdigit():
        return None
    return f"{dt[0:4]}-{dt[4:6]}-{dt[6:8]}T{dt[8:10]}:{dt[10:12]}:{dt[12:14]}"


class VchasnoDevice(BaseFiscalDevice):
    name = "vchasno_kasa"

    def _url(self, endpoint=ENDPOINT) -> str:
        base = (self.config.get("api_url") or DEFAULT_API_URL).rstrip("/")
        # an address saved with the old default (…/api/v3) still works
        if base.endswith("/api/v3"):
            base = base[: -len("/api/v3")]
        return base + endpoint

    def _headers(self) -> dict:
        return {"Authorization": self.config.get("license_key") or "", "Content-Type": "application/json"}

    @staticmethod
    def _error_text(response) -> str:
        if response.status == 401:
            return _(ERRORS[401])
        return BaseFiscalDevice._error_text(response)

    def _message(self, answer) -> str:
        res = answer.get("res")
        detail = answer.get("errortxt") or ""
        extra = answer.get("error_extra")
        if extra:
            detail = f"{detail} {extra}".strip()
        text = ERRORS.get(res)
        if text:
            return _(text).format(detail=detail or _("без пояснення"))
        return detail or _("Помилка Вчасно.Каси (код {0})").format(res)

    def _execute(self, call_name, task, tag=None, offline_ok=False, **fiscal) -> dict:
        """One fiscal task; `tag` is the idempotency key (the same tag never makes a second receipt)."""
        body = {"fiscal": {"task": task, **{k: v for k, v in fiscal.items() if v is not None}}}
        if tag:
            body["tag"] = tag
        retries = 0
        while True:
            answer = self._call(call_name, "POST", self._url(), headers=self._headers(), json=body, timeout=TIMEOUT, offline_ok=offline_ok)
            if not answer.get("res") and not answer.get("errortxt"):
                return answer.get("info") or {}
            action = answer.get("res_action")
            if retries < RETRY_ACTIONS.get(action, 0) and (tag or task in (X_REPORT, STATUS)):
                retries += 1
                time.sleep(RETRY_PAUSE * retries)
                continue
            message = self._scrub(self._message(answer))
            if offline_ok and answer.get("offline_allowed"):
                raise FiscalOffline(message)
            error = FiscalError(message)
            error.res = answer.get("res")
            raise error

    # --- shift -----------------------------------------------------------

    def open_shift(self) -> dict:
        info = self._execute("open_shift", OPEN_SHIFT, tag=frappe.generate_hash(length=20))
        return {"shift_id": info.get("shift_id"), "opened_at": _moment(info.get("dt"))}

    @staticmethod
    def _z_keys(info: dict) -> dict:
        pays = info.get("pays") or []
        money = info.get("money") or []

        def total(rows, types, key):
            return sum(_minor(row.get(key)) for row in rows if row.get("type") in types)

        receipts = info.get("receipt") or {}
        result = {
            "sell_cash": total(pays, (CASH,), "sum_p"),
            "sell_card": total(pays, (CASHLESS, CARD), "sum_p"),
            "return_cash": total(pays, (CASH,), "sum_m"),
            "return_card": total(pays, (CASHLESS, CARD), "sum_m"),
            "service_in": total(money, (CASH,), "sum_p"),
            "service_out": total(money, (CASH,), "sum_m"),
            "receipts_count": int(receipts.get("count_p") or 0),
            "returns_count": int(receipts.get("count_m") or 0),
        }
        assert set(result) == set(MONEY_KEYS + COUNT_KEYS)
        return result

    def x_report(self) -> dict:
        return self._z_keys(self._execute("x_report", X_REPORT))

    def close_shift(self) -> dict:
        info = self._execute("close_shift", CLOSE_SHIFT, tag=frappe.generate_hash(length=20))
        return {**self._z_keys(info), "z_report_no": info.get("doccode") or info.get("shift_link")}

    # --- receipts --------------------------------------------------------

    @staticmethod
    def _receipt(receipt: dict) -> dict:
        rows = []
        for row in receipt.get("goods") or []:
            group = row.get("vat_group")
            if group not in TAX_GROUPS:
                raise FiscalError(_("Групу ПДВ {0} не відображено в податкових групах Вчасно.Каси").format(group))
            rows.append(
                {
                    "code": str(row.get("code") or ""),
                    "name": row.get("name"),
                    "cnt": round(int(row.get("quantity") or 0) / 1000, 3),
                    "price": _money(row.get("price")),
                    "disc": _money(row.get("discount")),
                    "taxgrp": TAX_GROUPS[group],
                }
            )
        payments = receipt.get("payments") or {}
        pays = [{"type": PAY_TYPES[kind], "sum": _money(payments[kind])} for kind in PAY_TYPES if payments.get(kind)]
        return {"sum": _money(receipt.get("total")), "rows": rows, "pays": pays}

    @staticmethod
    def _receipt_result(info: dict) -> dict:
        return {"fiscal_code": info.get("doccode"), "fiscal_datetime": _moment(info.get("dt")), "qr": info.get("qr")}

    def sell(self, receipt: dict) -> dict:
        return self._sale("sell", SELL, receipt)

    def refund(self, receipt: dict) -> dict:
        return self._sale("refund", RETURN, receipt)

    def _sale(self, call_name, task, receipt) -> dict:
        body = self._receipt(receipt)
        if task == RETURN and receipt.get("related_id"):
            body["purchase_receipt_fisn"] = receipt["related_id"]
        info = self._execute(call_name, task, tag=receipt.get("id"), offline_ok=True, receipt=body)
        return self._receipt_result(info)

    def _service(self, call_name, task, amount) -> dict:
        info = self._execute(call_name, task, tag=frappe.generate_hash(length=20), cash={"type": CASH, "sum": _money(abs(int(amount)))})
        return {"fiscal_code": info.get("doccode")}

    def service_in(self, amount: int) -> dict:
        return self._service("service_in", SERVICE_IN, amount)

    def service_out(self, amount: int) -> dict:
        return self._service("service_out", SERVICE_OUT, amount)

    def send_receipt_email(self, receipt_id, email) -> dict:
        """The link to the receipt by e-mail (the receipt is found by its `receipt_uid`)."""
        fiscal_code = frappe.db.get_value("POS Receipt", {"receipt_uid": receipt_id}, "fiscal_code") or receipt_id
        return self._call(
            "send_receipt_email",
            "POST",
            self._url(NOTIFY_ENDPOINT),
            headers=self._headers(),
            json={"recipient": email, "channel": "email", "check": fiscal_code},
            timeout=TIMEOUT,
        )

    # --- device ----------------------------------------------------------

    def status(self) -> dict:
        """The register as Vchasno.Kasa knows it (task 18, no call to the tax office)."""
        info = self._execute("status", STATUS)
        return {
            "fiscal_number": info.get("fisid"),
            "tax_id": str(info.get("edrpou") or ""),
            "test": not info.get("isFis"),
            "shift_open": info.get("shift_status") == 1,
            "shift_opened_at": _moment(info.get("shift_dt")),
            "online": info.get("online_status") == 0,
            "cash_in_drawer": info.get("safe"),
        }

    def ping(self) -> dict:
        status = self.status()
        return {"fiscal_number": status["fiscal_number"], "serial_number": None, **status}
