# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Export of payment orders to the bank (GRO-288).
Source of truth: docs/гроші/обмін-з-банком.md, "Алгоритм вивантаження" (steps 1-3) and "Початкові дані".

`run_export(run_name)`: every order of `payment_orders` is checked (IBAN, MFO, EDRPOU of the recipient, purpose length
by `purpose_max_length` of the format); the successful ones go to the file (iBank2, general CSV) or to the Privat24
API and get the state `sent`; an order with an error stays `prepared` and the error goes to `Exchange Log`.
All orders failed -> `Failed`, no file. Secrets are masked in the file name, the journal and the error texts.
"""

import csv
import io

import frappe
from frappe.utils import flt, today

from beeone_app.core.localization import validate_edrpou, validate_iban, validate_rnokpp
from beeone_app.money.bank_exchange import secrets as secrets_mask
from beeone_app.money.bank_exchange.exporters import ibank2, privat24
from beeone_app.money.bank_exchange.import_pipeline import FAILED, PARTIAL, SUCCESS, _message, _secrets
from beeone_app.money.bank_exchange.settings import get_secret
from beeone_app.money.data.bank_exchange_formats import create_bank_exchange_formats, get_format

ORDER = "Payment Order"
SUMMARY = "Вивантажено {sent}, помилок {errors}"
CSV_COLUMNS = (
    ("number", "Номер"),
    ("date", "Дата"),
    ("amount", "Сума"),
    ("payer_iban", "ПлательщикСчет"),
    ("payer_name", "Плательщик"),
    ("payer_code", "ПлательщикИНН"),
    ("recipient_iban", "ПолучательСчет"),
    ("recipient_name", "Получатель"),
    ("recipient_mfo", "ПолучательМФО"),
    ("recipient_code", "ПолучательИНН"),
    ("purpose", "НазначениеПлатежа"),
    ("priority", "Очередность"),
    ("payment_date", "ДатаВалютування"),
)
CSV_NAME = "payments.csv"


def collect_order(run, name):
    """Plain dict with everything the exporters need from one payment order."""
    order = frappe.db.get_value(ORDER, name, "*", as_dict=True)
    payer = frappe.db.get_value("Bank Account", order.bank_account, ["iban", "bank"], as_dict=True)
    recipient = (
        frappe.db.get_value("Bank Account", order.counterparty_bank_account, ["iban", "bank"], as_dict=True) or {}
    )
    mfo = frappe.db.get_value("Bank", recipient.get("bank"), "mfo") if recipient.get("bank") else None
    party = (
        frappe.db.get_value("Counterparty", order.counterparty, ["full_name", "counterparty_name", "edrpou", "itn"], as_dict=True)
        if order.counterparty
        else None
    ) or {}
    org = frappe.db.get_value("Organization", order.organization, ["title", "full_name", "edrpou"], as_dict=True) or {}
    return {
        "name": name,
        "number": name,
        "date": order.posting_date,
        "amount": flt(order.document_amount, 2),
        "currency": order.currency,
        "payer_iban": payer.iban if payer else None,
        "payer_name": org.get("full_name") or org.get("title"),
        "payer_code": org.get("edrpou"),
        "recipient_iban": recipient.get("iban"),
        "recipient_name": party.get("full_name") or party.get("counterparty_name"),
        "recipient_mfo": mfo,
        "recipient_code": party.get("edrpou") or party.get("itn"),
        "recipient_code_kind": "edrpou" if party.get("edrpou") else "itn",
        "purpose": order.payment_purpose or "",
        "priority": order.payment_priority or "5",
        "payment_date": order.payment_date,
    }


def check_order(order, purpose_max_length):
    """Raise a ValidationError with the reason when the order cannot be exported."""
    validate_iban(order["recipient_iban"])
    if not order["recipient_mfo"]:
        frappe.throw(f"Доручення {order['name']}: не вказано МФО банку отримувача")
    if order["recipient_iban"].startswith("UA") and order["recipient_iban"][4:10] != order["recipient_mfo"]:
        frappe.throw(f"Доручення {order['name']}: МФО отримувача не збігається з IBAN")
    if not order["recipient_code"]:
        frappe.throw(f"Доручення {order['name']}: не вказано ЄДРПОУ отримувача")
    if order["recipient_code_kind"] == "edrpou":
        validate_edrpou(order["recipient_code"])
    else:
        validate_rnokpp(order["recipient_code"])
    length = len(order["purpose"])
    if purpose_max_length and length > purpose_max_length:
        frappe.throw(
            f"Доручення {order['name']}: призначення платежу {length} символів, ліміт формату {purpose_max_length}"
        )


def generic_csv(orders):
    """CSV UTF-8, delimiter `;`, with a header row."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow([title for _key, title in CSV_COLUMNS])
    for order in orders:
        row = dict(order, amount=f"{flt(order['amount'], 2):.2f}")
        writer.writerow(["" if row.get(key) is None else row.get(key) for key, _title in CSV_COLUMNS])
    return out.getvalue().encode("utf-8")


