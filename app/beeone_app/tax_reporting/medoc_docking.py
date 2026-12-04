# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Медове стикування» (docs/звітність/медове-стикування.md): the documents for BeeOne Конектор, which puts them
into M.E.Doc on the user's computer through the COM object `MEDOC.ZApplication`, as «Медова стиковка» of 1С/BAF.

The server never reaches M.E.Doc: the page takes the payloads here and posts them to the connector on
http://127.0.0.1:47321. A payload is the blank of M.E.Doc, the ExDocID and the steps of the data sets (the header,
TAB1, the totals) with the field names of the blank.

The fields of a tax invoice and of an adjustment calculation are taken from the XML of ДПС of the same document
(`erpn.invoice_xml` / `erpn.adjustment_xml`, checked by the XSD), so an error of the data is the same error as in
the file export; the mapping of the XML elements to the fields of the blanks is the one of «Медова стиковка» 6.58
(`Формирование_НН`, `Формирование_Дод2`).

The result of a transfer and the statuses read from M.E.Doc are kept in «MEDoc Document State» (one per document);
every transfer is also a record of «MEDoc Export Log» (mode `connector`).
"""

import json
import uuid
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.utils import cint, getdate, now_datetime

from beeone_app.tax_reporting import medoc_export
from beeone_app.tax_reporting.medoc_export import ADJUSTMENT, INVOICE, REPORT, MedocExportError

STATE = "MEDoc Document State"
PORT = 47321
# версія конектора — версія продукту BeeOne (T-2728): конектор збирається з того самого репозиторію
CONNECTOR_VERSION = __import__("beeone_app").__version__

# GetSendSTTByExDocID / GetDocStatus of M.E.Doc, the texts of «Медова стиковка»
SEND_STATUSES = {
    0: "Готується", 1: "Підписаний бухгалтером", 2: "Підписаний директором", 3: "Підписаний печаткою",
    4: "Відправлений", 6: "Отримано повідомлення", 9: "Прийнято", 10: "Не прийнято", 11: "Помилка відправки",
    12: "На підпис", 13: "Архів", 14: "Отримано", 15: "Імпортований", 16: "Відхилено контрагентом",
    17: "Підписаний співробітником", 19: "Доставлено контрагенту", 20: "Затверджено контрагентом",
    32: "Доставка контрагенту неможлива",
}
DOC_STATUSES = {1: "Чернетка", 2: "Правильний", 3: "Помилковий", 4: "Імпортований", 5: "Копія", 6: "Відправлений",
                7: "Контроль відключений"}
ERPN_STATUSES = {4: "Відправлено в ДПС", 6: "Доставлено до отримувача", 9: "Прийнято в ДПС", 10: "Відхилено в ДПС",
                 110: "СМКОР Реєстрація зупинена", 111: "Рішення СМКОР про реєстрацію",
                 112: "Рішення СМКОР про відмову", 113: "СМКОР Рішення про розгляд скарги"}
CONTRACT_KINDS = {"with_customer": "Договір поставки", "with_supplier": "Договір поставки",
                  "with_commission_agent": "Договір комісії", "with_consignor": "Договір комісії"}
EXEMPT = "903"


# ---------------------------------------------------------------- the XML of ДПС → the values


def parse_declar(data):
    """(head, body, rows) of a DECLAR file: the elements of DECLARHEAD and of DECLARBODY by name, the table elements
    RXXXX<col> as {ROWNUM: {col: text}} in the order of ROWNUM."""
    from lxml import etree

    root = etree.fromstring(data)
    head = {el.tag: (el.text or "").strip() for el in root.find("DECLARHEAD")}
    body, rows = {}, {}
    for el in root.find("DECLARBODY"):
        text = (el.text or "").strip()
        if el.get("ROWNUM") is not None:
            rows.setdefault(int(el.get("ROWNUM")), {})[el.tag[5:] if el.tag.startswith("RXXXX") else el.tag] = text
        else:
            body[el.tag] = text
    return head, body, [rows[k] for k in sorted(rows)]


def num(value):
    """ПреобразоватьСтрокуВЧисло: '1 234,50' → 1234.5; empty → 0."""
    text = str(value or "").replace(" ", "").replace("\xa0", "").replace(",", ".")
    try:
        number = Decimal(text) if text else Decimal(0)
    except InvalidOperation:
        return 0
    return int(number) if number == number.to_integral_value() else float(number)


def date_value(ddmmyyyy):
    """{"date": "YYYY-MM-DD"} of the ddmmyyyy of ДПС (VT_DATE in the connector); None for empty."""
    text = (ddmmyyyy or "").strip()
    if len(text) != 8:
        return None
    return {"date": f"{text[4:]}-{text[2:4]}-{text[:2]}"}


def blank_of(head):
    """The blank of M.E.Doc: C_DOC + C_DOC_SUB + C_DOC_VER (J1201016, F1201216, J1211001 …)."""
    return f"{head['C_DOC']}{head['C_DOC_SUB']}{cint(head['C_DOC_VER']):02d}"


def presence(rows, column):
    """UKTPRESENCE / SERVICEPRESENCE: the code is in all rows, in some, in none."""
    filled = [bool(r.get(column)) for r in rows]
    if all(filled):
        return "Наявний"
    return "Наявний частково" if any(filled) else "Відсутній"


def full_number(body, num_key, spec_key, branch_key):
    """N2_1 / N1 of «Медова стиковка»: the number + '/<спецрежим>/' + the branch ('//' when only the branch)."""
    spec, branch = body.get(spec_key), body.get(branch_key)
    suffix = f"/{spec}/" if spec else ("//" if branch else "")
    return f"{body.get(num_key) or ''}{suffix}{branch or ''}"


def _contract(doc):
    if not doc.get("contract"):
        return {}
    contract = frappe.db.get_value("Counterparty Contract", doc.contract,
                                   ["contract_kind", "contract_number", "contract_date"], as_dict=True) or {}
    return {"N8": CONTRACT_KINDS.get(contract.get("contract_kind"), "Договір поставки"),
            "N81": contract.get("contract_number") or None,
            "N82": {"date": str(contract.contract_date)} if contract.get("contract_date") else None}


def _clean(values):
    return {k: v for k, v in values.items() if v is not None}


def invoice_steps(body, rows, invoice):
    """The steps of J1201016 / F1201016 (J1211001 for the reason 22): `Формирование_НН`."""
    exempt = any(r.get("G008") == EXEMPT for r in rows)
    header = {
        "N11": date_value(body.get("HFILL")),
        "N13": 1 if body.get("HORIG1") else "",
        "N14": body.get("HTYPR") or None,
        "N26": "Без ПДВ" if exempt else None,
        "N27": body.get("R01G1") or None,
        "N25": "1" if body.get("H03") else None,
        **_contract(invoice),
        "N4": body.get("HKBUY", ""), "N3": body.get("HNAMEBUY", ""), "DEPT_POK": body.get("HFBUY", ""),
        "N10": body.get("HBOS", ""), "INN": body.get("HKBOS", ""), "EDR_POK": body.get("HTINBUY", ""),
        "KB": body.get("HKB", ""),
        "PZOB": 2 if exempt else None,
        "N2_11": body.get("HNUM", ""),
        "N2_12": body.get("HNUM1") or None, "N2_13": body.get("HNUM2") or None,
        "N2_1": full_number(body, "HNUM", "HNUM1", "HNUM2"),
        "FIRM_NAME": body.get("HNAMESEL", ""), "FIRM_INN": body.get("HKSEL", ""),
        "EDRPOU": body.get("HTINSEL", ""), "KS": body.get("HKS", ""),
        "NAKL_TYPE": 1,
        "N16": body.get("R03G10S") or body.get("R003G10S") or None,
    }
    if body.get("HTYPR") in ("22", "07"):
        header.update({"FCON": 1 if body.get("R001G3") else None, "CONDT": date_value(body.get("R001G1D")),
                       "CONNUM": body.get("R001G2S") or None, "CUSTDECDT": date_value(body.get("R002G1D")),
                       "CUSTDECNUM": body.get("R002G2S") or None})
    table = []
    for number, r in enumerate(rows, 1):
        table.append(_clean({
            "TAB1_A1": number, "TAB1_A13": r.get("G3S", ""), "TAB1_A131": r.get("G4", ""),
            "TAB1_A132": 1 if r.get("G32") else None, "TAB1_A1322": 1 if r.get("G322") else None,
            "TAB1_A133": r.get("G33", ""), "TAB1_A14": r.get("G4S", ""), "TAB1_A141": r.get("G105_2S", ""),
            "TAB1_A15": num(r["G5"]) if num(r.get("G5")) else None,
            "TAB1_A16": num(r["G6"]) if num(r.get("G6")) else None,
            "TAB1_A8": r.get("G008", ""), "TAB1_A9": r.get("G009", ""),
            "TAB1_A10": num(r.get("G010")), "TAB1_A20": num(r.get("G11_10")),
            "TAB1_A11": num(r["G011"]) if r.get("G011") else None,
        }))
    totals = {
        "UKTPRESENCE": presence(rows, "G4"), "SERVICEPRESENCE": presence(rows, "G33"),
        "A3_11": num(body["R02G11"]) if body.get("R02G11") else None,
        "A5_7": num(body.get("R01G7")), "A6_7": num(body.get("R03G7")), "A6_11": num(body.get("R03G11")),
        "A5_71": num(body.get("R01G109")), "A6_71": num(body.get("R03G109")),
        "A5_72": num(body.get("R01G14")), "A6_72": num(body.get("R03G14")),
        "A5_8": num(body.get("R01G8")), "A5_9": num(body.get("R01G9")), "A5_10": num(body.get("R01G10")),
        "A7_11": num(body.get("R04G11")),
    }
    return [{"dataset": "", "rows": [_clean(header)]}, {"dataset": "TAB1", "rows": table},
            {"dataset": "", "rows": [_clean(totals)]}]


def adjustment_steps(body, rows, adjustment, invoice):
    """The steps of J1201216 / F1201216 (J1211201 for the reason 22): `Формирование_Дод2`."""
    from beeone_app.vat.integrations import erpn_body

    reason = erpn_body.reason_code_of(invoice)
    exempt = any(r.get("G008") == EXEMPT for r in rows)
    header = {
        "N1_11": body.get("HNUM", ""), "N1_12": body.get("HNUM1") or None, "N1_13": body.get("HNUM2") or None,
        "N1": full_number(body, "HNUM", "HNUM1", "HNUM2"),
        "N2_11": body.get("HPODNUM", ""), "N2_12": body.get("HPODNUM1") or "", "N2_13": body.get("HPODNUM2") or "",
        "N12": date_value(body.get("HFILL")), "N15": date_value(body.get("HFILL")),
        "N2": date_value(body.get("HPODFILL")),
        "PZOB": 2 if exempt else None,
        "N16": 1 if body.get("HERPN") else 0,
        "N17": 1 if reason else "", "N18": reason or "",
        "N3": body.get("HNAMEBUY", ""), "N4": body.get("HKBUY", ""), "DEPT_POK": body.get("HFBUY", ""),
        "EDR_POK": body.get("HTINBUY", ""), "KB": body.get("HKB", ""),
        **_contract(adjustment if adjustment.get("contract") else invoice),
        "N10": body.get("HBOS", ""), "INN": body.get("HKBOS", ""), "NAKL_TYPE": 1,
        "FIRM_NAME": body.get("HNAMESEL", ""), "FIRM_INN": body.get("HKSEL", ""),
        "EDRPOU": body.get("HTINSEL", ""), "KS": body.get("HKS", ""),
        "N26": 1 if body.get("HERPN0") else 0,
        "N30": body.get("R01G1") or None,
        "N28": "Без ПДВ" if exempt else None,
        "N29": body.get("R03G10S") or body.get("R003G10S") or None,
    }
    if reason in ("22", "07"):
        header.update({"FCON": 1 if body.get("R001G3") else None, "CONDT": date_value(body.get("R001G1D")),
                       "CONNUM": body.get("R001G2S") or None, "CUSTDECDT": date_value(body.get("R002G1D")),
                       "CUSTDECNUM": body.get("R002G2S") or None})
    table = []
    for number, r in enumerate(rows, 1):
        table.append(_clean({
            "TAB1_A": number, "TAB1_A01": r.get("G001") or "", "TAB1_A21": r.get("G21") or "",
            "TAB1_A22": r.get("G22") or "", "TAB1_A3": r.get("G3S", ""), "TAB1_A31": r.get("G4", ""),
            "TAB1_A32": (1 if r.get("G32") else 0) if "G32" in r else None,
            "TAB1_A322": 1 if r.get("G322") else None,
            "TAB1_A33": r.get("G33", ""), "TAB1_A4": r.get("G4S", ""), "TAB1_A41": r.get("G105_2S", ""),
            "TAB1_A5": num(r.get("G5")), "TAB1_A6": num(r.get("G6")),
            "TAB1_A7": num(r["G7"]) if num(r.get("G7")) else None,
            "TAB1_A8": num(r["G8"]) if num(r.get("G8")) else None,
            "TAB1_A011": num(r.get("G008")), "TAB1_A013": num(r.get("G010")), "TAB1_A012": r.get("G009", ""),
            "TAB1_A020": num(r.get("G11_10")), "TAB1_A014": num(r["G011"]) if r.get("G011") else None,
        }))
    totals = {
        "UKTPRESENCE": presence(rows, "G4"), "SERVICEPRESENCE": presence(rows, "G33"),
        "A1_9": num(body.get("R01G9")), "A2_9": num(body.get("R02G9")),
        "A1_91": num(body.get("R01G111")), "A2_91": num(body.get("R02G111")),
        "A1_93": num(body.get("R01G14")), "A2_93": num(body.get("R03G14")),
        "A2_92": num(sum(Decimal(str(num(body.get(k)))) for k in ("R02G9", "R02G111", "R03G14"))),
        "A1_10": num(body.get("R007G03")), "A1_101": num(body.get("R006G03")), "A1_11": num(body.get("R01G11")),
    }
    return [{"dataset": "", "rows": [_clean(header)]}, {"dataset": "TAB1", "rows": table},
            {"dataset": "", "rows": [_clean(totals)]}]


# ---------------------------------------------------------------- the payloads


def medoc_id(doctype, name):
    """The ExDocID of a document: a stable GUID of the site, the doctype and the name (as the GUID of 1С)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"beeone_app://{frappe.local.site}/{doctype}/{name}")).upper()


