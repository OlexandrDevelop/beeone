# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""iBank2 statement: the text 1C client-bank export (`1CClientBankExchange`), GRO-284.
Source: docs/гроші/обмін-з-банком.md; the tags follow the standard of the exchange «1С:Клієнт-банк»
(the document does not list them).

Direction: `ПолучательСчет` = IBAN of the run account -> receipt (amount > 0, counterparty = payer);
`ПлательщикСчет` = IBAN of the run account -> payment (amount < 0, counterparty = recipient).
"""

import frappe

from beeone_app.money.bank_exchange import file_check as fc

HEADER = "1CClientBankExchange"
DOC_START = ("СекцияДокумент", "СекціяДокумент")
DOC_END = ("КонецДокумента", "КінецьДокумента")
ACCOUNT_TAGS = ("РасчСчет", "РозрахунковийРахунок")
OPENING = ("НачальныйОстаток", "ОстатокНачальный", "ПочатковийЗалишок")
CLOSING = ("КонечныйОстаток", "ОстатокКонечный", "КінцевийЗалишок")


def _first(data, names, default=None):
    for name in names:
        if data.get(name) not in (None, ""):
            return data[name]
    return default


def _split(text):
    """Header tags and the list of document blocks (dicts of tags) in file order."""
    header, documents, current = {}, [], None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in DOC_START and sep:
            current = {"_kind": value}
        elif key in DOC_END:
            if current is not None:
                documents.append(current)
            current = None
        elif current is not None:
            if sep:
                current[key] = value
        elif sep:
            header[key] = value
    if current is not None:
        documents.append(current)
    return header, documents


def _number(header, names):
    value = _first(header, names)
    return None if value is None else fc.parse_amount(value)


def _common_account(documents):
    """The only account that is on one of the sides of every document (when the file has no account section)."""
    common = None
    for doc in documents:
        sides = {fc.normalize_iban(doc.get("ПлательщикСчет")), fc.normalize_iban(doc.get("ПолучательСчет"))} - {""}
        common = sides if common is None else common & sides
    return next(iter(common)) if common and len(common) == 1 else ""


def parse_content(content, iban):
    """`Statement` of the bytes of an iBank2 file for the account `iban` (rows only; the IBAN check is the caller's)."""
    text = fc.decode(content)
    if HEADER not in text.splitlines()[0:1] and HEADER not in text[:200]:
        frappe.throw(fc.MESSAGE_FORMAT)
    header, documents = _split(text)
    if not documents:
        frappe.throw(fc.MESSAGE_EMPTY)

    own = fc.normalize_iban(iban)
    file_iban = fc.normalize_iban(_first(header, ACCOUNT_TAGS)) or _common_account(documents)
    # The IBAN of the file decides before the rows: a foreign statement is an error, not a set of failed rows.
    fc.check_iban(file_iban, own)

    rows = []
    for doc in documents:
        number = doc.get("Номер", "")
        payer_account = fc.normalize_iban(doc.get("ПлательщикСчет"))
        recipient_account = fc.normalize_iban(doc.get("ПолучательСчет"))
        if recipient_account == own:
            sign, side = 1, "Плательщик"
        elif payer_account == own:
            sign, side = -1, "Получатель"
        else:
            frappe.throw(f"Документ № {number} не стосується рахунку {own}")
        operation_date = fc.parse_date(_first(doc, ("Дата", "ДатаПоступило", "ДатаСписано")))
        amount = sign * abs(fc.parse_amount(doc.get("Сумма")))
        counterparty_iban = payer_account if sign > 0 else recipient_account
        rows.append(
            {
                "operation_date": operation_date,
                "amount": amount,
                "counterparty_iban": counterparty_iban,
                "counterparty_code": _first(doc, (f"{side}Код", f"{side}ИНН"), ""),
                "counterparty_name": _first(doc, (f"{side}1", side), ""),
                "bank_document_number": number,
                "payment_purpose": doc.get("НазначениеПлатежа", ""),
                "external_id": fc.make_external_id(own, operation_date, amount, number, counterparty_iban),
            }
        )

    warnings = fc.check_turnover(
        rows,
        receipts=_number(header, ("ВсегоПоступило",)),
        payments=_number(header, ("ВсегоСписано",)),
        opening=_number(header, OPENING),
        closing=_number(header, CLOSING),
    )
    return fc.Statement(rows=rows, file_iban=file_iban, warnings=warnings)


def parse(run):
    """Parser of the registry (GRO-283): the rows of the statement file of the run."""
    statement = fc.read_statement(run)
    for warning in statement.warnings:
        frappe.msgprint(warning, indicator="orange")
    return statement.rows
