# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""XML documents of the DPS fiscal server for the PRRO (ROZ-035): CHECK (check01.xsd), ZREP (zrep01.xsd), TICKET.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (ПРРО ДПС); the format is the official «Опис АРІ
фіскального сервера контролюючого органу» (v.08.08.2025) and its schemas, copied into `xsd/`.
Elements are written in the order of the `xs:sequence` of the schema; the text is windows-1251 (a character outside
the code page becomes a character reference). Money comes in kopecks, quantity in thousandths.
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

from frappe.beeone.providers.fiscal import CARD, CASH

ENCODING = "windows-1251"
VERSION = 1
XSI = "http://www.w3.org/2001/XMLSchema-instance"

# CheckDocumentType / CheckDocumentSubType of the API
SALE_GOODS = 0
OPEN_SHIFT, CLOSE_SHIFT, OFFLINE_BEGIN, OFFLINE_END = 100, 101, 102, 103
CHECK_GOODS, CHECK_RETURN, SERVICE_DEPOSIT, SERVICE_ISSUE = 0, 1, 2, 4

# PAYFORMCD: 0 — cash, 1 — bank card
PAY_CASH, PAY_CARD = 0, 1
PAY_NAMES = {PAY_CASH: "ГОТІВКА", PAY_CARD: "КАРТКА"}

# the VAT letters of BeeOne (mapping.VAT_GROUPS) -> the rate; «Г» (no VAT) has no tax row
VAT_RATES = {"А": 20, "Б": 7, "В": 0}
VAT_TYPE, VAT_NAME = 0, "ПДВ"

# xs:sequence of CHead / ZHead
CHECK_HEAD = (
    "DOCTYPE", "DOCSUBTYPE", "UID", "TIN", "IPN", "ORGNM", "POINTNM", "POINTADDR", "ORDERDATE", "ORDERTIME", "ORDERNUM",
    "CASHDESKNUM", "CASHREGISTERNUM", "ORDERRETCASHREGNUM", "ORDERRETDATE", "ORDERRETNUM", "ORDERSTORNUM", "OPERTYPENM",
    "VEHICLERN", "REVOKELASTONLINEDOC", "CASHIER", "LOGOURL", "COMMENT", "VER", "ORDERTAXNUM", "OFFLINE", "PREVDOCHASH",
    "REVOKED", "STORNED", "TESTING",
)
Z_HEAD = (
    "UID", "TIN", "IPN", "ORGNM", "POINTNM", "POINTADDR", "ORDERDATE", "ORDERTIME", "ORDERNUM", "CASHDESKNUM",
    "CASHREGISTERNUM", "CASHIER", "VER", "ORDERTAXNUM", "OFFLINE", "PREVDOCHASH", "REVOKED", "TESTING",
)
# lengths of the schema for the free texts
MAX_LENGTH = {"ORGNM": 256, "POINTNM": 256, "POINTADDR": 256, "CASHIER": 128, "ORDERRETNUM": 128}


# ---------------------------------------------------------------- values

def money(kopecks) -> str:
    """Kopecks -> DGDecimal2: 12345 -> '123.45', -5 -> '-0.05'."""
    value = int(kopecks or 0)
    sign = "-" if value < 0 else ""
    value = abs(value)
    return f"{sign}{value // 100}.{value % 100:02d}"