def period_of(head):
    """PDate of «Медова стиковка»: the first day of the month of the document."""
    return f"{head['PERIOD_YEAR']}-{cint(head['PERIOD_MONTH']):02d}-01"


def payload_of(doctype, name):
    """{doctype, name, id, blank, period, edrpou, steps} of one document; MedocExportError when it cannot go."""
    from beeone_app.vat.integrations import erpn

    if doctype == INVOICE:
        file_name, data = erpn.invoice_xml(name)
        medoc_export.check_xsd(file_name, data)
        head, body, rows = parse_declar(data)
        steps = invoice_steps(body, rows, frappe.get_doc(INVOICE, name))
    elif doctype == ADJUSTMENT:
        file_name, data = erpn.adjustment_xml(name)
        medoc_export.check_xsd(file_name, data)
        head, body, rows = parse_declar(data)
        adjustment = frappe.get_doc(ADJUSTMENT, name)
        steps = adjustment_steps(body, rows, adjustment, frappe.get_doc(INVOICE, adjustment.tax_invoice))
    elif doctype == REPORT:
        raise MedocExportError(_("Звіти поки передаються в M.E.Doc файлом XML: «Зберегти XML» і «Імпорт» у M.E.Doc"))
    else:
        raise MedocExportError(_("Документ {0} не передається в M.E.Doc").format(_(doctype)))
    return {"doctype": doctype, "name": name, "id": medoc_id(doctype, name), "blank": blank_of(head),
            "period": period_of(head), "edrpou": body.get("HTINSEL") or head.get("TIN"), "steps": steps}


