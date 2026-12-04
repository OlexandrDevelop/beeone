# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Checks and shared helpers of the statement files of the bank exchange (GRO-284).
Source of truth: docs/гроші/обмін-з-банком.md, "Поведінка полів › Файл виписки".

`read_statement(run)` reads the file of a Bank Exchange Run, checks it and returns a `Statement`.
Errors are `frappe.throw` (nothing is read after the first one); a turnover mismatch is only a warning.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import frappe

MAX_SIZE = 10 * 1024 * 1024
EXTENSIONS = {"ibank2": (".txt",), "generic": (".csv", ".xml", ".xlsx")}

MESSAGE_FORMAT = "Формат файлу не відповідає вибраному формату виписки"
MESSAGE_SIZE = "Файл завеликий (максимум 10 МБ)"
MESSAGE_IBAN = "У файлі виписки рахунок {iban}, а вибрано {iban2}"
MESSAGE_TURNOVER = "Обороти у файлі не збігаються з сумою рядків"
MESSAGE_EMPTY = "Файл порожній або пошкоджений"

TOLERANCE = Decimal("0.005")


@dataclass
class Statement:
    rows: list = field(default_factory=list)
    file_iban: str = ""
    warnings: list = field(default_factory=list)

    def preview(self):
        """Rows count, period (min and max date) and turnovers for the preview of the form."""
        dates = [r["operation_date"] for r in self.rows if r.get("operation_date")]
        return {
            "rows": len(self.rows),
            "period_from": min(dates) if dates else None,
            "period_to": max(dates) if dates else None,
            "receipts": round(sum(r["amount"] for r in self.rows if r["amount"] > 0), 2),
            "payments": round(-sum(r["amount"] for r in self.rows if r["amount"] < 0), 2),
            "warnings": list(self.warnings),
        }


def normalize_iban(value):
    return re.sub(r"\s+", "", str(value or "")).upper()


def parse_amount(value):
    """Amount from a number or a text with a comma or a point and spaces as thousands separators."""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        number = Decimal(str(value))
    else:
        text = re.sub(r"[\s  ]", "", str(value or "")).replace(",", ".")
        if not text:
            frappe.throw("Не вказано суму")
        try:
            number = Decimal(text)
        except InvalidOperation:
            frappe.throw(f"Некоректна сума «{value}»")
    return float(round(number, 2))


def parse_date(value):
    """`ДД.ММ.РРРР` or `РРРР-ММ-ДД` (a time part is ignored); date and datetime objects are accepted."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for pattern, order in ((r"^(\d{1,2})\.(\d{1,2})\.(\d{4})", (3, 2, 1)), (r"^(\d{4})-(\d{1,2})-(\d{1,2})", (1, 2, 3))):
        match = re.match(pattern, text)
        if match:
            try:
                return date(*(int(match.group(i)) for i in order))
            except ValueError:
                break
    frappe.throw(f"Некоректна дата «{value}»")


def make_external_id(account, operation_date, amount, number, counterparty_iban):
    """SHA-1 of account, date, amount, document number and counterparty IBAN: stable id of a row without its own."""
    parts = (
        normalize_iban(account),
        parse_date(operation_date).isoformat(),
        f"{parse_amount(amount):.2f}",
        str(number or "").strip(),
        normalize_iban(counterparty_iban),
    )
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def check_extension(name, fmt):
    allowed = EXTENSIONS.get(fmt)
    suffix = "." + str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""
    if not allowed or suffix not in allowed:
        frappe.throw(MESSAGE_FORMAT)


def check_size(content):
    if len(content) > MAX_SIZE:
        frappe.throw(MESSAGE_SIZE)


def decode(content):
    """UTF-8 (with or without BOM) first, then Windows-1251."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return content.decode("cp1251")
        except UnicodeDecodeError:
            frappe.throw(MESSAGE_EMPTY)


def check_iban(file_iban, iban):
    if file_iban and normalize_iban(file_iban) != normalize_iban(iban):
        frappe.throw(MESSAGE_IBAN.format(iban=normalize_iban(file_iban), iban2=normalize_iban(iban)))


def check_turnover(rows, receipts=None, payments=None, opening=None, closing=None):
    """Warnings (not errors) when the rows do not agree with the turnovers of the file header, where present."""
    got_in = sum((Decimal(str(r["amount"])) for r in rows if r["amount"] > 0), Decimal(0))
    got_out = -sum((Decimal(str(r["amount"])) for r in rows if r["amount"] < 0), Decimal(0))
    mismatch = False
    if receipts is not None and abs(got_in - Decimal(str(receipts))) > TOLERANCE:
        mismatch = True
    if payments is not None and abs(got_out - Decimal(str(payments))) > TOLERANCE:
        mismatch = True
    if opening is not None and closing is not None:
        if abs(Decimal(str(opening)) + got_in - got_out - Decimal(str(closing))) > TOLERANCE:
            mismatch = True
    return [MESSAGE_TURNOVER] if mismatch else []


def read_run_file(run):
    """Name and content of the attached statement file of the run."""
    url = run.get("statement_file") if hasattr(run, "get") else getattr(run, "statement_file", None)
    if not url:
        frappe.throw("Не вибрано файл виписки")
    file_doc = frappe.get_doc("File", {"file_url": url})
    # the bytes as they are: the platform would decode a text file itself (Windows-1251 of 1C as Windows-1250)
    content = file_doc.get_content(encodings=[])
    if isinstance(content, str):
        content = content.encode("utf-8")
    return file_doc.file_name or url, content


def read_statement(run):
    """Read, check and parse the statement file of the run into a `Statement`."""
    from beeone_app.money.bank_exchange.settings import _options

    fmt = run.statement_format
    name, content = read_run_file(run)
    check_extension(name, fmt)
    check_size(content)
    iban = frappe.db.get_value("Bank Account", run.bank_account, "iban")
    if fmt == "ibank2":
        from beeone_app.money.bank_exchange.parsers import ibank2 as parser

        statement = parser.parse_content(content, iban)
    else:
        from beeone_app.money.bank_exchange.parsers import generic as parser

        mapping = _options(run.exchange_rule).get("mapping") if run.exchange_rule else None
        statement = parser.parse_content(content, name, mapping, iban)
    check_iban(statement.file_iban, iban)
    return statement
