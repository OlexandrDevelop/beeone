# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування», the incoming documents (docs/звітність/медове-стикування.md, «Вхідні документи»): the
documents the suppliers sent to the organization in M.E.Doc become DRAFTS of HiveFirm, as
`ОбработкаВнешнегоСобытияМедка` of «Медова стиковка» 6.58 makes them in 1С/BAF.

The page reads the registry of M.E.Doc through HiveFirm Конектор (`/v1/incoming`) and posts its rows here
(`incoming_list`); for the chosen rows it reads every document (`/v1/read`: the fields of the blank, the tables and the
XML of ДПС) and posts them to `import_documents`:

* ПН (J1201016 / J1211001) and РК (J1201216 / J1211201) → «Incoming Tax Invoice» (`invoice` / `adjustment`); the XML of
  ДПС is read when the connector gives it, the fields of the blank otherwise (N11, N2_11 … TAB1_A13 …, the names of
  `Формирование_НН` / `Формирование_Дод2`);
* «Видаткова накладна» (1С82ВН, 1С82ВН0, 1С82ВНБ, 1С77ВН) → «Purchase Receipt»: the goods into «Запаси», the services
  into «Витрати» (the expense item «Інші витрати»);
* «Акт виконаних робіт» (1С82АВР…, 1САКТ…, 1С77АВР…) → «Purchase Receipt» with the rows in «Витрати»;
* «Рахунок на оплату» (1С82РАХ…) → «Supplier Invoice for Payment».