TRANSFERABLE = (INVOICE, ADJUSTMENT, REPORT)


def payloads_of(doctype, name, universal=False):
    """The documents of M.E.Doc of one document of BeeOne: one, or a report with its appendices; `universal` — as
    «Універсальний документ» with the PDF of the print form (medoc_universal)."""
    if universal:
        from beeone_app.tax_reporting import medoc_universal

        return [medoc_universal.payload_of(doctype, name)]
    if doctype == REPORT:
        from beeone_app.tax_reporting import medoc_forms

        return medoc_forms.report_payloads(name)
    from beeone_app.tax_reporting import medoc_primary

    if doctype in medoc_primary.DOCTYPES:
        return [medoc_primary.payload_of(doctype, name)]
    return [payload_of(doctype, name)]


@frappe.whitelist(methods=["POST"])
def payloads(items):
    """The payloads of the checked rows for /v1/push of the connector: {docs, errors, calibrate}.

    `calibrate` — the blanks of reports M.E.Doc has not taught yet (medoc_forms): the page has the connector learn
    them and asks again; such a report is neither a document nor an error of this answer."""
    from beeone_app.tax_reporting import medoc_forms, medoc_primary

    docs, errors, calibrate = [], [], {}
    for doctype, name, universal in _items(items):
        frappe.get_doc(doctype, name).check_permission("read")
        try:
            docs.extend(payloads_of(doctype, name, universal))
        except medoc_forms.MissingForms as exc:
            for form in json.loads(str(exc)):
                calibrate[form["blank"]] = form
        except Exception as exc:  # noqa: BLE001 — any failure of a generator is the error of this document
            if not isinstance(exc, frappe.ValidationError):
                frappe.log_error(title=f"M.E.Doc стикування: {doctype} {name}")
            errors.append({"doctype": doctype, "name": name, "error": medoc_export._error_text(exc)})
    frappe.clear_messages()
    return {"docs": docs, "errors": errors, "calibrate": list(calibrate.values())}


