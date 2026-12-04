# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""iBank2 export: the text 1C client-bank file with payment orders (GRO-288).
Source: docs/гроші/обмін-з-банком.md, "Алгоритм вивантаження"; the tags follow the standard of the exchange
«1С:Клієнт-банк» (the same as the reader in parsers/ibank2.py). Encoding: Windows-1251.
"""

from frappe.utils import flt, getdate

ENCODING = "cp1251"
HEADER = "1CClientBankExchange"
FILE_NAME = "ibank2_payments.txt"


def _date(value):
    return getdate(value).strftime("%d.%m.%Y")


def _line(tag, value):
    return f"{tag}={'' if value is None else str(value).replace(chr(10), ' ').replace(chr(13), ' ')}"


def document_block(order):
    """Lines of one `СекцияДокумент` block; `order` is the dict made by export_payments.collect_order."""
    lines = [
        "СекцияДокумент=Платежное поручение",
        _line("Номер", order["number"]),
        _line("Дата", _date(order["date"])),
        _line("Сумма", f"{flt(order['amount'], 2):.2f}"),
        _line("ПлательщикСчет", order["payer_iban"]),
        _line("Плательщик1", order["payer_name"]),
        _line("ПлательщикИНН", order["payer_code"]),
        _line("ПолучательСчет", order["recipient_iban"]),
        _line("Получатель1", order["recipient_name"]),
        _line("ПолучательИНН", order["recipient_code"]),
        _line("НазначениеПлатежа", order["purpose"]),
        _line("Очередность", order["priority"]),
        "КонецДокумента",
    ]
    return lines


def build(orders, payer_iban, date=None):
    """The whole file as bytes in Windows-1251; only the given (successful) orders are written."""
    lines = [HEADER, "ВерсияФормата=1.02", "Кодировка=Windows", "Отправитель=HiveFirm"]
    lines += ["СекцияРасчСчет", _line("РасчСчет", payer_iban), "КонецРасчСчет"]
    for order in orders:
        lines += document_block(order)
    lines.append("КонецФайла")
    return ("\r\n".join(lines) + "\r\n").encode(ENCODING, errors="replace")