The supplier is found by ЄДРПОУ / РНОКПП, then by ІПН (created with `create_counterparties`), the contract «З
постачальником» by its number, else the main one (created for the documents that require it), the items by the SKU
of the supplier, our SKU, the code, the exact name (created in the group «Створено з M.E.Doc» with `create_items`).
A document is imported once: «MEDoc Document State» with `direction` = incoming keeps the CardCode of M.E.Doc and the
draft made of it.
"""

import base64
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime

from beeone_app.tax_reporting.medoc_docking import STATE, full_number, num, parse_declar

INVOICE = "Incoming Tax Invoice"
RECEIPT = "Purchase Receipt"
SUPPLIER_INVOICE = "Supplier Invoice for Payment"
INCOMING = "incoming"
ITEM_GROUP = "Створено з M.E.Doc"
EXPENSE_ITEM = "other_expenses"
SUPPLIER_CONTRACT = "with_supplier"
COMMENT = "Завантажено з M.E.Doc (картка {0})"

TAX_INVOICE, ADJUSTMENT, SHIPMENT, ACT, PAYMENT_INVOICE, OTHER = "ПН", "РК", "Накладна", "Акт", "Рахунок", "Інший"
TARGETS = {TAX_INVOICE: INVOICE, ADJUSTMENT: INVOICE, SHIPMENT: RECEIPT, ACT: RECEIPT, PAYMENT_INVOICE: SUPPLIER_INVOICE}
# Doc_type of «Реєстр первинних документів» of M.E.Doc
DOC_TYPES = {10100: TAX_INVOICE, 10101: ADJUSTMENT, 10103: PAYMENT_INVOICE, 10104: ACT, 10105: SHIPMENT,
             10106: OTHER, 10108: OTHER, 10109: OTHER}
DOC_TYPE_TITLES = {10106: "Інший документ", 10108: "Довіреність", 10109: "Договір"}
# the blanks `ОбработкаВнешнегоСобытияМедка` reads with the fields of §3–§5 (NUM, DOCDATE, FIRM_*, SIDE_EDRPOU_K,
# DOCSUM, SUMPDV, TAB1_NOMENKLATURA_NAME, TAB1_A3, TAB1_A5, TAB1_A6 …)
PRIMARY_BLANKS = ((("1С82ВН", "1С77ВН"), SHIPMENT), (("1С82АВР", "1САКТ", "1С77АВР"), ACT), (("1С82РАХ",), PAYMENT_INVOICE))
# the blanks M.E.Doc knows and HiveFirm does not import: (prefix, the kind, the reason)
NOT_IMPORTED = (
    (("1С82АЗ", "1С83АЗ"), OTHER, "Акт звірки — лише для перегляду в M.E.Doc: звірка в HiveFirm формується з обліку"),
    (("102_1", "102_2", "102"), OTHER, "Повернення постачальнику від контрагента не завантажується"),
    (("101",), OTHER, "Повернення від покупця не завантажується"),
    (("JAC_VN", "USV"), SHIPMENT, "Бланк {0} має власні поля, він не завантажується"),
)
RATE_CODES = {"20": 20, "7": 7, "14": 14, "901": 0, "902": 0}
EXEMPT_CODE = "903"
# КСПОВО (4 digits, the column G105_2S of ДПС) → the codes of UOM of HiveFirm (3 digits)
KSPOVO_TO_UOM = {"2009": "796", "0301": "166", "0303": "163", "0306": "168", "0138": "112", "0101": "006"}


class IncomingError(frappe.ValidationError):
    pass


# ---------------------------------------------------------------- the values


class Fields:
    """The fields of a registry row or of a data set of M.E.Doc by name, case-insensitive (the registry gives
    `Doc_type`, the documents of 1C read `DOC_TYPE` …)."""

    def __init__(self, data):
        self.data = {str(k).lower(): v for k, v in (data or {}).items()}

    def get(self, *names):
        for name in names:
            value = self.data.get(name.lower())
            if isinstance(value, str):
                value = value.strip()
            if value not in (None, ""):
                return value
        return None

    def text(self, *names):
        return _text(self.get(*names))

    def number(self, *names):
        return flt(num(self.get(*names)))

    def date(self, *names):
        return _date(self.get(*names))


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        value = int(value)
    return str(value).strip()


def _digits(value):
    return re.sub(r"\D", "", _text(value))


def _edrpou(value):
    """ЄДРПОУ (8 digits) or РНОКПП (10); a number of COM loses the leading zeros of ЄДРПОУ."""
    code = _digits(value)
    return code.zfill(8) if 0 < len(code) < 8 else code


def _date(value):
    """A date of M.E.Doc: a date, "YYYY-MM-DD[THH:MM:SS]", "dd.mm.yyyy" (DOG_DATE), "ddmmyyyy" (ДПС)."""
    if isinstance(value, dict):
        value = value.get("date")
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        return getdate(value)
    text = value.strip()
    match = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if match:
        return getdate(f"{match.group(3)}-{int(match.group(2)):02d}-{int(match.group(1)):02d}")
    if re.match(r"^\d{8}$", text):
        return getdate(f"{text[4:]}-{text[2:4]}-{text[:2]}")
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    return getdate(match.group(1)) if match else None


def _money(value):
    return round(flt(value), 2)


def _blank_key(char_code):
    """The CharCode with the Latin «C» of «1C82…» written as the Cyrillic one of M.E.Doc."""
    code = _text(char_code).upper()
    return re.sub(r"^1C", "1С", code)


# ---------------------------------------------------------------- the registry


def classify(fields, char_code=None):
    """{kind, importable, reason, char_code, doc_type} of a row of the registry (or of the answer of /v1/read)."""
    char = _blank_key(char_code or fields.text("CharCode", "Char_Code", "Char_code"))
    doc_type = cint(fields.get("Doc_type", "DocType", "Doc_Type"))
    out = {"char_code": char, "doc_type": doc_type, "kind": DOC_TYPES.get(doc_type, OTHER), "importable": False,
           "reason": None}
    if re.match(r"^[JF]12[01]10", char):
        out.update(kind=TAX_INVOICE, importable=True)
    elif re.match(r"^[JF]12[01]12", char):
        out.update(kind=ADJUSTMENT, importable=True)
    elif any(char.startswith(prefixes) for prefixes, _kind in PRIMARY_BLANKS):
        out.update(kind=next(kind for prefixes, kind in PRIMARY_BLANKS if char.startswith(prefixes)), importable=True)
    elif any(char.startswith(prefixes) for prefixes, _kind, _reason in NOT_IMPORTED):
        _prefixes, kind, reason = next(x for x in NOT_IMPORTED if char.startswith(x[0]))
        out.update(kind=kind, reason=reason.format(char))
    elif char:
        # a blank of its own (a custom template of the supplier): the fields are not the ones of §3–§5
        out["reason"] = "Бланк {0} не завантажується в HiveFirm".format(char)
        out["importable"] = out["kind"] in (TAX_INVOICE, ADJUSTMENT)
    elif out["kind"] in TARGETS:
        out["importable"] = True
    else:
        out["reason"] = "{0} не завантажується в HiveFirm".format(DOC_TYPE_TITLES.get(doc_type, "Документ"))
    if out["importable"]:
        out["reason"] = None
    return out


def _codes(organization):
    """The organization and its codes: ЄДРПОУ / РНОКПП and ІПН платника ПДВ."""
    if not organization:
        frappe.throw(_("Виберіть організацію"))
    frappe.has_permission("Organization", doc=organization, throw=True)
    org = frappe.db.get_value("Organization", organization, ["name", "title", "edrpou", "rnokpp", "vat_number"],
                              as_dict=True)
    if not org:
        frappe.throw(_("Організації {0} немає").format(organization))
    org.ids = {c for c in (_edrpou(org.edrpou), _digits(org.rnokpp)) if c}
    org.ipn = _digits(org.vat_number)
    org.codes = org.ids | ({org.ipn} if org.ipn else set())
    return org


def is_incoming(fields, org):
    """The row of the registry is an incoming document of the organization.

    `Doc_move`: 1 — outgoing (`GetPrimaryReestr(…, 1, …)` of «Медова стиковка» lists the own ПН); 0 — incoming by the
    instruction of the registry, 2 — incoming of the queries of the statuses (`DOC_MOVE = 2` of the incoming ПН). The
    firm of the row (`Firm_EDRPOU`), when given, is the organization; the sender (`Sender`), when it is a code, is not
    the organization. Without `Doc_move` the row is incoming only when the sender is the partner."""
    firm = _edrpou(fields.get("Firm_EDRPOU", "FirmEDRPOU", "Firm_Edrpou"))
    if firm and firm not in org.codes:
        return False
    partner = {c for c in (_edrpou(fields.get("Partner_EDRPOU", "PartnerEDRPOU")),
                           _digits(fields.get("Partner_IPN", "Patrner_IPN", "PartnerIPN"))) if c}
    if partner and partner <= org.codes:
        return False
    sender = _digits(fields.get("Sender", "Sender_EDRPOU"))
    if sender and (sender in org.codes or _edrpou(sender) in org.codes):
        return False
    move = fields.get("Doc_move", "DocMove", "Doc_Move", "Move")
    if move is not None and _digits(move) != "":
        return cint(move) in (0, 2)
    return bool(sender and (sender in partner or _edrpou(sender) in partner))


def _imported(organization, card_codes):
    """{card_code: {doctype, name}} of the documents imported before (a deleted draft is not imported any more)."""
    out = {}
    codes = [c for c in card_codes if c]
    if not codes:
        return out
    for row in frappe.get_all(STATE, filters={"direction": INCOMING, "organization": organization,
                                              "medoc_card_code": ["in", codes]},
                              fields=["name", "reference_doctype", "reference_name", "medoc_card_code"],
                              order_by="creation desc"):
        if row.medoc_card_code in out:
            continue
        if frappe.db.exists(row.reference_doctype, row.reference_name):
            out[row.medoc_card_code] = {"doctype": row.reference_doctype, "name": row.reference_name}
    return out


def _party_by_codes(edrpou, ipn):
    for field, code in (("edrpou", edrpou), ("itn", ipn)):
        if not code:
            continue
        found = frappe.get_all("Counterparty", filters={field: code, "is_group": 0, "deletion_mark": 0},
                               fields=["name", "counterparty_name"], order_by="creation asc", limit=1)
        if found:
            return found[0]
    return None


# «Status» of the registry of primary documents (the COM manual of M.E.Doc, GetPrimaryReestr) — not the send status
REGISTRY_STATUSES = {0: "Готується", 1: "Відправлено в ДПС", 2: "Доставлено в ДПС", 3: "Відхилено в ДПС",
                     4: "Прийнято в ДПС", 5: "Відправлено контрагенту", 6: "Доставлено контрагенту",
                     7: "Затверджено контрагентом", 8: "Отриманий", 9: "Відхилено контрагентом"}


def _status_text(value):
    if value is None or _digits(value) == "":
        return _text(value)
    return REGISTRY_STATUSES.get(cint(value), _text(value))


@frappe.whitelist()
def incoming_list(organization, rows):
    """The incoming documents of the organization among the rows of the registry of M.E.Doc (`/v1/incoming`)."""
    org = _codes(organization)
    rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
    found = []
    for row in rows or []:
        fields = Fields(row)
        if is_incoming(fields, org):
            found.append((row, fields))
    imported = _imported(org.name, [_text(f.get("CardCode", "Card_Code")) for _r, f in found])
    out = []
    for row, f in found:
        info = classify(f)
        card = _text(f.get("CardCode", "Card_Code"))
        edrpou = _edrpou(f.get("Partner_EDRPOU", "PartnerEDRPOU"))
        ipn = _digits(f.get("Partner_IPN", "Patrner_IPN", "PartnerIPN"))
        party = _party_by_codes(edrpou, ipn)
        day = f.date("Doc_Date", "DocDate", "Doc_date")
        total = f.get("Docsum", "Doc_sum", "DocSum", "Summa", "Sum", "Allsum", "Total")
        vat = f.get("Vatsum", "Vat_sum", "VatSum", "Sumpdv")
        out.append({
            "card_code": card, "char_code": info["char_code"], "kind": info["kind"],
            "importable": info["importable"], "reason": info["reason"],
            "target_doctype": TARGETS.get(info["kind"]) if info["importable"] else None,
            "number": f.text("Doc_num", "DocNum", "Doc_Num"), "date": str(day) if day else "",
            "party": party.counterparty_name if party else (f.text("Partner_name", "PartnerName", "Partner_Name",
                                                                   "Partner") or None),
            "counterparty": party.name if party else None,
            "edrpou": edrpou or ipn, "vat": _money(num(vat)) if vat is not None else None,
            "total": _money(num(total)) if total is not None else None,
            "status_text": _status_text(f.get("Status", "Send_status")),
            "reg_num": f.text("Reg_num", "RegNum", "Reg_Num") or None,
            "imported": imported.get(card), "row": row,
        })
    out.sort(key=lambda r: (r["date"], r["number"], r["card_code"]))
    return {"rows": out}


# ---------------------------------------------------------------- the references


def _setting(name):
    from beeone_app.company.settings import get_setting

    return get_setting(name)


def _counterparty(org, seller, options, notes):
    """The supplier by ЄДРПОУ / РНОКПП, then by ІПН; created with `create_counterparties`."""
    edrpou, ipn, name = seller["edrpou"], seller["ipn"], seller["name"]
    if not (edrpou or ipn):
        raise IncomingError(_("У документі немає ЄДРПОУ постачальника"))
    if (edrpou and edrpou in org.ids) or (ipn and ipn == org.ipn):
        raise IncomingError(_("Постачальник документа — сама організація {0}").format(org.title))
    found = _party_by_codes(edrpou, ipn)
    if found:
        return found.name
    if not options["create_counterparties"]:
        raise IncomingError(_("Контрагента з ЄДРПОУ {0} немає").format(edrpou or ipn))
    frappe.has_permission("Counterparty", "create", throw=True)
    code = edrpou or ipn
    kind = "legal_entity" if len(code) == 8 else "sole_proprietor"
    title = (name or _("Контрагент {0}").format(code)).strip()
    doc = frappe.get_doc({
        "doctype": "Counterparty", "counterparty_name": title[:140], "full_name": title[:140],
        "counterparty_kind": kind, "is_supplier": 1, "edrpou": code if len(code) in (8, 10) else None,
        "itn": ipn if len(ipn) in (10, 12) else None,
    }).insert()
    notes.append(_("створено контрагента {0}").format(doc.counterparty_name))
    return doc.name


def _contract(org, counterparty, number, day, doc_date, required, options, notes):
    """The contract «З постачальником» of the organization: by the number (and the date), else the main one; a new one
    with the number of the document, or «Основний договір» when the document needs a contract and there is none."""
    from beeone_app.core.head_defaults import main_contract

    filters = {"counterparty": counterparty, "organization": org.name, "contract_kind": SUPPLIER_CONTRACT,
               "deletion_mark": 0}
    if number:
        found = frappe.get_all("Counterparty Contract", filters={**filters, "contract_number": number},
                               fields=["name", "contract_date"], order_by="creation asc")
        exact = [c.name for c in found if day and c.contract_date and getdate(c.contract_date) == day]
        if exact or found:
            return (exact or [found[0].name])[0]
    main = main_contract({"counterparty": counterparty, "organization": org.name}, SUPPLIER_CONTRACT)
    if main and not (number and required and options["create_counterparties"]):
        return main
    if not required:
        return main
    if not options["create_counterparties"]:
        raise IncomingError(_("Немає договору з постачальником {0} для організації {1}").format(
            frappe.db.get_value("Counterparty", counterparty, "counterparty_name"), org.title))
    frappe.has_permission("Counterparty Contract", "create", throw=True)
    currency = _setting("accounting_currency")
    title = _("№ {0} від {1}").format(number, (day or doc_date).strftime("%d.%m.%Y")) if number else _("Основний договір")
    doc = frappe.get_doc({
        "doctype": "Counterparty Contract", "counterparty": counterparty, "organization": org.name,
        "contract_kind": SUPPLIER_CONTRACT, "contract_number": number or None, "contract_name": title,
        "contract_date": day or doc_date, "settlement_currency": currency, "settlement_mode": "by_contract",
    }).insert()
    notes.append(_("створено договір {0}").format(title))
    return doc.name


def _vat_rate(percent, exempt=False):
    """The VAT Rate of the percent (taxable), or the rate «Без ПДВ»."""
    if exempt:
        from beeone_app.purchases.form_common import exempt_vat_rate

        return exempt_vat_rate()
    found = frappe.get_all("VAT Rate", filters={"vat_kind": "taxable", "rate": flt(percent), "disabled": 0},
                           pluck="name", order_by="creation asc", limit=1)
    if not found:
        raise IncomingError(_("Ставки ПДВ {0}% немає").format(_text(percent)))
    return found[0]


def _nearest_rate(percent):
    """ПолучитьМассивСтавокНДС: the rate of the totals of the document (> 16 → 20, 10–16 → 14, 2–10 → 7, else 0)."""
    if percent > 16:
        return 20
    if percent > 10:
        return 14
    if percent > 2:
        return 7
    return 0 if percent >= 0 else 20


def _uom(text, code, create, notes):
    """UOM by the code (КСПОВО of M.E.Doc or ours), by the name or the symbol; created with `create_items`."""
    code = _digits(code)
    if (text or "").strip().lower().rstrip(".") == "грн":
        # the unit of the services of 1C («грн.»): not a unit of measure, the piece is taken
        text, code = "", ""
    for candidate in filter(None, (KSPOVO_TO_UOM.get(code.zfill(4)) if code else None, code)):
        found = frappe.db.get_value("UOM", {"code": candidate}, "name")
        if found:
            return found
    name = (text or "").strip()
    for candidate in filter(None, (name, name.rstrip("."))):
        found = frappe.db.get_value("UOM", {"uom_name": candidate}, "name") or frappe.db.get_value(
            "UOM", {"symbol": candidate}, "name")
        if found:
            return found
    if not name:
        found = frappe.db.get_value("UOM", {"code": "796"}, "name")
        if found:
            return found
        name = "шт"
    if not create:
        raise IncomingError(_("Одиниці виміру «{0}» немає").format(name))
    frappe.has_permission("UOM", "create", throw=True)
    doc = frappe.get_doc({"doctype": "UOM", "uom_name": name[:140], "symbol": name[:20]}).insert()
    notes.append(_("створено одиницю виміру {0}").format(name))
    return doc.name


def _item_group():
    found = frappe.db.get_value("Item", {"is_group": 1, "item_name": ITEM_GROUP}, "name")
    if found:
        return found
    return frappe.get_doc({"doctype": "Item", "is_group": 1, "item_name": ITEM_GROUP}).insert().name


def _find_item(line, counterparty):
    article, code, name = line["article"], line["code"], line["name"]
    if article:
        found = frappe.get_all("Counterparty Item Price", filters={"counterparty": counterparty, "supplier_sku": article},
                               pluck="item", order_by="period desc", limit=1)
        if found:
            return found[0]
    candidates = []
    if article:
        candidates.append({"sku": article})
    if code:
        candidates.append({"item_code": code})
    if name:
        candidates += [{"item_name": name}, {"full_name": name}]
    for filters in candidates:
        found = frappe.get_all("Item", filters={**filters, "is_group": 0, "disabled": 0}, pluck="name",
                               order_by="creation asc", limit=1)
        if found:
            return found[0]
    return None


def _item(line, counterparty, service, vat_rate, options, notes):
    """(item, uom_doctype, uom, conversion_factor) of a row; the item is created with `create_items`."""
    item = _find_item(line, counterparty)
    if item:
        stock_uom = frappe.db.get_value("Item", item, "stock_uom")
        if line["unit"] or line["unit_code"]:
            try:
                uom = _uom(line["unit"], line["unit_code"], False, notes)
            except IncomingError:
                uom = None
            if uom and uom != stock_uom:
                own = frappe.db.get_value("Item UOM", {"item": item, "uom": uom, "disabled": 0},
                                          ["name", "conversion_factor"], as_dict=True)
                if own:
                    return item, "Item UOM", own.name, flt(own.conversion_factor) or 1
                notes.append(_("рядок {0}: одиниця «{1}» замінена на базову").format(line["idx"], line["unit"]))
        return item, "UOM", stock_uom, 1
    if not line["name"]:
        raise IncomingError(_("Рядок {0}: немає найменування").format(line["idx"]))
    if not options["create_items"]:
        raise IncomingError(_("Рядок {0}: номенклатури «{1}» немає").format(line["idx"], line["name"]))
    frappe.has_permission("Item", "create", throw=True)
    uom = _uom(line["unit"], line["unit_code"], True, notes)
    doc = frappe.get_doc({
        "doctype": "Item", "item_name": line["name"][:140], "full_name": line["name"], "parent_item": _item_group(),
        "item_type": "service" if service else "stock", "stock_uom": uom, "vat_rate": vat_rate,
    }).insert()
    notes.append(_("створено номенклатуру {0}").format(doc.item_name))
    return doc.name, "UOM", uom, 1


def _warehouse_and_department():
    def user_default(field):
        return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)

    def first(unit_type):
        found = frappe.get_all("Business Unit", filters={"unit_type": unit_type, "is_group": 0, "deletion_mark": 0},
                               pluck="name", order_by="creation asc", limit=1)
        return found[0] if found else None

    warehouse = user_default("warehouse") or _setting("default_warehouse") or first("warehouse")
    department = user_default("department") or _setting("default_department") or first("department")
    if not warehouse:
        raise IncomingError(_("Немає складу: вкажіть основний склад у налаштуваннях користувача"))
    if not department:
        raise IncomingError(_("Немає підрозділу: вкажіть основний підрозділ у налаштуваннях користувача"))
    return warehouse, department


# ---------------------------------------------------------------- ПН and РК


def _declaration(xml):
    """(head, body, rows) of the XML of ДПС of /v1/read (BASE64; a signed container keeps the XML inside), or None."""
    if not xml:
        return None
    try:
        raw = base64.b64decode(xml)
    except (ValueError, TypeError):
        return None
    start = raw.find(b"<?xml")
    start = start if start >= 0 else raw.find(b"<DECLAR")
    end = raw.rfind(b"</DECLAR>")
    if start < 0 or end < 0:
        return None
    data = raw[start:end + len(b"</DECLAR>")]
    if not data.startswith(b"<?xml"):
        data = b'<?xml version="1.0" encoding="windows-1251"?>' + data
    try:
        return parse_declar(data)
    except Exception:  # noqa: BLE001 — not an XML of ДПС: the fields of the blank are read instead
        return None


def _tax_from_xml(head, body, rows):
    adjustment = str(head.get("C_DOC_SUB") or "").endswith("12")
    out = {
        "kind": ADJUSTMENT if adjustment else TAX_INVOICE,
        "number": full_number(body, "HNUM", "HNUM1", "HNUM2"), "date": _date(body.get("HFILL")),
        "seller": {"name": body.get("HNAMESEL") or "", "edrpou": _edrpou(body.get("HTINSEL")),
                   "ipn": _digits(body.get("HKSEL"))},
        "buyer": {"ipn": _digits(body.get("HKBUY")), "edrpou": _edrpou(body.get("HTINBUY"))},
        "source_number": full_number(body, "HPODNUM", "HPODNUM1", "HPODNUM2") if adjustment else None,
        "source_date": _date(body.get("HPODFILL")) if adjustment else None,
        "lines": [],
    }
    for idx, r in enumerate(rows, 1):
        if adjustment:
            qty, price = r.get("G5") or r.get("G8"), r.get("G6") or r.get("G7")
        else:
            qty, price = r.get("G5"), r.get("G6")
        out["lines"].append({
            "idx": idx, "name": r.get("G3S") or "", "uktzed": r.get("G4") or r.get("G33") or "",
            "qty": flt(num(qty)), "price": flt(num(price)), "rate_code": _text(r.get("G008")),
            "base": _money(num(r.get("G010"))), "vat": num(r["G11_10"]) if r.get("G11_10") not in (None, "") else None,
        })
    return out


def _tax_from_blank(kind, main, table):
    adjustment = kind == ADJUSTMENT
    m = Fields(main)
    values = {k: m.text(k) for k in ("N2_11", "N2_12", "N2_13", "N1_11", "N1_12", "N1_13")}
    out = {
        "kind": kind,
        "number": full_number(values, "N1_11", "N1_12", "N1_13") if adjustment
        else full_number(values, "N2_11", "N2_12", "N2_13"),
        "date": m.date("N15", "N12") if adjustment else m.date("N11"),
        "seller": {"name": m.text("FIRM_NAME"), "edrpou": _edrpou(m.get("FIRM_EDRPOU", "EDRPOU")),
                   "ipn": _digits(m.get("FIRM_INN"))},
        "buyer": {"ipn": _digits(m.get("N4")), "edrpou": _edrpou(m.get("EDR_POK"))},
        "source_number": full_number(values, "N2_11", "N2_12", "N2_13") if adjustment else None,
        "source_date": m.date("N2") if adjustment else None,
        "contract": (m.text("N81"), m.date("N82")),
        "lines": [],
    }
    for idx, row in enumerate(table or [], 1):
        r = Fields(row)
        if adjustment:
            line = {"name": r.text("TAB1_A3"), "uktzed": r.text("TAB1_A31", "TAB1_A33"),
                    "qty": r.number("TAB1_A5", "TAB1_A8"), "price": r.number("TAB1_A6", "TAB1_A7"),
                    "rate_code": r.text("TAB1_A011"), "base": _money(r.number("TAB1_A013")),
                    "vat": r.get("TAB1_A020", "TAB1_A014")}
        else:
            line = {"name": r.text("TAB1_A13"), "uktzed": r.text("TAB1_A131", "TAB1_A133"),
                    "qty": r.number("TAB1_A15"), "price": r.number("TAB1_A16"), "rate_code": r.text("TAB1_A8"),
                    "base": _money(r.number("TAB1_A10")), "vat": r.get("TAB1_A20", "TAB1_A11")}
        line["vat"] = num(line["vat"]) if line["vat"] is not None else None
        out["lines"].append({"idx": idx, **line})
    return out


def _registration(fields, main):
    """(the number, the date) of the registration in ЄРПН: REG_NUM of the registry, DPA_REG_TIME / SEND_DPA_DATE."""
    m = Fields(main)
    number = fields.text("Reg_num", "RegNum", "Reg_Num", "Reg_number") or m.text("REG_NUM", "DPA_REG_NUM", "REGNUM")
    day = m.date("DPA_REG_TIME", "SEND_DPA_DATE", "REG_DATE") or fields.date(
        "Reg_date", "RegDate", "Reg_Date", "Dpa_reg_time", "Dpa_reg_date", "Reg_time")
    return number, day


def _check_buyer(doc, org):
    buyer = doc["buyer"]
    if buyer["ipn"] and org.ipn and buyer["ipn"] != org.ipn:
        raise IncomingError(_("Документ виписано на ІПН {0}, а не на організацію {1}").format(buyer["ipn"], org.title))
    if buyer["edrpou"] and org.ids and buyer["edrpou"] not in org.ids:
        raise IncomingError(_("Документ виписано на ЄДРПОУ {0}, а не на організацію {1}").format(
            buyer["edrpou"], org.title))


def import_tax_document(org, card, fields, data, info, options):
    """«Incoming Tax Invoice» (a draft) of an incoming ПН / РК."""
    frappe.has_permission(INVOICE, "create", throw=True)
    declaration = _declaration(data.get("xml"))
    tables = data.get("tables") or {}
    doc = _tax_from_xml(*declaration) if declaration else _tax_from_blank(info["kind"], data.get("main"),
                                                                           tables.get("TAB1"))
    title = _("ПН") if doc["kind"] == TAX_INVOICE else _("РК")
    if not doc["number"] or not doc["date"]:
        raise IncomingError(_("У документі немає номера або дати"))
    _check_buyer(doc, org)
    reg_number, reg_date = _registration(fields, data.get("main"))
    if not reg_number or not reg_date:
        raise IncomingError(_("{0} № {1} від {2} не зареєстрована в ЄРПН (немає номера або дати реєстрації): вхідна "
                              "ПН створюється лише за зареєстрованою").format(title, doc["number"],
                                                                               doc["date"].strftime("%d.%m.%Y")))
    notes = []
    items, skipped = [], 0
    for line in doc["lines"]:
        if line["rate_code"] == EXEMPT_CODE:
            skipped += 1
            continue
        if line["rate_code"] not in RATE_CODES:
            raise IncomingError(_("Рядок {0}: невідомий код ставки ПДВ «{1}»").format(line["idx"], line["rate_code"]))
        percent = RATE_CODES[line["rate_code"]]
        vat = line["vat"] if line["vat"] is not None else line["base"] * percent / 100
        items.append({"item_description": line["name"] or _("Рядок {0}").format(line["idx"]),
                      "uktzed_code": (line["uktzed"] or "")[:140], "qty": line["qty"], "price": line["price"],
                      "vat_rate": _vat_rate(percent), "base": line["base"], "vat_amount": _money(vat)})
    if not items:
        raise IncomingError(_("У {0} немає рядків з ПДВ: податкового кредиту вона не дає").format(title))
    if skipped:
        notes.append(_("пропущено рядків без ПДВ (903): {0}").format(skipped))
    counterparty = _counterparty(org, doc["seller"], options, notes)
    number, day = doc.get("contract") or (Fields(data.get("main")).text("N81"), Fields(data.get("main")).date("N82"))
    contract = _contract(org, counterparty, number, day, doc["date"], False, options, notes)
    values = {
        "doctype": INVOICE, "operation_kind": "adjustment" if doc["kind"] == ADJUSTMENT else "invoice",
        "posting_date": reg_date, "organization": org.name, "counterparty": counterparty, "contract": contract,
        "supplier_invoice_number": doc["number"], "supplier_invoice_date": doc["date"],
        "erpn_reg_number": reg_number, "erpn_reg_date": reg_date, "credit_kind": "full",
        "currency": _setting("accounting_currency"), "exchange_rate": 1, "comment": _(COMMENT).format(card),
        "items": items,
    }
    if doc["kind"] == ADJUSTMENT:
        values["source_invoice_number"] = doc["source_number"]
    return frappe.get_doc(values).insert(), notes


# ---------------------------------------------------------------- накладна, акт, рахунок


def _primary(char, main, table):
    m = Fields(main)
    out = {
        "number": m.text("NUM"), "date": m.date("DOCDATE"),
        "seller": {"name": m.text("FIRM_NAME"), "edrpou": _edrpou(m.get("FIRM_EDRPOU")),
                   "ipn": _digits(m.get("FIRM_INN"))},
        "buyer": {"ipn": "", "edrpou": _edrpou(m.get("SIDE_EDRPOU_K"))},
        "contract": (m.text("DOG_NUM"), m.date("DOG_DATE")),
        "total": m.number("DOCSUM"), "vat": m.number("SUMPDV"), "lines": [],
    }
    for idx, row in enumerate(table or [], 1):
        r = Fields(row)
        name = r.text("TAB1_NOMENKLATURA_NAME", "TAB1_NOMENKLATURA_NAME1")
        amount, qty, price = r.number("TAB1_A6"), r.number("TAB1_A3"), r.number("TAB1_A5")
        if not name and not amount:
            continue
        rate = r.get("TAB1_STAVKAPDV")
        out["lines"].append({
            "idx": idx, "name": name, "article": r.text("TAB1_NOMENKLATURA_NUM"),
            "code": r.text("TAB1_NOMENKLATURA_CODE", "TAB1_KOD"),
            "unit": r.text("TAB1_NOMENKLATURA_CHARCODEUMEASURE"), "unit_code": r.text("TAB1_NOMENKLATURA_NUMHBUMEASURE"),
            "qty": qty, "price": price, "amount": _money(amount),
            "rate": flt(_digits(rate)) if rate is not None and _digits(rate) else None,
            "vat": r.get("TAB1_SUMPDV"), "service": r.text("TAB1_T").upper() in ("П", "P"),
        })
    return out


def _vat_mode(char, doc):
    """(vat_taxation, amount_includes_vat, the rate of the document) of the totals and the blank: «Б» is without VAT,
    «0» has the amounts without VAT (`СуммаВключаетНДС = Ложь`); the sums of the rows against DOCSUM decide first."""
    lines = doc["lines"]
    vat_of_lines = sum(abs(flt(num(line["vat"]))) for line in lines if line["vat"] is not None)
    if char.endswith("Б") or (not doc["vat"] and not vat_of_lines and not any(line["rate"] for line in lines)):
        return "not_taxable", 0, 0
    amounts = sum(line["amount"] for line in lines)
    tolerance = 0.01 * len(lines) + 0.01
    total, vat = doc["total"], doc["vat"]
    if total and abs(amounts - total) <= tolerance:
        includes = 1
    elif total and abs(amounts - (total - vat)) <= tolerance:
        includes = 0
    else:
        includes = 0 if char.endswith("0") else 1
    base = total - vat if total else 0
    return "taxable", includes, _nearest_rate(vat / base * 100) if base else 20


def _row_amounts(line, taxation, includes, percent):
    qty, price, amount = line["qty"], line["price"], line["amount"]
    if not qty:
        qty, price = 1, amount
    if not amount:
        amount = _money(qty * price)
    if abs(amount - round(qty * price, 2)) > 0.005 * max(abs(qty), 1.0) + 0.01:
        price = round(amount / qty, 2)
    if taxation != "taxable":
        vat, total = 0, amount
    else:
        given = line["vat"]
        if given is not None and _digits(given):
            vat = _money(num(given))
        else:
            vat = _money(amount * percent / (100 + percent) if includes else amount * percent / 100)
        total = amount if includes else _money(amount + vat)
    return {"qty": qty, "price": price, "amount": amount, "vat_amount": vat, "total": total}


def import_primary_document(org, card, fields, data, info, options):
    """«Purchase Receipt» / «Supplier Invoice for Payment» (a draft) of an incoming накладна, акт, рахунок."""
    kind, char = info["kind"], info["char_code"]
    doctype = TARGETS[kind]
    frappe.has_permission(doctype, "create", throw=True)
    doc = _primary(char, data.get("main"), (data.get("tables") or {}).get("TAB1"))
    if not doc["number"] or not doc["date"]:
        raise IncomingError(_("У документі немає номера або дати"))
    _check_buyer(doc, org)
    if not doc["lines"]:
        raise IncomingError(_("У документі немає рядків"))
    notes = []
    counterparty = _counterparty(org, doc["seller"], options, notes)
    number, day = doc["contract"]
    contract = _contract(org, counterparty, number, day, doc["date"], True, options, notes)
    taxation, includes, document_rate = _vat_mode(char, doc)
    exempt = _vat_rate(0, exempt=True) if taxation != "taxable" else None
    inventory, expenses = [], []
    expense_item = None
    for line in doc["lines"]:
        percent = line["rate"] if line["rate"] is not None else document_rate
        vat_rate = exempt or _vat_rate(percent)
        service = kind == ACT or line["service"]
        item_vat_rate = vat_rate if not exempt else (_first_rate(20) or exempt)
        item, uom_doctype, uom, factor = _item(line, counterparty, service, item_vat_rate, options, notes)
        amounts = _row_amounts(line, taxation, includes, percent)
        item_type = frappe.db.get_value("Item", item, "item_type")
        if doctype == RECEIPT and item_type in ("service", "work"):
            if expense_item is None:
                expense_item = frappe.db.get_value("Income Expense Item", {"predefined_id": EXPENSE_ITEM}, "name")
                if not expense_item:
                    raise IncomingError(_("Немає статті витрат «Інші витрати»"))
            expenses.append({"expense_item": item, "income_expense_item": expense_item, "vat_rate": vat_rate,
                             "content": line["name"] or None, **amounts})
        elif item_type in ("stock",) or (doctype == SUPPLIER_INVOICE and item_type in ("service", "work")):
            inventory.append({"item": item, "uom_doctype": uom_doctype, "uom": uom, "conversion_factor": factor,
                              "vat_rate": vat_rate, **amounts,
                              **({"supplier_sku": line["article"] or None} if doctype == RECEIPT
                                 else {"content": line["name"] if service else None})})
        else:
            raise IncomingError(_("Рядок {0}: номенклатура «{1}» не може бути в документі {2}").format(
                line["idx"], line["name"], _(doctype)))
    values = {
        "doctype": doctype, "posting_date": doc["date"], "supplier_number": doc["number"][:140],
        "supplier_date": doc["date"], "organization": org.name, "counterparty": counterparty, "contract": contract,
        "currency": frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
        or _setting("accounting_currency"),
        "exchange_rate": 1, "exchange_multiplicity": 1, "amount_includes_vat": includes, "vat_taxation": taxation,
        "comment": _(COMMENT).format(card), "inventory": inventory,
    }
    if doctype == RECEIPT:
        values["warehouse"], values["department"] = _warehouse_and_department()
        values.update(operation_kind="from_supplier", expenses=expenses)
    else:
        from beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_basis import due_date

        values["due_date"] = due_date(contract, str(doc["date"]))
    return frappe.get_doc(values).insert(), notes


def _first_rate(percent):
    found = frappe.get_all("VAT Rate", filters={"vat_kind": "taxable", "rate": percent, "disabled": 0}, pluck="name",
                           limit=1)
    return found[0] if found else None


# ---------------------------------------------------------------- the import


def _save_state(org, card, fields, doc):
    status = fields.get("Status", "Send_status")
    state = frappe.get_doc({
        "doctype": STATE, "reference_doctype": doc.doctype, "reference_name": doc.name, "organization": org.name,
        "direction": INCOMING, "medoc_card_code": card,
        "medoc_id": fields.text("Exdoc_ID", "ExDocID", "Exdoc_Id")[:40] or None,
        "transferred_by": frappe.session.user, "status_checked_at": now_datetime(),
        "send_status": cint(status) if status is not None and _digits(status) else None,
    })
    state.flags.ignore_permissions = True
    state.insert()


def import_one(org, entry, options):
    """The draft of one document of M.E.Doc: (doctype, name, notes)."""
    card = _text(entry.get("card_code"))
    row = entry.get("row") or {}
    data = entry.get("data") or {}
    if isinstance(row, str):
        row = frappe.parse_json(row)
    if isinstance(data, str):
        data = frappe.parse_json(data)
    fields = Fields(row)
    card = card or _text(fields.get("CardCode", "Card_Code"))
    if not card:
        raise IncomingError(_("Немає коду документа M.E.Doc"))
    if row and not is_incoming(fields, org):
        raise IncomingError(_("Це не вхідний документ організації {0}").format(org.title))
    done = _imported(org.name, [card]).get(card)
    if done:
        raise IncomingError(_("Документ уже завантажено: {0} {1}").format(_(done["doctype"]), done["name"]))
    info = classify(fields, data.get("char_code"))
    if not info["importable"]:
        raise IncomingError(_(info["reason"] or "Документ не завантажується в HiveFirm"))
    if info["kind"] in (TAX_INVOICE, ADJUSTMENT):
        doc, notes = import_tax_document(org, card, fields, data, info, options)
    else:
        doc, notes = import_primary_document(org, card, fields, data, info, options)
    _save_state(org, card, fields, doc)
    return doc.doctype, doc.name, notes


@frappe.whitelist(methods=["POST"])
def import_documents(organization, documents, create_counterparties=1, create_items=1):
    """Drafts of the documents of M.E.Doc: `documents` = [{card_code, row (of /v1/incoming), data (of /v1/read)}].
    One document that fails is rolled back and listed; the others go on."""
    from beeone_app.tax_reporting.medoc_export import _error_text

    org = _codes(organization)
    documents = frappe.parse_json(documents) if isinstance(documents, str) else documents
    options = {"create_counterparties": bool(cint(create_counterparties)), "create_items": bool(cint(create_items))}
    results = []
    for number, entry in enumerate(documents or []):
        card = _text((entry or {}).get("card_code"))
        savepoint = f"medoc_incoming_{number}"
        frappe.db.savepoint(savepoint)
        try:
            doctype, name, notes = import_one(org, entry or {}, options)
        except Exception as exc:  # noqa: BLE001 — a failure of a document is its result, not of the whole import
            frappe.db.rollback(save_point=savepoint)
            if not isinstance(exc, (frappe.ValidationError, frappe.PermissionError)):
                frappe.log_error(title=f"M.E.Doc вхідний документ {card}")
            results.append({"card_code": card, "ok": False, "doctype": None, "name": None,
                            "message": _error_text(exc)})
        else:
            frappe.db.release_savepoint(savepoint)
            results.append({"card_code": card, "ok": True, "doctype": doctype, "name": name,
                            "message": "; ".join(notes)})
        frappe.clear_messages()
    return {"results": results}