def _items(items):
    from beeone_app.tax_reporting import medoc_primary

    items = frappe.parse_json(items) if isinstance(items, str) else items
    out = []
    for item in items or []:
        doctype, name = (item.get("doctype"), item.get("name")) if isinstance(item, dict) else item[:2]
        universal = bool(cint(item.get("universal"))) if isinstance(item, dict) else False
        if not universal and doctype not in TRANSFERABLE and doctype not in medoc_primary.DOCTYPES:
            frappe.throw(_("Документ {0} не передається в M.E.Doc").format(_(doctype)))
        if (doctype, name, universal) not in out:
            out.append((doctype, name, universal))
    return out


# ---------------------------------------------------------------- the states


def _state(doctype, name):
    found = frappe.db.get_value(STATE, {"reference_doctype": doctype, "reference_name": name}, "name")
    if found:
        return frappe.get_doc(STATE, found)
    return frappe.get_doc({"doctype": STATE, "reference_doctype": doctype, "reference_name": name,
                           "organization": frappe.db.get_value(doctype, name, "organization"),
                           "medoc_id": medoc_id(doctype, name)})


def _apply(state, result):
    for field in ("send_status", "doc_status"):
        if result.get(field) is not None:
            state.set(field, cint(result[field]))
    state.status_checked_at = now_datetime()


