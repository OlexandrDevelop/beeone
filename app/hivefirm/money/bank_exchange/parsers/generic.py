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

from hivefirm.money.bank_exchange import file_check as fc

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
    delimiter = ";" if first.count(";") >= first.count(",") and ";" in first else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return [
        {(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
        for row in reader
        if any((v or "").strip() for v in row.values() if isinstance(v, str))
    ]


def _xlsx(content):
    from openpyxl import load_workbook

    try:
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    except Exception:
        frappe.throw(fc.MESSAGE_EMPTY)
    rows = sheet.iter_rows(values_only=True)
    headers = next(rows, None)
    if not headers:
        frappe.throw(fc.MESSAGE_EMPTY)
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
        if target in FIELDS:
            by_field[target] = column
    return by_field


def parse_content(content, name, mapping, iban):
    """`Statement` of the bytes of a CSV/XLSX/XML file for the account `iban`."""
    columns = _mapping(mapping)
    for target in REQUIRED:
        if target not in columns:
            frappe.throw(f"Не зіставлено колонку для поля «{target}»")
    records = _records(content, name)
    if not records:
        frappe.throw(fc.MESSAGE_EMPTY)
    for target in REQUIRED:
        if columns[target] not in records[0]:
            frappe.throw(f"У файлі немає колонки «{columns[target]}»")

    rows = []
    for record in records:
        row = {}
        for target in FIELDS:
            value = record.get(columns[target]) if target in columns else None
            row[target] = "" if value is None else value
        row["operation_date"] = fc.parse_date(row["operation_date"])
        row["amount"] = fc.parse_amount(row["amount"])
        row["counterparty_iban"] = fc.normalize_iban(row["counterparty_iban"])
        for key in ("counterparty_code", "counterparty_name", "bank_document_number", "payment_purpose", "external_id"):
            row[key] = _text(row[key])
        if not row["external_id"]:
            row["external_id"] = fc.make_external_id(
                iban, row["operation_date"], row["amount"], row["bank_document_number"], row["counterparty_iban"]
            )
        rows.append(row)
    return fc.Statement(rows=rows)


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