def _attach(run, file_name, content):
    doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": "Bank Exchange Run",
            "attached_to_name": run.name,
            "content": content,
            "is_private": 1,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.file_url


def run_export(run_name):
    """Export the payment orders of a Bank Exchange Run. Returns {status, sent, errors, summary, log, file}."""
    run = frappe.get_doc("Bank Exchange Run", run_name)
    run.validate()
    if run.mode != "export_payments":
        frappe.throw("Режим запуску не є вивантаженням платежів")
    if run.statement_format == "monobank":
        frappe.throw("Монобанк API не підтримує платежі")
    if not run.get("payment_orders"):
        frappe.throw("Не заповнено поле «Платіжні доручення»", frappe.MandatoryError)

    create_bank_exchange_formats()
    limit = get_format(run.statement_format).get("purpose_max_length")
    secrets = _secrets(run)

    good, problems = [], []
    for row in run.payment_orders:
        try:
            current = frappe.db.get_value(ORDER, row.payment_order, "order_state")
            if current != "prepared":
                frappe.throw(f"Доручення {row.payment_order} не в стані „Підготовлено“")
            order = collect_order(run, row.payment_order)
            check_order(order, limit)
            good.append(order)
        except Exception as e:
            problems.append({"order": row.payment_order, "message": secrets_mask.mask(_message(e), secrets)})

    file_url = None
    sent = []
    if good:
        if run.statement_format == "privat24":
            token = get_secret(run.exchange_rule, "access_token") or get_secret(run.exchange_rule, "api_key")
            for order in good:
                try:
                    privat24.send(order, token)
                    sent.append(order)
                except Exception as e:
                    problems.append({"order": order["name"], "message": secrets_mask.mask(_message(e), secrets)})
        else:
            if run.statement_format == "ibank2":
                name = ibank2.FILE_NAME
                content = ibank2.build(good, good[0]["payer_iban"], today())
            else:
                name = CSV_NAME
                content = generic_csv(good)
            file_url = _attach(run, name, content)
            sent = good
    for order in sent:
        frappe.db.set_value(ORDER, order["name"], "order_state", "sent")

    status = FAILED if not sent else (PARTIAL if problems else SUCCESS)
    summary = SUMMARY.format(sent=len(sent), errors=len(problems))
    details = {"summary": summary, "sent": [o["name"] for o in sent], "errors": problems, "file": file_url}
    from frappe.beeone.exchange import EXPORT, journal

    log = journal(
        "bank_exchange",
        EXPORT,
        status,
        rule=run.exchange_rule,
        file_name=file_url,
        reference=run.name,
        created=len(sent),
        errors=len(problems),
        details=details,
    )
    frappe.db.set_value("Bank Exchange Run", run.name, "exchange_log", log, update_modified=False)
    return {"status": status, "sent": len(sent), "errors": len(problems), "summary": summary, "log": log, "file": file_url}