@frappe.whitelist(methods=["POST"])
def save_results(results):
    """The answer of /v1/push: a state per transferred document of BeeOne and a record of «MEDoc Export Log».
    A report with its appendices is transferred when all its documents are; its state keeps the main document."""
    results = frappe.parse_json(results) if isinstance(results, str) else results
    grouped = {}
    for result in results or []:
        grouped.setdefault((result.get("doctype"), result.get("name")), []).append(result)
    for (doctype, name), parts in grouped.items():
        if not doctype or not all(p.get("ok") for p in parts):
            continue
        frappe.get_doc(doctype, name).check_permission("read")
        main = next((p for p in parts if not p.get("parent")), parts[0])
        state = _state(doctype, name)
        state.medoc_id = main.get("id") or state.medoc_id
        state.transferred_at, state.transferred_by = now_datetime(), frappe.session.user
        _apply(state, main)
        state.flags.ignore_permissions = True
        state.save()
        medoc_export.mark(doctype, name, "connector", state.medoc_id)
    return states(list(grouped))


@frappe.whitelist(methods=["POST"])
def save_statuses(statuses):
    """The answer of /v1/status: {medoc_id: {send_status, doc_status} | null} → the states of the documents."""
    statuses = frappe.parse_json(statuses) if isinstance(statuses, str) else statuses
    if not statuses:
        return {}
    touched = []
    for row in frappe.get_all(STATE, filters={"medoc_id": ["in", list(statuses)]},
                              fields=["name", "reference_doctype", "reference_name", "medoc_id"]):
        result = statuses.get(row.medoc_id)
        if not result or not frappe.has_permission(row.reference_doctype, "read", doc=row.reference_name):
            continue
        state = frappe.get_doc(STATE, row.name)
        _apply(state, result)
        state.flags.ignore_permissions = True
        state.save()
        touched.append((row.reference_doctype, row.reference_name))
    return states(touched)