def hryvnias(amount) -> str:
    """An amount of the server (hryvnias, a JSON number) -> DGDecimal2."""
    return str(Decimal(str(amount or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def to_kopecks(amount) -> int:
    """An amount of the server (hryvnias) -> kopecks."""
    return int((Decimal(str(amount or 0)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def quantity(thousandths) -> str:
    """Thousandths -> DGDecimal3_R: 1500 -> '1.500'."""
    value = int(thousandths or 0)
    return f"{value // 1000}.{value % 1000:03d}"


def boolean(value) -> str:
    return "true" if value else "false"


def order_date(moment: datetime) -> str:
    return moment.strftime("%d%m%Y")


def order_time(moment: datetime) -> str:
    return moment.strftime("%H%M%S")


def _half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- building

def _text(value):
    if isinstance(value, bool):
        return boolean(value)
    return str(value)


def _add(parent, name, value):
    if value is None or value == "":
        return None
    element = ET.SubElement(parent, name)
    element.text = _text(value)
    return element


def _head(parent, tag, order, values: dict):
    head = ET.SubElement(parent, tag)
    for name in order:
        value = values.get(name)
        if isinstance(value, str) and name in MAX_LENGTH:
            value = value[: MAX_LENGTH[name]]
        _add(head, name, value)
    return head


def _rows(parent, tag, rows):
    """A block of ROW elements with ROWNUM 1, 2, ...; every row is a list of (name, value) in the schema order."""
    if not rows:
        return
    block = ET.SubElement(parent, tag)
    for number, fields in enumerate(rows, 1):
        row = ET.SubElement(block, "ROW", ROWNUM=str(number))
        for name, value in fields:
            _add(row, name, value)


def _root(tag, schema):
    root = ET.Element(tag)
    root.set("xmlns:xsi", XSI)
    root.set("xsi:noNamespaceSchemaLocation", schema)
    return root


def _bytes(root) -> bytes:
    return ET.tostring(root, encoding=ENCODING, xml_declaration=True)


def head_values(header: dict, number: int, moment: datetime, uid: str, testing=False, **extra) -> dict:
    """Common values of a head: the seller (TIN, IPN, ORGNM, POINTNM, POINTADDR, CASHDESKNUM, CASHREGISTERNUM,
    CASHIER from `header`), the local number, the date and time, the version and the test flag."""
    values = dict(header)
    values.update(
        UID=uid, ORDERDATE=order_date(moment), ORDERTIME=order_time(moment), ORDERNUM=int(number), VER=VERSION,
        TESTING=True if testing else None,
    )
    values.update(extra)
    return values


def service_check(values: dict, doc_type: int) -> bytes:
    """A document without money: «Відкриття зміни» (100), «Закриття зміни» (101)."""
    root = _root("CHECK", "check01.xsd")
    _head(root, "CHECKHEAD", CHECK_HEAD, {**values, "DOCTYPE": doc_type})
    return _bytes(root)


def cash_check(values: dict, sub_type: int, amount: int) -> bytes:
    """«Службове внесення» (2) / «Службова видача» (4): the head and the total only."""
    root = _root("CHECK", "check01.xsd")
    _head(root, "CHECKHEAD", CHECK_HEAD, {**values, "DOCTYPE": SALE_GOODS, "DOCSUBTYPE": sub_type})
    total = ET.SubElement(root, "CHECKTOTAL")
    _add(total, "SUM", money(amount))
    return _bytes(root)


def _row_cost(row) -> int:
    """The sum of a row without the discount: round(price × quantity / 1000)."""
    return _half_up(Decimal(int(row.get("price") or 0)) * int(row.get("quantity") or 0) / 1000)


def _taxes(goods) -> list:
    """VAT rows by letter: TURNOVER without the discount, SOURCESUM with it, the VAT inside SOURCESUM."""
    by_letter: dict[str, list[int]] = {}
    for row in goods:
        letter = row.get("vat_group")
        if letter not in VAT_RATES:
            continue
        cost = _row_cost(row)
        turnover = by_letter.setdefault(letter, [0, 0])
        turnover[0] += cost
        turnover[1] += cost - int(row.get("discount") or 0)
    rows = []
    for letter in sorted(by_letter, key=list(VAT_RATES).index):
        turnover, source = by_letter[letter]
        rate = VAT_RATES[letter]
        tax = _half_up(Decimal(source) * rate / (100 + rate))
        rows.append([
            ("TYPE", VAT_TYPE), ("NAME", VAT_NAME), ("LETTER", letter), ("PRC", f"{rate}.00"), ("SIGN", "false"),
            ("TURNOVER", money(turnover)), ("SOURCESUM", money(source)), ("SUM", money(tax)),
        ])
    return rows


def receipt_check(values: dict, sub_type: int, receipt: dict) -> bytes:
    """Касовий чек (0) / видатковий чек (1) of the goods and payments of a contract `receipt`."""
    goods = receipt.get("goods") or []
    root = _root("CHECK", "check01.xsd")
    _head(root, "CHECKHEAD", CHECK_HEAD, {**values, "DOCTYPE": SALE_GOODS, "DOCSUBTYPE": sub_type})

    total = ET.SubElement(root, "CHECKTOTAL")
    _add(total, "SUM", money(receipt.get("total")))
    discount = sum(int(row.get("discount") or 0) for row in goods)
    if discount:
        _add(total, "DISCOUNTSUM", money(discount))

    payments = receipt.get("payments") or {}
    pay_rows = [
        [("PAYFORMCD", code), ("PAYFORMNM", PAY_NAMES[code]), ("SUM", money(payments[kind]))]
        for kind, code in ((CASH, PAY_CASH), (CARD, PAY_CARD))
        if payments.get(kind)
    ]
    _rows(root, "CHECKPAY", pay_rows)
    _rows(root, "CHECKTAX", _taxes(goods))

    body = []
    for row in goods:
        row_discount = int(row.get("discount") or 0)
        body.append([
            ("CODE", (str(row.get("code") or ""))[:64]),
            ("NAME", (str(row.get("name") or row.get("code") or ""))[:1024]),
            ("AMOUNT", quantity(row.get("quantity"))),
            ("PRICE", money(row.get("price"))),
            ("LETTERS", row.get("vat_group")),
            ("COST", money(_row_cost(row))),
            ("DISCOUNTTYPE", 0 if row_discount else None),
            ("DISCOUNTSUM", money(row_discount) if row_discount else None),
        ])
    _rows(root, "CHECKBODY", body)
    return _bytes(root)


def _z_pay(parent, tag, totals):
    """ZREPREALIZ / ZREPRETURN of a ShiftTotalsOrderType of the server."""
    if not totals:
        return
    block = ET.SubElement(parent, tag)
    _add(block, "SUM", hryvnias(totals.get("Sum")))
    _add(block, "ORDERSCNT", int(totals.get("OrdersCount") or 0))
    _rows(block, "PAYFORMS", [
        [("PAYFORMCD", int(pay.get("PayFormCode") or 0)), ("PAYFORMNM", pay.get("PayFormName") or PAY_NAMES.get(int(pay.get("PayFormCode") or 0), "")),
         ("SUM", hryvnias(pay.get("Sum")))]
        for pay in totals.get("PayForm") or []
    ])
    _rows(block, "TAXES", [
        [("TYPE", int(tax.get("Type") or 0)), ("NAME", tax.get("Name") or VAT_NAME), ("LETTER", tax.get("Letter")),
         ("PRC", hryvnias(tax.get("Prc"))), ("SIGN", boolean(tax.get("Sign"))), ("TURNOVER", hryvnias(tax.get("Turnover"))),
         ("TURNOVERDISCOUNT", hryvnias(tax["TurnoverDiscount"]) if tax.get("TurnoverDiscount") is not None else None),
         ("SOURCESUM", hryvnias(tax["SourceSum"]) if tax.get("SourceSum") is not None else None), ("SUM", hryvnias(tax.get("Sum")))]
        for tax in totals.get("Tax") or []
    ])


def z_report(values: dict, totals: dict | None) -> bytes:
    """ZREP of the totals of the shift as the server counts them (`LastShiftTotals.Totals`)."""
    totals = totals or {}
    root = _root("ZREP", "zrep01.xsd")
    _head(root, "ZREPHEAD", Z_HEAD, values)
    _z_pay(root, "ZREPREALIZ", totals.get("Real"))
    _z_pay(root, "ZREPRETURN", totals.get("Ret"))
    if totals.get("ServiceInput") or totals.get("ServiceOutput"):
        body = ET.SubElement(root, "ZREPBODY")
        _add(body, "SERVICEINPUT", hryvnias(totals.get("ServiceInput")))
        _add(body, "SERVICEOUTPUT", hryvnias(totals.get("ServiceOutput")))
    return _bytes(root)


# ---------------------------------------------------------------- the answer

def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_ticket(data: bytes) -> dict:
    """TICKET (ticket01.xsd) -> {uid, local_number, fiscal_number, datetime, offline_session_id, offline_seed,
    error_code, error_text}. Raises ValueError when it is not a ticket."""
    root = ET.fromstring(data)
    if root.tag != "TICKET":
        raise ValueError(root.tag)

    def text(name):
        value = root.findtext(name)
        return value.strip() if isinstance(value, str) and value.strip() else None

    moment = None
    if text("ORDERDATE") and text("ORDERTIME"):
        try:
            moment = datetime.strptime(text("ORDERDATE").zfill(8) + text("ORDERTIME").zfill(6), "%d%m%Y%H%M%S")
        except ValueError:
            moment = None
    return {
        "uid": text("UID"),
        "local_number": _int(text("ORDERNUM")),
        "fiscal_number": text("ORDERTAXNUM"),
        "datetime": moment,
        "offline_session_id": text("OFFLINESESSIONID"),
        "offline_seed": text("OFFLINESEED"),
        "error_code": _int(text("ERRORCODE")) or 0,
        "error_text": text("ERRORTEXT"),
    }
