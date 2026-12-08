# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Медове стикування» of the primary documents (docs/звітність/медове-стикування.md, «Первинні документи»): the
shipments, the acts, the invoices for payment, the acts of reconciliation and the returns as the blanks of «Реєстр
первинних документів» of M.E.Doc, field by field as «Медова стиковка» 6.58 fills them for BAF/УТП
(`Формирование_РасхНакл`, `Формирование_Акт`, `Формирование_Счет`, `Формирование_АктаСверки`,
`Формирование_ВозвратТоваровОтПокупателя`, `Формирование_ВозвратТоваровПоставщику`).

A field whose source BeeOne does not keep (the VAT certificate, the proxy, «Отримав» of the buyer …) is not sent:
M.E.Doc leaves it empty, nothing is made up. The payload goes by `pd.OpenOrCreateDocument` of the connector
(`kind: "primary"`); the states are the ones of `medoc_docking` («MEDoc Document State»).
"""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.medoc_docking import medoc_id, states
from beeone_app.tax_reporting.medoc_export import MedocExportError

SERVICE_TYPES = ("service", "work", "operation")
MONEY_UNIT = "грн."
CODE_EDRPOU, CODE_DRFO = "код за ЄДРПОУ", "код за ДРФО"
ORDER_KIND = "Замовлення покупця"  # ОпределитьДокументРасчетов of a customer order
DISAGREEMENT = "В результаті звірення виявлена розбіжність інформації про стан розрахунків у розмірі"


# ---------------------------------------------------------------- the values


def _n(value, digits=6):
    """A number of the blank: an integral value as int (VT_I4), else float (VT_R8), without the float noise."""
    value = round(flt(value), digits)
    return int(value) if value == int(value) else value


def _date(value):
    return {"date": str(getdate(value))} if value else None


def _text_date(value):
    """Формат(Дата, "ДЛФ = Д"): dd.MM.yyyy."""
    return getdate(value).strftime("%d.%m.%Y") if value else ""


def _clean(values):
    return {k: v for k, v in values.items() if v is not None and v != ""} if values else {}


def _keep_empty(values, *fields):
    """_clean, but the given fields stay as "" (the processing writes "" into them deliberately)."""
    out = _clean(values)
    out.update({f: values[f] if values.get(f) is not None else "" for f in fields if f in values})
    return out


def print_number(doc):
    """ОбщегоНазначения.ПолучитьНомерНаПечать: the number without the prefix of the organization (as printed)."""
    from beeone_app.inventory.storekeeper_prints import number_for_print

    return number_for_print(doc)


def number_without_zeros(doc):
    """ПолучитьНомерБезНулей: the printed number; longer than 15 — the right 15 without the leading zeros."""
    number = (print_number(doc) or "").strip()
    return number[-15:].lstrip("0") if len(number) > 15 else number


# ---------------------------------------------------------------- the requisites (СведенияОЮрФизЛице)


def _account(name):
    """{iban, bank, mfo} of a Bank Account."""
    if not name:
        return {}
    account = frappe.db.get_value("Bank Account", name, ["iban", "bank"], as_dict=True) or {}
    bank = (frappe.db.get_value("Bank", account.get("bank"), ["title", "mfo"], as_dict=True)
            if account.get("bank") else None) or {}
    return {"iban": account.get("iban"), "bank": bank.get("title"), "mfo": bank.get("mfo")}


def organization_of(organization, bank_account=None):
    """Our requisites: the full name, ЄДРПОУ (РНОКПП of a ФОП), ІПН, the address, the phone and the account (the one of
    the document, else the main one)."""
    org = frappe.db.get_value("Organization", organization,
                              ["title", "full_name", "legal_entity_kind", "edrpou", "rnokpp", "vat_number",
                               "legal_address", "phone", "main_bank_account"], as_dict=True) or frappe._dict()
    individual = org.legal_entity_kind == "individual_entrepreneur"
    return frappe._dict({
        "name": org.full_name or org.title or organization,
        "code": (org.rnokpp if individual else org.edrpou) or org.edrpou or org.rnokpp or "",
        "code_text": CODE_DRFO if individual else CODE_EDRPOU,
        "inn": org.vat_number, "address": org.legal_address, "phone": org.phone,
        **_account(bank_account or org.main_bank_account),
    })


def counterparty_of(counterparty):
    """The requisites of the counterparty: ЄДРПОУ of a legal entity, РНОКПП (ДРФО) of the others."""
    party = frappe.db.get_value("Counterparty", counterparty,
                                ["counterparty_name", "full_name", "counterparty_kind", "edrpou", "itn",
                                 "legal_address", "main_phone", "branch_code", "main_bank_account"],
                                as_dict=True) or frappe._dict()
    legal = party.counterparty_kind in ("legal_entity", None)
    return frappe._dict({
        "name": party.full_name or party.counterparty_name or counterparty or "",
        "code": party.edrpou or "", "code_text": CODE_EDRPOU if legal else CODE_DRFO, "legal": legal,
        "inn": party.itn, "address": party.legal_address, "phone": party.main_phone, "branch": party.branch_code,
        **_account(party.main_bank_account),
    })


def _firm(org, edrpou_text=True):
    out = {"FIRM_NAME": org.name, "FIRM_EDRPOU": org.code, "FIRM_INN": org.inn, "FIRM_ADR": org.address,
           "FIRM_TELEFON": org.phone, "FIRM_RS": org.iban, "FIRM_NMBANK": org.bank, "FIRM_CBANK": org.mfo}
    if edrpou_text:
        out["TEXT_FIRM_E_D"] = org.code_text
    return out


def _side(party, edrpou_text=True):
    out = {"SIDE_CD_K": party.name, "SIDE_EDRPOU_K": party.code}
    if edrpou_text:
        out["TEXT_SIDE_E_D"] = party.code_text
    return out


def contract_of(doc):
    if not doc.get("contract"):
        return None
    return frappe.db.get_value("Counterparty Contract", doc.contract,
                               ["contract_name", "contract_number", "contract_date"], as_dict=True)


def tax_status(organization, date):
    """ПолучитьСхемуНалогообложения: the system of the accounting policy on the date, and whether it pays VAT."""
    from beeone_app.company import enums
    from beeone_app.company.policy import policy_on_date

    policy = policy_on_date(organization, date)
    if not policy or not policy.get("tax_system"):
        return None
    text = enums.label("tax_system", policy.tax_system)
    return f"{text}, платник ПДВ" if policy.get("vat_payer") else text


def accounts_vat(doc):
    """УчитыватьНДС: the organization pays VAT on the date and the document is not «Не оподатковується ПДВ»."""
    from beeone_app.company.policy import is_vat_payer

    return doc.get("vat_taxation") != "not_taxable" and is_vat_payer(doc.organization, doc.posting_date)


def _employee(name):
    """(ПІБ, посада) of an employee."""
    if not name:
        return None, None
    employee = frappe.db.get_value("Employee", name, ["title", "position"], as_dict=True) or {}
    position = frappe.db.get_value("Position", employee.get("position"), "title") if employee.get("position") else None
    return employee.get("title") or None, position or None


def _head(doc):
    """(ПІБ, посада) of the head of the organization on the date of the document."""
    from beeone_app.company.responsible import get_responsible

    head = get_responsible(doc.organization, "head", doc.posting_date) or {}
    return head.get("person_name") or None, head.get("position_name") or None


def _director_of(counterparty):
    """РуководителиКонтрагента: the contact person «Директор» of the counterparty."""
    return frappe.db.get_value(
        "Contact Person", {"counterparty": counterparty, "contact_role": "director", "deletion_mark": 0},
        ["contact_name", "position"], as_dict=True, order_by="is_main desc") or {}


def _order_basis(doc):
    """Документ.Сделка: the customer order of the document as {number, date}."""
    if not doc.get("customer_order"):
        return None
    order = frappe.db.get_value("Customer Order", doc.customer_order, ["name", "organization", "posting_date"],
                                as_dict=True)
    return order and {"number": number_without_zeros(order), "date": order.posting_date}


def _warehouse(doc):
    if not doc.get("warehouse"):
        return None
    return frappe.db.get_value("Business Unit", doc.warehouse, "title") or doc.warehouse


# ---------------------------------------------------------------- the rows


def _cached(kind, key, read):
    cache = getattr(frappe.local, "medoc_primary_cache", None)
    if cache is None:
        cache = frappe.local.medoc_primary_cache = {}
    if (kind, key) not in cache:
        cache[(kind, key)] = read()
    return cache[(kind, key)]


def _item(name):
    return _cached("item", name, lambda: frappe.db.get_value(
        "Item", name, ["item_name", "full_name", "sku", "item_type", "stock_uom"], as_dict=True) or frappe._dict())


def _rate(name):
    """{percent, zero}: ВернутьПроцентСтавкиНДС (the rate of a taxable rate, else 0) and «НДС0» (taxable at 0 %)."""
    def read():
        rate = frappe.db.get_value("VAT Rate", name, ["rate", "vat_kind"], as_dict=True) if name else None
        taxable = bool(rate) and rate.vat_kind == "taxable"
        return {"percent": _n(rate.rate) if taxable else 0, "zero": taxable and not flt(rate.rate)}

    return _cached("rate", name, read)


def _uom(doctype, name):
    """The name of the unit of a row (as the print forms: the symbol of a UOM, the name of an Item UOM)."""
    if not name:
        return None
    if doctype == "Item UOM":
        return _cached("item uom", name, lambda: frappe.db.get_value("Item UOM", name, "uom_name") or name)
    return _cached("uom", name, lambda: frappe.db.get_value("UOM", name, "symbol") or name)


def _base_uom(item):
    """(code КСПОВО, name) of the base unit of the item (Номенклатура.БазоваяЕдиницаИзмерения)."""
    if not item.stock_uom:
        return None, None
    uom = _cached("base uom", item.stock_uom, lambda: frappe.db.get_value(
        "UOM", item.stock_uom, ["code", "symbol", "uom_name"], as_dict=True) or {})
    return uom.get("code") or None, uom.get("symbol") or uom.get("uom_name") or item.stock_uom


def _is_service(item):
    return item.item_type in SERVICE_TYPES


def _goods_name(row, item):
    """Номенклатура.НаименованиеПолное (+ « (характеристика)»); the content of the row when it is printed instead."""
    if row.get("content"):
        return row.content
    name = item.full_name or item.item_name or row.item
    variant = frappe.db.get_value("Item Variant", row.item_variant, "variant_name") if row.get("item_variant") else None
    return f"{name} ({variant})" if variant else name


def _service_name(row, item):
    """Содержание of a service row, else the name of the service."""
    return row.get("content") or item.item_name or item.full_name or row.item


def _line(row, taxable, name, unit, unit_code, kind, sku=None):
    return {"name": name, "unit": unit, "unit_code": unit_code, "kind": kind, "sku": sku,
            "qty": flt(row.get("qty")), "price": flt(row.get("price")), "amount": flt(row.get("amount")),
            "rate": row.get("vat_rate"), "vat": flt(row.get("vat_amount")) if taxable else 0.0,
            "total": flt(row.get("total"))}


def _collapse(lines):
    """СтрокиТЧ.Свернуть(Наименование, Артикул, ЦенаБезНДС, СтавкаНДС, Единица, Тип; Количество, СуммаНДС, Сумма)."""
    out = {}
    for line in lines:
        key = (line["name"], line["sku"], round(line["price"], 6), line["rate"], line["unit"], line["unit_code"],
               line["kind"])
        if key in out:
            for field in ("qty", "vat", "amount", "total"):
                out[key][field] += line[field]
        else:
            out[key] = dict(line)
    return list(out.values())


def _sale_lines(doc, table, services_unit=MONEY_UNIT):
    """Товары ∪ Услуги of a sale: a service row is «П» with the unit «грн.» (as the processing; the act and the invoice
    give the base unit), a goods row is «Т» with the unit of the row."""
    taxable = doc.get("vat_taxation") != "not_taxable"
    lines = []
    for row in doc.get(table) or []:
        item = _item(row.item)
        code, base = _base_uom(item)
        if _is_service(item):
            unit = base if services_unit is None else services_unit
            lines.append(_line(row, taxable, _service_name(row, item), unit, code, "П", item.sku))
        else:
            lines.append(_line(row, taxable, _goods_name(row, item), _uom(row.get("uom_doctype"), row.get("uom")),
                               code, "Т", item.sku))
    return lines


def _totals(lines):
    docsum = sum(line["total"] for line in lines)
    vat = sum(line["vat"] for line in lines)
    return {"SUMWITHOUTPDV": _n(docsum - vat, 2), "SUMPDV": _n(vat, 2), "DOCSUM": _n(docsum, 2),
            "SUMWITHOUTPDV_TEXT": _n(docsum - vat, 2), "SUMPDV_TEXT": _n(vat, 2), "DOCSUM_TEXT": _n(docsum, 2)}


def _discount(line):
    """TAB1_A4: Количество × Цена − Сумма."""
    return _n(line["qty"] * line["price"] - line["amount"], 2)


# ---------------------------------------------------------------- the blanks


def _sale_blank(prefix):
    def blank(doc):
        if not accounts_vat(doc):
            return f"{prefix}Б"
        return prefix if doc.get("amount_includes_vat") else f"{prefix}0"

    return blank


def act_blank(doc):
    """1САКТ / 1САКТ0 when a row is at 0 %; else 1С82АВРБ / 1С82АВР0 / 1С82АВР."""
    if any(_rate(r.vat_rate)["zero"] for r in doc.get("services") or []):
        return "1САКТ" if doc.get("amount_includes_vat") else "1САКТ0"
    return _sale_blank("1С82АВР")(doc)


def supplier_return_blank(doc):
    """102 / 102_2 by «Сума включає ПДВ»; 102_1 without VAT; a row at 0 % takes it back to 102 / 102_2."""
    by_vat = "102" if doc.get("amount_includes_vat") else "102_2"
    rows = doc.get("inventory") or []
    if any(_rate(r.vat_rate)["zero"] for r in rows):
        return by_vat
    return "102_1" if not sum(flt(r.vat_amount) for r in rows) else by_vat


# ---------------------------------------------------------------- Видаткова накладна: Формирование_РасхНакл


def shipment_steps(doc, blank):
    org = organization_of(doc.organization, doc.get("bank_account"))
    party = counterparty_of(doc.counterparty)
    taxable = doc.get("vat_taxation") != "not_taxable"
    lines = _sale_lines(doc, "inventory")
    for row in doc.get("assets") or []:
        name = row.get("content") or frappe.db.get_value("Fixed Asset", row.asset, "title") or row.asset
        lines.append(_line({**row.as_dict(), "qty": 1, "price": row.amount}, taxable, name, None, None, "Т"))
    lines = _collapse(lines)
    contract = contract_of(doc)
    basis = _order_basis(doc)
    warehouse = _warehouse(doc)
    released, released_position = _employee(doc.get("responsible"))
    if not released:
        released, released_position = _head(doc)
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": print_number(doc),
        **_firm(org),
        "SIDE_CDINDTAXNUM_K": party.inn, "SIDE_CDADR_K": party.address, "SIDE_TEL_K": party.phone,
        "SIDE_DEPT_K": party.branch, **_side(party),
        "TAXSYSTEM": tax_status(doc.organization, doc.posting_date),
        **_totals(lines), "ZNYGKA": 0, "KVO": len(lines),
        "MISZE_SKL": doc.get("place_of_composition"),
        "VO_NAME": released, "VO_POSTNAME": released_position,
    }
    if contract:
        header.update({"DOG_T": "Договір:", "DOG_NUM": contract.contract_number,
                       "DOG_DATE": _text_date(contract.contract_date)})
    if basis:
        header.update({"OSN_T": "Розр.док.:", "OSN_TIP": ORDER_KIND, "OSN_NUM_T": "№", "OSN_NOMER": basis["number"],
                       "OSN_DATA_T": "від", "OSN_DATA": _date(basis["date"])})
    if warehouse:
        header.update({"SKLAD_T": "Склад:", "SKLAD_NAME": warehouse})
    if doc.get("unloading_address"):
        header.update({"ADR_DOST_T": "Адреса доставки:", "ADR_DOST": doc.unloading_address})
    with_vat = blank == "1С82ВН"
    table = []
    for number, line in enumerate(lines, 1):
        table.append(_clean({
            "TAB1_A1": number, "TAB1_NOMENKLATURA_NUM": line["sku"], "TAB1_NOMENKLATURA_NAME": line["name"],
            "TAB1_A3": _n(line["qty"]), "TAB1_NOMENKLATURA_CHARCODEUMEASURE": line["unit"],
            "TAB1_NOMENKLATURA_NUMHBUMEASURE": line["unit_code"],
            "TAB1_A5": _n(line["price"]), "TAB1_A6": _n(line["amount"], 2), "TAB1_A4": _discount(line),
            "TAB1_STAVKAPDV": _rate(line["rate"])["percent"] if with_vat else None,
            "TAB1_SUMPDV": _n(line["vat"], 2) if with_vat else None, "TAB1_T": line["kind"],
        }))
    second = {"ZNYGKA": _n(sum(r["TAB1_A4"] for r in table), 2)}
    return [_clean(header), table, second]


# ---------------------------------------------------------------- Акт виконаних робіт: Формирование_Акт


def act_steps(doc, blank):
    org = organization_of(doc.organization)
    party = counterparty_of(doc.counterparty)
    taxable = doc.get("vat_taxation") != "not_taxable"
    lines = []
    for row in doc.get("services") or []:  # Содержание; the base unit of the item, else «грн.»; no collapsing
        item = _item(row.item)
        code, base = _base_uom(item)
        lines.append(_line(row, taxable, _service_name(row, item), base or MONEY_UNIT, code, "П"))
    contract = contract_of(doc)
    basis = _order_basis(doc)
    representative, representative_position = _employee(doc.get("responsible"))
    head, head_position = _head(doc)
    director = _director_of(doc.counterparty)
    status = tax_status(doc.organization, doc.posting_date)
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": number_without_zeros(doc),
        **_firm(org),
        "OSN_T": "Замовлення:" if basis else "", "OSN_TIP": ORDER_KIND if basis else "",
        "OSN_NUM_T": "№" if basis else "", "OSN_NOMER": basis["number"] if basis else "",
        "OSN_DATA_T": "від" if basis else "", "OSN_DATA": _text_date(basis["date"]) if basis else "",
        "TAXSYSTEM": status,
        "VO_NAME": representative, "VO_POSTNAME": representative_position,
        "FIRM_RUK": head, "FIRM_RUKPOS": head_position,
        "SIDE_DIR_FIO": director.get("contact_name"),
        "SIDE_DIR_POS": director.get("position") or ("Директор" if party.legal else None),
        "DATA1": _date(doc.posting_date), "DATA2": _date(doc.posting_date),
        **_side(party), "SIDE_CDADR_K": party.address, "SIDE_CDINDTAXNUM_K": party.inn, "SIDE_TEL_K": party.phone,
        "SIDE_DEPT_K": party.branch, "SIDE_CDSHR_K": party.iban, "SIDE_BANK_K": party.bank, "SIDE_MFO_K": party.mfo,
        **_totals(lines),
    }
    if contract:
        header.update({"DOG_NAME": contract.contract_name or "",
                       "DOG_NUM_T": "№" if contract.contract_number else "", "DOG_NUM": contract.contract_number,
                       "DOG_DATA_T": "від" if contract.contract_date else "",
                       "DOG_DATE": _text_date(contract.contract_date) or None})
    else:
        header.update({"DOG_NAME": "", "DOG_NUM_T": "", "DOG_DATA_T": ""})
    if blank in ("1С82АВР0", "1С82АВР"):
        header["SO"] = status
    elif blank == "1САКТ":
        header.update({"TSPDV": "Ставка ПДВ", "TSUMPDV": "Сума ПДВ"})
    elif blank == "1САКТ0":
        header.update({"STAVKAPDV_TEXT": "Ставка ПДВ", "PDV_TEXT": "Сума ПДВ"})
    with_vat = blank in ("1САКТ", "1САКТ0", "1С82АВР")
    table = []
    for number, line in enumerate(lines, 1):
        table.append(_clean({
            "TAB1_A": number, "TAB1_NOMENKLATURA_NAME": line["name"],
            "TAB1_NOMENKLATURA_CHARCODEUMEASURE": line["unit"], "TAB1_NOMENKLATURA_NUMHBUMEASURE": line["unit_code"],
            "TAB1_A3": _n(line["qty"]), "TAB1_A5": _n(line["price"]),
            "TAB1_A4": _discount(line) if blank != "1САКТ" else None, "TAB1_A6": _n(line["amount"], 2),
            "TAB1_STAVKAPDV": _rate(line["rate"])["percent"] if with_vat else None,
            "TAB1_SUMPDV": _n(line["vat"], 2) if with_vat else None,
        }))
    second = {"ZNYGKA": _n(sum(r.get("TAB1_A4", 0) for r in table), 2)} if blank != "1САКТ" else None
    empty = ("OSN_T", "OSN_TIP", "OSN_NUM_T", "OSN_NOMER", "OSN_DATA_T", "OSN_DATA", "DOG_NAME", "DOG_NUM_T",
             "DOG_DATA_T")
    return [_keep_empty(header, *empty), table, second]


# ---------------------------------------------------------------- Рахунок на оплату: Формирование_Счет


def invoice_steps(doc, blank):
    org = organization_of(doc.organization, doc.get("bank_account"))
    party = counterparty_of(doc.counterparty)
    # «Товари», then «Послуги» of the invoice (T-2760), as Товары ∪ Услуги of 1С
    lines = _sale_lines(doc, "inventory", services_unit=None) + _sale_lines(doc, "services", services_unit=None)
    contract = contract_of(doc)
    issued, _position = _employee(doc.get("responsible"))
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": number_without_zeros(doc),
        **_firm(org), **_side(party), "SIDE_TEL_K": party.phone, "SIDE_DEPT_K": party.branch,
        "SIDE_CDINDTAXNUM_K": party.inn,
        "TAXSYSTEM": tax_status(doc.organization, doc.posting_date),
        "DOG_NUM_T": "№" if contract else "", "DOG_DATA_T": "від" if contract else "",
        "DOG_NUM": contract.contract_number if contract else None,
        "DOG_DATE": _text_date(contract.contract_date) or None if contract else None,
        "VO_NAME": issued,
        **_totals(lines), "ZNYGKA": 0, "KVO": len(lines),
    }
    with_vat = blank == "1С82РАХ"
    table = []
    for number, line in enumerate(lines, 1):
        table.append(_clean({
            "TAB1_A1": number, "TAB1_NOMENKLATURA_NAME": line["name"],
            "TAB1_NOMENKLATURA_CHARCODEUMEASURE": line["unit"], "TAB1_NOMENKLATURA_NUMHBUMEASURE": line["unit_code"],
            "TAB1_A3": _n(line["qty"]), "TAB1_A5": _n(line["price"]), "TAB1_A4": _discount(line),
            "TAB1_A6": _n(line["amount"], 2),
            "TAB1_STAVKAPDV": _rate(line["rate"])["percent"] if with_vat else None,
            "TAB1_SUMPDV": _n(line["vat"], 2) if with_vat else None, "TAB1_T": line["kind"],
        }))
    second = {"ZNYGKA": _n(sum(r["TAB1_A4"] for r in table), 2)}
    return [_keep_empty(header, "DOG_NUM_T", "DOG_DATA_T"), table, second]


# ---------------------------------------------------------------- Акт звірки: Формирование_АктаСверки


def reconciliation_steps(doc, blank):
    org = organization_of(doc.organization)
    party = counterparty_of(doc.counterparty)
    contract = contract_of(doc)
    currency = (frappe.db.get_value("Currency", doc.currency, "title") or doc.currency) if doc.get("currency") else None
    representative, representative_position = _employee(doc.get("signed_by"))
    opening = flt(doc.get("our_opening"))
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": number_without_zeros(doc), "VALUTA_CHARCODE": currency,
        "FIRM_NAME": org.name, "FIRM_EDRPOU": org.code, "TEXT_FIRM_E_D": org.code_text, **_side(party),
        "DATA_BEG": _date(doc.period_from), "DATA_END": _date(doc.period_to), "DATA1": _date(doc.period_to),
        "VO_NAME": representative, "VO_PIB": representative, "VO_POSTNAME": representative_position,
    }
    if contract:
        header.update({"ZA_DOGOVOROM": "за договором", "NUM_DOG": "№", "DATA_DOG": "від",
                       "DOG_NAME": contract.contract_name, "DOG_NUM": contract.contract_number,
                       "DOG_DATE": _text_date(contract.contract_date)})
    if opening > 0:
        header.update({"SND_ORG": _n(opening, 2), "SNK_SIDE": _n(opening, 2)})
    else:
        header.update({"SNK_ORG": _n(-opening, 2), "SND_SIDE": _n(-opening, 2)})
    ours, theirs = doc.get("our_records") or [], doc.get("their_records") or []
    pairs = []
    for i in range(max(len(ours), len(theirs))):  # СоздатьТаблицуАктаСверки: the rows paired by their index
        our = ours[i] if i < len(ours) else None
        their = theirs[i] if i < len(theirs) else None
        pairs.append({
            "date_org": our.operation_date if our else None, "doc_org": our.description if our else None,
            "dt_org": flt(our.our_debit) if our else 0.0, "kt_org": flt(our.our_credit) if our else 0.0,
            "date_side": their.operation_date if their else None, "doc_side": their.description if their else None,
            "dt_side": flt(their.their_debit) if their else 0.0, "kt_side": flt(their.their_credit) if their else 0.0,
        })
    table = [_clean({
        "TAB1_DATA_ORG": _date(p["date_org"]), "TAB1_DOC_ORG": (p["doc_org"] or "").strip() or None,
        "TAB1_DT_ORG": _n(p["dt_org"], 2) if p["date_org"] or p["doc_org"] else None,
        "TAB1_KT_ORG": _n(p["kt_org"], 2) if p["date_org"] or p["doc_org"] else None,
        "TAB1_DATA_SIDE": _date(p["date_side"]), "TAB1_DOC_SIDE": (p["doc_side"] or "").strip() or None,
        "TAB1_DT_SIDE": _n(p["dt_side"], 2) if p["date_side"] or p["doc_side"] else None,
        "TAB1_KT_SIDE": _n(p["kt_side"], 2) if p["date_side"] or p["doc_side"] else None,
    }) for p in pairs]
    agreed = doc.get("state") == "agreed"
    side_dt_total = sum(p["dt_side"] for p in pairs)
    side_kt_total = sum(p["kt_side"] for p in pairs)
    debit = sum(p["dt_org"] for p in pairs)
    credit = sum(p["kt_org"] for p in pairs)
    side_debit = sum(p["kt_org"] if agreed and not p["dt_side"] and not side_dt_total else p["dt_side"] for p in pairs)
    side_credit = sum(p["dt_org"] if agreed and not p["kt_side"] and not side_kt_total else p["kt_side"]
                      for p in pairs)
    closing = round(opening + debit - credit, 2)
    side_closing = round(-opening + side_debit - side_credit, 2)
    second = {"OB_DT_ORG": _n(debit, 2), "OB_KT_ORG": _n(credit, 2),
              "OB_DT_SIDE": _n(side_debit, 2), "OB_KT_SIDE": _n(side_credit, 2),
              "NA_KORIST": org.name if closing > 0 else party.name if closing < 0 else None,
              "SK_DT_ORG": _n(max(closing, 0), 2), "SK_KT_ORG": _n(max(-closing, 0), 2),
              "DOCSUM": _n(abs(closing), 2) if closing else None}
    if agreed:
        second.update({"SK_DT_SIDE": _n(max(side_closing, 0), 2), "SK_KT_SIDE": _n(max(-side_closing, 0), 2),
                       "SV_ZD": "За даними", "SV_SIDE": party.name, "SV_NA": "на", "SV_DATA": _date(doc.period_to),
                       "SV_NA_KORIST_TEXT": "заборгованість на користь", "SV_V": currency,
                       "SV_NA_KORIST": party.name if side_closing > 0 else org.name if side_closing < 0 else None,
                       "SV_DOCSUM": _n(abs(side_closing), 2) if side_closing else None})
        if round(closing + side_closing, 2):
            second.update({"REZ_T": DISAGREEMENT, "REZ_S": _n(abs(closing + side_closing), 2), "REZ_V": currency})
    return [_clean(header), table, _clean(second)]


# ---------------------------------------------------------------- Повернення: Формирование_ВозвратТовароВ…


def _return_lines(doc):
    taxable = doc.get("vat_taxation") != "not_taxable"
    lines = []
    for row in doc.get("inventory") or []:
        item = _item(row.item)
        lines.append(_line(row, taxable, item.item_name or item.full_name or row.item,
                           _uom(row.get("uom_doctype"), row.get("uom")), None, "Т"))
    return lines


def customer_return_steps(doc, blank):
    org = organization_of(doc.organization)
    party = counterparty_of(doc.counterparty)
    contract = contract_of(doc) or {}
    lines = _return_lines(doc)
    totals = _totals(lines)
    received, _position = _employee(doc.get("responsible"))
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": number_without_zeros(doc), **_firm(org, edrpou_text=False),
        **_side(party, edrpou_text=False), "SIDE_DEPT_K": party.branch, "SIDE_TEL_FIZ_K": party.phone,
        "SIDE_CDADR_K": party.address,
        "DOG_NUM": contract.get("contract_number"), "DOG_DATE": _text_date(contract.get("contract_date")),
        **{k: totals[k] for k in ("SUMPDV", "SUMPDV_TEXT", "DOCSUM", "DOCSUM_TEXT")},
        "OTRUMAV_FIO": received, "SKLAD_NAME": _warehouse(doc), "KVO": len(lines),
    }
    table = [_clean({"TAB1_A1": number, "TAB1_NOMENKLATURA_NAME": line["name"],
                     "TAB1_NOMENKLATURA_CHARCODEUMEASURE": line["unit"], "TAB1_A3": _n(line["qty"]),
                     "TAB1_A5": _n(line["price"]), "TAB1_A6": _n(line["amount"], 2)})
             for number, line in enumerate(lines, 1)]
    return [_clean(header), table, None]


def supplier_return_steps(doc, blank):
    """FIRM_* — our organization that returns the goods, SIDE_* — the supplier. DOCSUM is Σ Сумма of the rows and
    SUMWITHOUTPDV the amount of the document, as the processing writes them (DOCKING 497)."""
    org = organization_of(doc.organization)
    party = counterparty_of(doc.counterparty)
    contract = contract_of(doc) or {}
    lines = _return_lines(doc)
    # TAB1_MOMENKLATURA_NAME of BAF: the name + « (характеристика)»
    for line, row in zip(lines, doc.get("inventory") or []):
        if row.get("item_variant"):
            variant = frappe.db.get_value("Item Variant", row.item_variant, "variant_name")
            if variant:
                line["name"] = f"{line['name']} ({variant})"
    document = sum(line["total"] for line in lines)
    vat = sum(line["vat"] for line in lines)
    representative, _position = _employee(doc.get("responsible"))
    header = {
        "DOCDATE": _date(doc.posting_date), "NUM": number_without_zeros(doc), **_firm(org, edrpou_text=False),
        **_side(party, edrpou_text=False), "SIDE_TEL_FIZ_K": party.phone, "SIDE_TEL_K": party.phone,
        "SIDE_CDADR_K": party.address,
        "DOG_NUM": contract.get("contract_number"), "DOG_DATE": _text_date(contract.get("contract_date")),
        "SUMPDV": _n(vat, 2), "SUMPDV_TEXT": _n(vat, 2),
        "DOCSUM": _n(sum(line["amount"] for line in lines), 2),
        "SUMWITHOUTPDV": _n(document, 2), "SUMWITHOUTPDV_TEXT": _n(document, 2), "DOCSUM_TEXT": _n(document, 2),
        "VO_NAME": representative, "SKLAD_NAME": _warehouse(doc), "KVO": len(lines),
    }
    table = [_clean({"TAB1_A1": number, "TAB1_MOMENKLATURA_NAME": line["name"],
                     "TAB1_MOMENKLATURA_CHARCODEUMEASURE": line["unit"], "TAB1_A3": _n(line["qty"]),
                     "TAB1_A5": _n(line["price"]), "TAB1_A6": _n(line["amount"], 2)})
             for number, line in enumerate(lines, 1)]
    return [_clean(header), table, None]


# ---------------------------------------------------------------- the kinds

DOCTYPES = {
    "Sales Shipment": {"title": "Видаткова накладна", "blank": _sale_blank("1С82ВН"), "steps": shipment_steps,
                       "amount": "document_amount"},
    "Service Act": {"title": "Акт виконаних робіт", "blank": act_blank, "steps": act_steps,
                    "amount": "document_amount"},
    "Sales Invoice for Payment": {"title": "Рахунок на оплату", "blank": _sale_blank("1С82РАХ"),
                                  "steps": invoice_steps, "amount": "document_amount"},
    "Reconciliation Act": {"title": "Акт звірки", "blank": lambda doc: "1С82АЗ", "steps": reconciliation_steps,
                           "amount": "our_closing"},
    "Customer Return": {"title": "Повернення від покупця", "blank": lambda doc: "101",
                        "steps": customer_return_steps, "amount": "document_amount"},
    "Supplier Return": {"title": "Повернення постачальнику", "blank": supplier_return_blank,
                        "steps": supplier_return_steps, "amount": "document_amount"},
}


def _check(doc):
    if doc.meta.is_submittable and doc.docstatus != 1:
        raise MedocExportError(_("Документ {0} не проведено").format(doc.name))
    if doc.get("deletion_mark"):
        raise MedocExportError(_("Документ {0} позначено на вилучення").format(doc.name))


def payload_of(doctype, name):
    """{doctype, name, id, blank, kind, period, period_type, number, date, edrpou, steps} of a primary document."""
    kind = DOCTYPES.get(doctype)
    if not kind:
        raise MedocExportError(_("Документ {0} поки не передається в M.E.Doc").format(_(doctype)))
    frappe.local.medoc_primary_cache = {}
    doc = frappe.get_doc(doctype, name)
    _check(doc)
    blank = kind["blank"](doc)
    header, table, second = kind["steps"](doc, blank)
    steps = [{"dataset": "", "rows": [header]}]
    if table:
        steps.append({"dataset": "TAB1", "rows": table})
    if second:
        steps.append({"dataset": "", "rows": [second]})
    day = getdate(doc.posting_date)
    org = frappe.db.get_value("Organization", doc.organization, ["edrpou", "rnokpp"], as_dict=True) or {}
    return {"doctype": doctype, "name": name, "id": medoc_id(doctype, name), "blank": blank, "kind": "primary",
            "period": str(day.replace(day=1)), "period_type": 0, "number": header.get("NUM") or "",
            "date": str(day), "edrpou": org.get("edrpou") or org.get("rnokpp") or "", "steps": steps}


# ---------------------------------------------------------------- the page


def _natural(text):
    return tuple((0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", text or "") if t)


@frappe.whitelist()
def documents(organization, date_from, date_to, kind=None, counterparty=None):
    """«Первинні документи»: the posted documents of the kinds above in the period, with the states of M.E.Doc."""
    if not organization:
        frappe.throw(_("Виберіть організацію"))
    frappe.has_permission("Organization", doc=organization, throw=True)
    from beeone_app.company.report_organization import remember

    remember([organization])
    if kind and kind not in DOCTYPES:
        frappe.throw(_("Документ {0} не передається в M.E.Doc").format(_(kind)))
    found = []
    for doctype in [kind] if kind else list(DOCTYPES):
        meta = frappe.get_meta(doctype)
        filters = {"organization": organization, "posting_date": ["between", [getdate(date_from), getdate(date_to)]],
                   "docstatus": 1 if meta.is_submittable else ["<", 2]}
        if meta.has_field("deletion_mark"):
            filters["deletion_mark"] = 0
        if counterparty:
            filters["counterparty"] = counterparty
        for row in frappe.get_list(doctype, filters=filters,
                                   fields=["name", "organization", "posting_date", "counterparty",
                                           f"{DOCTYPES[doctype]['amount']} as amount"]):
            found.append((doctype, row))
    parties = {p.name: p for p in frappe.get_all(
        "Counterparty", filters={"name": ["in", list({r.counterparty for _d, r in found if r.counterparty}) or [""]]},
        fields=["name", "counterparty_name", "edrpou"])}
    known = states([(d, r.name) for d, r in found])
    rows = []
    for doctype, r in found:
        party = parties.get(r.counterparty) or {}
        state = known.get(f"{doctype}\x01{r.name}") or {}
        number = print_number(r) if doctype == "Sales Shipment" else number_without_zeros(r)
        rows.append({"doctype": doctype, "name": r.name, "type": DOCTYPES[doctype]["title"], "number": number,
                     "date": str(r.posting_date or ""), "party": party.get("counterparty_name") or r.counterparty or "",
                     "edrpou": party.get("edrpou") or "", "total": abs(flt(r.amount)),
                     "medoc_id": state.get("medoc_id") or medoc_id(doctype, r.name),
                     "transferred_at": state.get("transferred_at") or None, "status": state.get("status") or "",
                     "send_status": state.get("send_status"), "doc_status": state.get("doc_status")})
    rows.sort(key=lambda row: (row["date"], _natural(row["number"]), row["name"]))
    return {"rows": rows}