def status_texts(row):
    send, doc = row.get("send_status"), row.get("doc_status")
    sent = SEND_STATUSES.get(send, "") if send is not None else ""
    text = ", ".join(t for t in (sent, DOC_STATUSES.get(doc, "") if doc is not None else "") if t)
    return {"status": text, "erpn": ERPN_STATUSES.get(send, "") if send is not None else ""}


def states(items):
    """{"<doctype>\x01<name>": {medoc_id, transferred_at, status, erpn, send_status, doc_status}}."""
    out = {}
    by_doctype = {}
    for doctype, name in items:
        by_doctype.setdefault(doctype, []).append(name)
    for doctype, names in by_doctype.items():
        for row in frappe.get_all(STATE, filters={"reference_doctype": doctype, "reference_name": ["in", names]},
                                  fields=["reference_name", "medoc_id", "transferred_at", "send_status",
                                          "doc_status"]):
            out[f"{doctype}\x01{row.reference_name}"] = {
                "medoc_id": row.medoc_id, "transferred_at": str(row.transferred_at or ""),
                "send_status": row.send_status, "doc_status": row.doc_status, **status_texts(row)}
    return out


# ---------------------------------------------------------------- the page


def _rows(doctype, names):
    if doctype == INVOICE:
        fields = ["name", "invoice_number as number", "invoice_date as date", "counterparty", "buyer_name",
                  "buyer_tin as tin", "total_base as base", "total_vat as vat", "total_amount as total",
                  "erpn_status"]
    else:
        fields = ["name", "adjustment_number as number", "adjustment_date as date", "counterparty",
                  "delta_base as base", "delta_vat as vat", "erpn_status", "tax_invoice"]
    rows = frappe.get_all(doctype, filters={"name": ["in", names]}, fields=fields)
    parties = {p.name: p for p in frappe.get_all(
        "Counterparty", filters={"name": ["in", list({r.counterparty for r in rows if r.counterparty})]},
        fields=["name", "counterparty_name", "itn"])}
    out = {}
    for r in rows:
        party = parties.get(r.counterparty) or {}
        out[r.name] = {
            "number": r.number, "date": str(r.date or ""),
            "party": r.get("buyer_name") or party.get("counterparty_name") or r.counterparty or "",
            "tin": r.get("tin") or party.get("itn") or "",
            "base": float(r.base or 0), "vat": float(r.vat or 0),
            "total": float(r.get("total") if r.get("total") is not None else (r.base or 0) + (r.vat or 0)),
            "erpn_status": r.erpn_status,
        }
    return out


