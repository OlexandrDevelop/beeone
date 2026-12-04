# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""General statement format: CSV (`;` or `,`), XLSX and XML with the columns mapped by the exchange rule (GRO-284).
Source: docs/гроші/обмін-з-банком.md; `options.mapping` of the rule: column (or element) name of the file -> row field.
Without a mapping the columns are expected under the names of the row fields.
The sign of `amount` is as in the file; a row without `external_id` gets the hash of `file_check.make_external_id`.
"""

import csv
import io
import re
import xml.etree.ElementTree as ET

import frappe

from beeone_app.money.bank_exchange import file_check as fc

FIELDS = (
    "operation_date",
    "amount",
    "counterparty_iban",
    "counterparty_code",
    "counterparty_name",
    "bank_document_number",
    "payment_purpose",
    "external_id",
)
REQUIRED = ("operation_date", "amount")
# «Банківська виписка»: a statement of a bank has the amount in two columns (debit and credit) and the own account
SPLIT = ("debit", "credit")
EXTRA = (*SPLIT, "own_iban")


def _records(content, name):
    """List of dicts column -> value of the file."""
    suffix = str(name or "").rsplit(".", 1)[-1].lower()
    if suffix == "xlsx":
        return _xlsx(content)
    if suffix == "xml":
        return _xml(content)
    return _csv(fc.decode(content))


def _csv(text):
    sample = text[:4096]
    first = sample.splitlines()[0] if sample.strip() else ""
    if ";" not in first and "," not in first:
        first = sample  # the title of a bank statement above the table
    delimiter = ";" if first.count(";") >= first.count(",") and ";" in first else ","
    text = _skip_title_lines(text, delimiter)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return [
        {(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
        for row in reader
        if any((v or "").strip() for v in row.values() if isinstance(v, str))
    ]


def _skip_title_lines(text, delimiter):
    """A bank puts the title of the statement above the table: the table starts at the first line with half of the
    columns of the widest line among the first ones."""
    lines = text.splitlines(keepends=True)
    widths = [line.count(delimiter) for line in lines[:30]]
    widest = max(widths, default=0)
    if widest < 2:
        return text
    start = next(i for i, width in enumerate(widths) if width * 2 >= widest)
    return "".join(lines[start:])


def _header_index(rows):
    """The header row of a sheet: the first one with half of the filled cells of the fullest row among the first ones."""
    counts = [sum(1 for cell in row if cell not in (None, "")) for row in rows]
    fullest = max(counts, default=0)
    return next((i for i, count in enumerate(counts) if count * 2 >= fullest and count >= 2), 0)


def _xlsx(content):
    from openpyxl import load_workbook

    try:
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    except Exception:
        frappe.throw(fc.MESSAGE_EMPTY)
    rows = sheet.iter_rows(values_only=True)
    head = []
    for row in rows:
        head.append(row)
        if len(head) == 30:
            break
    if not head:
        frappe.throw(fc.MESSAGE_EMPTY)
    start = _header_index(head)
    headers = head[start]
    rows = iter([*head[start + 1 :], *rows])
    headers = ["" if h is None else str(h).strip() for h in headers]
    return [dict(zip(headers, row)) for row in rows if any(cell not in (None, "") for cell in row)]


def _xml(content):
    head = content[:2048].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in content.upper():
        frappe.throw(fc.MESSAGE_EMPTY)
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        frappe.throw(fc.MESSAGE_EMPTY)
    records = []
    for element in root.iter():
        children = list(element)
        if children and all(len(child) == 0 for child in children):
            record = dict(element.attrib)
            for child in children:
                record.update(child.attrib)
                record[child.tag] = (child.text or "").strip()
            records.append(record)
    return records


def _mapping(mapping):
    """Row field -> column name; the identity without a mapping."""
    if not mapping:
        return {f: f for f in FIELDS}
    if isinstance(mapping, str):
        import json

        try:
            mapping = json.loads(mapping)
        except ValueError:
            frappe.throw("Зіставлення колонок правила обміну некоректне")
    by_field = {}
    for column, target in mapping.items():
        if target in FIELDS or target in EXTRA:
            by_field[target] = column
    return by_field


def _has_amount(columns):
    return "amount" in columns or any(target in columns for target in SPLIT)


def _signed_amount(record, columns):
    """The amount of the row: the `amount` column, or credit minus debit."""
    if "amount" in columns:
        return fc.parse_amount(record.get(columns["amount"]))
    amount = 0.0
    for target, sign in (("credit", 1), ("debit", -1)):
        value = record.get(columns[target]) if target in columns else None
        if value not in (None, "") and str(value).strip() not in ("", "-"):
            amount += sign * abs(fc.parse_amount(value))
    return round(amount, 2)


def file_iban(records, columns):
    """The own account of the file: the only IBAN of the `own_iban` column."""
    column = columns.get("own_iban")
    if not column:
        return ""
    found = {fc.normalize_iban(record.get(column)) for record in records} - {""}
    return next(iter(found)) if len(found) == 1 else ""


def read_records(content, name):
    """Records of a CSV/XLSX/XML file for the preview (the column names are the keys)."""
    return _records(content, name)


def parse_content(content, name, mapping, iban):
    """`Statement` of the bytes of a CSV/XLSX/XML file for the account `iban`."""
    columns = _mapping(mapping)
    if "operation_date" not in columns:
        frappe.throw("Не зіставлено колонку для поля «operation_date»")
    if not _has_amount(columns):
        frappe.throw("Не зіставлено колонку для поля «amount»")
    records = _records(content, name)
    if not records:
        frappe.throw(fc.MESSAGE_EMPTY)
    for target in ("operation_date", "amount", *SPLIT):
        if target in columns and columns[target] not in records[0]:
            frappe.throw(f"У файлі немає колонки «{columns[target]}»")

    rows = []
    for record in records:
        row = {}
        for target in FIELDS:
            value = record.get(columns[target]) if target in columns else None
            row[target] = "" if value is None else value
        if not str(row["operation_date"]).strip():
            continue  # a total or a separator row of the bank
        row["operation_date"] = fc.parse_date(row["operation_date"])
        row["amount"] = _signed_amount(record, columns)
        if not row["amount"] and "amount" not in columns:
            continue  # neither debit nor credit: not a movement
        row["counterparty_iban"] = fc.normalize_iban(row["counterparty_iban"])
        for key in ("counterparty_code", "counterparty_name", "bank_document_number", "payment_purpose", "external_id"):
            row[key] = _text(row[key])
        if not row["external_id"]:
            row["external_id"] = fc.make_external_id(
                iban, row["operation_date"], row["amount"], row["bank_document_number"], row["counterparty_iban"]
            )
        rows.append(row)
    return fc.Statement(rows=rows, file_iban=file_iban(records, columns))


def _text(value):
    """A cell as text; a whole number from XLSX loses `.0`."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+$", "", str(value)).strip()


def parse(run):
    """Parser of the registry (GRO-283): the rows of the statement file of the run."""
    statement = fc.read_statement(run)
    for warning in statement.warnings:
        frappe.msgprint(warning, indicator="orange")
    return statement.rows