@frappe.whitelist()
def tax_documents(organization, date_from, date_to, kind=None, counterparty=None, counterparty_exclude=0):
    """«Податкові документи»: the posted tax invoices and adjustments of the period, with the states of M.E.Doc."""
    if not organization:
        frappe.throw(_("Виберіть організацію"))
    frappe.has_permission("Organization", doc=organization, throw=True)
    from beeone_app.company.report_organization import remember

    remember([organization])
    groups = {"invoices": ["invoices"], "adjustments": ["adjustments"]}.get(kind, ["invoices", "adjustments"])
    items = [(d, n) for d, n in medoc_export.documents_of_period(organization, getdate(date_from), getdate(date_to),
                                                                 groups)
             if frappe.has_permission(d, "read", doc=n)]
    if counterparty:
        party = {d: set(frappe.get_all(d, filters={"name": ["in", [n for dd, n in items if dd == d] or [""]],
                                                   "counterparty": counterparty}, pluck="name"))
                 for d in (INVOICE, ADJUSTMENT)}
        exclude = cint(counterparty_exclude)
        items = [(d, n) for d, n in items if (n in party[d]) != bool(exclude)]
    data = {d: _rows(d, [n for dd, n in items if dd == d]) for d in (INVOICE, ADJUSTMENT) if any(
        dd == d for dd, _n in items)}
    known = states(items)
    rows = []
    for doctype, name in items:
        row = data[doctype][name]
        state = known.get(f"{doctype}\x01{name}") or {}
        rows.append({"doctype": doctype, "name": name, "type": medoc_export.TITLES[doctype],
                     "medoc_id": state.get("medoc_id") or medoc_id(doctype, name), **row,
                     "transferred_at": state.get("transferred_at") or None,
                     "status": state.get("status") or "", "erpn": state.get("erpn") or ""})
    return {"rows": rows}


@frappe.whitelist()
def reports(organization, date_from, date_to, ready_only=1):
    """«Звітність»: the regulated reports with an XML of ДПС whose period ends in the period, with their forms and the
    states of M.E.Doc; `forms` — whether every blank of the report is taught to M.E.Doc already."""
    if not organization:
        frappe.throw(_("Виберіть організацію"))
    frappe.has_permission("Organization", doc=organization, throw=True)
    items = [(d, n) for d, n in medoc_export.documents_of_period(organization, getdate(date_from), getdate(date_to),
                                                                 ["reports", "statistics"], ready_only)
             if frappe.has_permission(d, "read", doc=n)]
    exported = medoc_export.last_exports(items)
    known = states(items)
    rows = []
    for doctype, name in items:
        doc = frappe.db.get_value(REPORT, name, ["report_kind", "period_from", "period_to", "status", "report_type"],
                                  as_dict=True)
        last = exported.get((doctype, name))
        state = known.get(f"{doctype}\x01{name}") or {}
        rows.append({"doctype": doctype, "name": name, "code": doc.report_kind,
                     "title": frappe.db.get_value("Report Kind", doc.report_kind, "title") or doc.report_kind,
                     "period_from": str(doc.period_from or ""), "period_to": str(doc.period_to or ""),
                     "report_status": doc.status, "report_type": doc.report_type,
                     "medoc_id": state.get("medoc_id"), "transferred_at": state.get("transferred_at") or None,
                     "status": state.get("status") or "", "send_status": state.get("send_status"),
                     "doc_status": state.get("doc_status"),
                     "exported_at": str(last["exported_at"]) if last else None})
    return {"rows": rows}


@frappe.whitelist()
def settings():
    """The defaults of the page: the organization and its ЄДРПОУ, the period, the port and the downloads."""
    defaults = medoc_export.defaults()
    organizations = {o.name: {"title": o.title, "edrpou": o.edrpou or o.rnokpp or "", "dept": ""}
                     for o in frappe.get_list("Organization", fields=["name", "title", "edrpou", "rnokpp"])}
    from beeone_app.tax_reporting import medoc_primary

    return {**defaults, "port": PORT, "connector_version": CONNECTOR_VERSION, "organizations": organizations,
            "primary_kinds": {d: k["title"] for d, k in medoc_primary.DOCTYPES.items()},
            "downloads": {"x64": "/assets/beeone_app/medoc/beeone-medoc.exe",
                          "x86": "/assets/beeone_app/medoc/beeone-medoc-32.exe"}}
