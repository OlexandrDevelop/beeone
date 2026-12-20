# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the VAT return: J0200126 (Податкова декларація з ПДВ, наказ МФУ № 21 у редакції наказу № 400 від
09.08.2024, in force from the period of the August 2024 declarations) with its appendices of the same edition:

- Д1 — J0200526 «Відомості про суми ПДВ, зазначені у ПН/РК, не зареєстрованих в ЄРПН, та про податковий кредит»:
  table 1.1 (T111) the tax invoices of the period not registered in ЄРПН on the day of filling, 1.2.1 (T121) such
  adjustments of the liabilities, 2.1 (T21) the tax credit by supplier and period of the tax invoice, 2.2 (T22) the
  adjustments of the credit; by the rows of the appendix D1 of the report (fill.py → vat_return.appendix_rows);
- Д2 — J0215226 «Довідка про суму від'ємного значення…, яка зараховується до складу податкового кредиту наступного
  періоду»: line 21 of the declaration (R210GB) spread over the suppliers of table 2.1, the largest credit first (as the
  declarations 1С filed for the organization);
- Д3 — J0299826 «Заява про повернення суми бюджетного відшкодування»: when line 20.2 is filled — the period, the sum of
  line 20.2.1 and the account of the organization (its main bank account).

A correction of a filed declaration is the уточнюючий розрахунок J0217026: every line in three columns — as filed (the
newest filed declaration of the period, «4»), as corrected (this report) and the difference («6»). An individual
entrepreneur files the same forms with C_DOC F02 (F0200126, F0215226, F0299826, F0217026); the register of the forms of
ДПС (СКЗ 1.34, spr_doc.xml) has no Д1 of F02 in this edition, so its package has no Д1.

- Д5 — J0215726 «Розрахунок (перерахунок) частки використання товарів/послуг, необоротних активів в оподатковуваних
  операціях» (ПКУ ст. 199, T-3040): table 1 row 1 (199.2, 199.4: the volumes of the year, the share) in the declaration of
  the last period of the year, row 2 (199.3) in the first period of the supplies, table 2 the correction of the VAT by the
  tax invoices with the credit «pro_rata» (lines 4.x.1 of the declaration); by the rows of the appendix D5 of the report
  (fill.py → vat_return.d5_rows). An individual entrepreneur has no Д5 in the register of the forms (no F0215726).

Д4 (J0299326 пільги) and Д6 (J0215826) are not made: BeeOne keeps no data of them; the table 3 of Д5 (cash method) too.
The values come from the report (its rows by the map of the blank, `blanks.values.VAT_FIELDS`, its appendix rows by
the blank module); nothing is recomputed. The amounts of the declaration and of the «Усього» lines are whole hryvnias
(DGdecimal0), the rows of the tables keep the kopecks (Decimal2Column) — the builder formats both by the XSD.
"""

import json
from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, nowdate

from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.blanks.forms import vat_return as blank
from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount

C_DOC, C_DOC_PERSON, VERSION = "J02", "F02", "26"
MAIN, D1, D2, D3, D5, CORRECTING = "001", "005", "152", "998", "157", "170"
# the VAT columns of a table by the rate of a row: tables 1.1 / 1.2 / 2.1 (G7 G8 G9) and 2.2 (G5 G6 G7)
RATE_COLUMNS = {"basic": "G7", "r7": "G8", "r14": "G9"}
CREDIT_ADJUSTMENT_COLUMNS = {"basic": "G5", "r7": "G6", "r14": "G7"}
REGISTERED = "registered"
FIRST_YEAR = 1981  # the least year of YearColumn of ДПС
FILED = ("sent", "accepted")  # the states of a declaration a correction corrects
# the fields of the declaration without the columns «as filed» / «difference» in J0217026
SINGLE_FIELDS = ("R191G3",)


def documents(doc) -> list[Document]:
    """The declaration (or the уточнюючий розрахунок) first, then Д1 (when the report has its rows), Д2 (when line 21
    carries a negative value) and Д3 (when line 20.2 is filled)."""
    person = frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") not in (None, "",
                                                                                                  "legal_entity")
    c_doc = C_DOC_PERSON if person else C_DOC
    correcting = (doc.report_type or "original") == "correcting"
    # the day of filling: of a filed report — its filing (the tax invoices registered later stay in table 1.1)
    fill = getdate(doc.get("filed_on") or doc.flags.get("xml_fill_date") or nowdate())
    org = _organization(doc, person)
    signers = _signers(doc.organization)
    lines = {r.row_code: flt(r.value) for r in doc.get("rows") or []}
    rows = blank._invoices(doc)
    # the register of the forms of ДПС has no Д1 of an individual entrepreneur (F02 005) in this edition
    appendix_1 = _appendix_1(rows, fill) if rows and not person else None
    appendix_2 = _appendix_2(doc, lines, appendix_1) if appendix_1 else None
    appendix_3 = _appendix_3(doc, lines)
    appendix_5 = None if person else _appendix_5(doc)

    head = {"HNAME": org["HNAME"], "HTIN": org["HTIN"], "HNPDV": org["HNPDV"], "HLOC": org["HLOC"],
            "HTEL": org["HTEL"], "HEMAIL": org["HEMAIL"], "HSTI": org["HSTI"]}
    marks = {"HD1": bool(appendix_1), "HD2": bool(appendix_2), "HD3": bool(appendix_3), "HD5": bool(appendix_5), "HFILL": fill, **signers}
    declaration = _declaration_lines(lines)
    if correcting:
        filed = _filed_lines(doc)
        body = {"HZY": fill.year, "HZM": fill.month, "HZYP": _period(doc)["HZY"], "HZMP": _period(doc)["HZM"],
                **head, **_correction(declaration, _declaration_lines(filed)), **marks}
        out = [Document(c_doc, CORRECTING, VERSION, body, title=_("Уточнюючий розрахунок з ПДВ"))]
    else:
        body = {**_choice(doc, ("HZ", "HZN")), **_period(doc), **head, **declaration, **marks}
        out = [Document(c_doc, MAIN, VERSION, body, title=_("Декларація з ПДВ"))]
    for sub, data, title in ((D1, appendix_1, _("Додаток Д1")), (D2, appendix_2, _("Додаток Д2")),
                             (D3, appendix_3, _("Додаток Д3")), (D5, appendix_5, _("Додаток Д5"))):
        if data:
            top = {**_choice(doc, ("HZ", "HZN", "HZU")), **_period(doc), "HNAME": org["HNAME"], "HTIN": org["HTIN"],
                   "HNPDV": org["HNPDV"]}
            out.append(Document(c_doc, sub, VERSION, {**top, **data, "HFILL": fill, **signers}, title=title))
    return out


# ---------------------------------------------------------------- the head and the declaration


def _organization(doc, person=False):
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp",
                                                                  "vat_number", "legal_address", "phone", "email"],
                              as_dict=True) or {}
    office = frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                                 "tax_office_name")
    # an individual entrepreneur is named by the РНОКПП (DGHTINF), a legal entity by the ЄДРПОУ (DGHTINJ)
    tin = (org.get("rnokpp") or org.get("edrpou")) if person else (org.get("edrpou") or org.get("rnokpp"))
    return {"HNAME": org.get("full_name") or org.get("title") or doc.organization,
            "HTIN": tin, "HNPDV": org.get("vat_number"),
            "HLOC": org.get("legal_address"), "HTEL": org.get("phone"), "HEMAIL": org.get("email"),
            "HSTI": office or doc.get("tax_office_code")}


def _signers(organization):
    head, head_tin = values._person(organization, "head")
    buh, buh_tin = values._person(organization, "chief_accountant")
    return {"HBOS": head, "HKBOS": head_tin, "HBUH": buh, "HKBUH": buh_tin}


def _choice(doc, options):
    kind = {"original": "HZ", "new_original": "HZN", "correcting": "HZU"}[doc.report_type or "original"]
    return {kind: True} if kind in options else {}


def _period(doc):
    end = getdate(doc.period_to)
    return {"HZY": end.year, "HZM": end.month}


def _declaration_lines(lines):
    """The R… elements of the declaration from the lines of the report (the map of the blank); 19.1 is the part of the
    negative value over the sum of art. 200¹.3 (the report keeps both)."""
    return {field: amount(sum(lines.get(code, 0.0) for code in codes)) for field, codes in values.VAT_FIELDS.items()}


def _filed_lines(doc):
    """The lines of the newest filed declaration of the period (the original, a new original or a correction) that the
    correction corrects."""
    filed = frappe.get_all(
        "Regulated Report",
        filters={"organization": doc.organization, "report_kind": doc.report_kind, "period_from": doc.period_from,
                 "period_to": doc.period_to, "status": ["in", list(FILED)], "name": ["!=", doc.name or ""]},
        fields=["name"], order_by="creation desc", limit=1)
    if not filed:
        raise XmlExportError(_("Уточнюючий розрахунок: за період {0} — {1} немає поданої декларації з ПДВ").format(
            doc.period_from, doc.period_to))
    return {r.row_code: flt(r.value) for r in frappe.get_all(
        "Regulated Report Row", filters={"parent": filed[0].name, "parenttype": "Regulated Report"},
        fields=["row_code", "value"], limit_page_length=0)}


def _correction(corrected, filed):
    """J0217026: every field as filed («…4»), as corrected and the difference («…6»)."""
    out = {}
    for field, value in corrected.items():
        if field in SINGLE_FIELDS:
            out[field] = value
            continue
        before = filed.get(field)
        out[f"{field}4"] = before
        out[field] = value
        out[f"{field}6"] = amount(flt(value) - flt(before))
    return out


# ---------------------------------------------------------------- Д1


def _appendix_1(rows, fill):
    supply = [r for r in rows if r.get("section") == "supply"]
    purchase = [r for r in rows if r.get("section") == "purchase"]
    status = _registration(supply)
    unregistered = [r for r in supply if not _registered(status.get((r.get("source_type"), r.get("source"))), fill)]
    data = {}
    data.update(_issued("T111", "R0111", [r for r in unregistered if not r.get("adjustment")]))
    data.update(_issued("T121", "R0121", [r for r in unregistered if r.get("adjustment")]))
    data.update(_credit([r for r in purchase if not r.get("adjustment")]))
    data.update(_credit_adjustments([r for r in purchase if r.get("adjustment")]))
    return {k: v for k, v in data.items() if v not in (None, {}, [])} or None


def _registration(rows):
    """{(doctype, name): (status, date)} of the tax invoices / adjustments behind the rows."""
    out = {}
    for doctype in {r.get("source_type") for r in rows if r.get("source_type")}:
        if not frappe.db.exists("DocType", doctype):
            continue
        meta = frappe.get_meta(doctype)
        if not meta.has_field("erpn_status"):
            continue
        names = [r["source"] for r in rows if r.get("source_type") == doctype and r.get("source")]
        fields = ["name", "erpn_status"] + (["erpn_reg_date"] if meta.has_field("erpn_reg_date") else [])
        for item in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=fields, limit_page_length=0):
            out[(doctype, item.name)] = (item.erpn_status, item.get("erpn_reg_date"))
    return out


def _registered(status, fill):
    """A row without a tax invoice of its own (a register line) counts as registered; a tax invoice registered after
    the day of filling is not registered for this declaration."""
    if status is None:
        return True
    state, day = status
    if state != REGISTERED:
        return False
    return not day or getdate(get_datetime(day)) <= fill


def _cell(value, empty=False):
    """A sum of a table row with its kopecks: the column types of ДПС (Decimal2Column) want two fraction digits and
    the builder knows the digits of the simple types only (`xml_export.Schema.digits`), so the text is made here."""
    value = flt(value, 2)
    return None if empty and not value else f"{value:.2f}"


def _tin(row):
    return blank.NON_PAYER_TIN if row.get("non_payer") or not row.get("tin") else str(row["tin"])


def _issued(table, total, rows):
    """Table 1.1 / 1.2.1: one row per tax invoice — buyer, date, number, base, VAT in the column of its rate."""
    rows = sorted(rows, key=lambda r: (_tin(r), r.get("invoice_date") or "", str(r.get("invoice_number") or "")))
    columns = OrderedDict((f"{table}RXXXX{c}", {}) for c in ("G2", "G3D", "G4S", "G6", "G7", "G8", "G9"))
    sums = {c: 0.0 for c in ("G6", "G7", "G8", "G9")}
    for n, r in enumerate(rows, 1):
        column = RATE_COLUMNS[blank._rate(r.get("base"), r.get("vat"))]
        columns[f"{table}RXXXXG2"][n] = _tin(r)
        columns[f"{table}RXXXXG3D"][n] = getdate(r["invoice_date"]) if r.get("invoice_date") else None
        columns[f"{table}RXXXXG4S"][n] = str(r.get("invoice_number") or "")
        columns[f"{table}RXXXXG6"][n] = _cell(r.get("base"))
        columns[f"{table}RXXXX{column}"][n] = _cell(r.get("vat"))
        sums["G6"] += flt(r.get("base"))
        sums[column] += flt(r.get("vat"))
    if not rows:
        return {}
    return {**{k: v for k, v in columns.items() if v}, **{f"{total}{c}": amount(v) for c, v in sums.items()}}


def _period_of(row):
    day = getdate(row["invoice_date"]) if row.get("invoice_date") else None
    if day and day.year < FIRST_YEAR:
        raise XmlExportError(_("Додаток Д1: неправильна дата {0} податкової накладної {1} (документ {2})").format(
            day, row.get("invoice_number") or "", row.get("source") or ""))
    return (day.year, day.month) if day else (None, None)


def _groups(rows, extra=lambda r: ()):
    """The rows of a credit table: one per supplier, period of the tax invoice (and the flags of `extra`)."""
    groups = OrderedDict()
    for r in sorted(rows, key=lambda r: (_tin(r), _period_of(r), extra(r))):
        key = (_tin(r), *_period_of(r), *extra(r))
        group = groups.setdefault(key, {"base": 0.0, "basic": 0.0, "r7": 0.0, "r14": 0.0, "vat": 0.0})
        group["base"] += flt(r.get("base"))
        group[blank._rate(r.get("base"), r.get("vat"))] += flt(r.get("vat"))
        group["vat"] += flt(r.get("vat"))
    return groups


def _fixed_assets(rows):
    """The tax invoices of a purchase of non-current assets (the purchase document has rows of assets): column 5 of
    table 2.1 and its line «у тому числі необоротні активи» (R0211)."""
    names = [r["source"] for r in rows if r.get("source_type") == "VAT Credit" and r.get("source")]
    if not names or not frappe.db.exists("DocType", "Incoming Tax Invoice"):
        return set()
    out = set()
    for item in frappe.get_all("Incoming Tax Invoice", filters={"name": ["in", names]},
                               fields=["name", "purchase_document_type", "purchase_document"], limit_page_length=0):
        doctype, name = item.purchase_document_type, item.purchase_document
        if not (doctype and name and frappe.db.exists("DocType", doctype)):
            continue
        table = frappe.get_meta(doctype).get_field("assets")
        if table and table.fieldtype == "Table" and frappe.db.exists(table.options, {"parent": name,
                                                                                     "parenttype": doctype}):
            out.add(item.name)
    return out


def _credit(rows):
    """Table 2.1: supplier, period (month, year) of the tax invoice, base, VAT by rate and in all."""
    if not rows:
        return {}
    assets = _fixed_assets(rows)
    groups = _groups(rows, lambda r: (int(r.get("source") in assets),))
    out = {f"T21RXXXX{c}": {} for c in ("G2", "G31", "G32", "G5", "G6", "G7", "G8", "G9", "G10")}
    sums = {c: 0.0 for c in ("G6", "G7", "G8", "G9", "G10")}
    asset_sums = {c: 0.0 for c in ("G6", "G7", "G8", "G10")}
    for n, ((tin, year, month, asset), g) in enumerate(groups.items(), 1):
        cells = {"G2": tin, "G31": month, "G32": year, "G5": bool(asset), "G6": _cell(g["base"]),
                 "G7": _cell(g["basic"], empty=True), "G8": _cell(g["r7"], empty=True),
                 "G9": _cell(g["r14"], empty=True), "G10": _cell(g["vat"])}
        for c, v in cells.items():
            out[f"T21RXXXX{c}"][n] = v
        for c, key in (("G6", "base"), ("G7", "basic"), ("G8", "r7"), ("G9", "r14"), ("G10", "vat")):
            sums[c] += g[key]
            if asset and c in asset_sums:
                asset_sums[c] += g[key]
    out = {k: v for k, v in out.items() if any(x not in (None, False) for x in v.values())}
    out.update({f"R021{c}": amount(v) for c, v in sums.items()})
    out.update({f"R0211{c}": amount(v) for c, v in asset_sums.items()})
    return out


def _credit_adjustments(rows):
    """Table 2.2: supplier, period of the adjusted tax invoice, the base and the VAT by rate (+/-), in all."""
    if not rows:
        return {}
    out = {f"T22RXXXX{c}": {} for c in ("G2", "G311", "G312", "G4", "G5", "G6", "G7", "G8")}
    sums = {c: 0.0 for c in ("G4", "G5", "G6", "G7", "G8")}
    for n, ((tin, year, month), g) in enumerate(_groups(rows).items(), 1):
        cells = {"G2": tin, "G311": month, "G312": year, "G4": _cell(g["base"]), "G5": _cell(g["basic"], empty=True),
                 "G6": _cell(g["r7"], empty=True), "G7": _cell(g["r14"], empty=True), "G8": _cell(g["vat"])}
        for c, v in cells.items():
            out[f"T22RXXXX{c}"][n] = v
        for c, key in (("G4", "base"), ("G5", "basic"), ("G6", "r7"), ("G7", "r14"), ("G8", "vat")):
            sums[c] += g[key]
    out = {k: v for k, v in out.items() if any(x is not None for x in v.values())}
    out.update({f"R022{c}": amount(v) for c, v in sums.items()})
    return out


# ---------------------------------------------------------------- Д2


def _appendix_2(doc, lines, appendix_1):
    """Line 21 (the negative value carried to the next period) by the suppliers of table 2.1, the largest credit first:
    the period of the declaration, the supplier, the period of its tax invoices, the sum."""
    rest = amount(sum(lines.get(code, 0.0) for code in values.VAT_FIELDS["R210GB"]))
    if not rest:
        return None
    credit = [(appendix_1["T21RXXXXG10"][n], appendix_1["T21RXXXXG2"][n], appendix_1["T21RXXXXG31"][n],
               appendix_1["T21RXXXXG32"][n]) for n in (appendix_1.get("T21RXXXXG10") or {})
              if flt(appendix_1["T21RXXXXG10"][n]) > 0]
    if not credit:
        return None
    end = getdate(doc.period_to)
    out = {f"T1RXXXX{c}": {} for c in ("G2", "G3", "G4", "G51", "G52", "G6", "G10")}
    total = 0.0
    for n, (vat, tin, month, year) in enumerate(sorted(credit, key=lambda c: -flt(c[0])), 1):
        part = min(flt(vat, 2), flt(rest - total, 2))
        if part <= 0:
            break
        for c, v in (("G2", end.month), ("G3", end.year), ("G4", tin), ("G51", month), ("G52", year),
                     ("G6", _cell(part)), ("G10", _cell(part))):
            out[f"T1RXXXX{c}"][n] = v
        total += part
    out.update({"R01G6": amount(total), "R01G10": amount(total)})
    return out


def _appendix_5(doc):
    """Д5: table 1 (the share of the year, row 1, or of the first period, row 2) and table 2 (the correction of the VAT by
    the tax invoices of art. 199.1 by the rate: the base G6-G8, the VAT G9-G11); the rows are those of the report."""
    rows = [json.loads(r.data or "{}") for r in doc.get("appendix_rows") or [] if r.appendix_code in ("D5", "Д5")]
    if not rows:
        return None
    out = {}
    for row in (r for r in rows if r.get("table") == 1):
        n = int(row.get("row") or 1)
        share = flt(row.get("share"), 2)
        out.update({f"R01{n}G4": amount(row.get("total")), f"R01{n}G5": amount(row.get("taxable")),
                    f"R01{n}G6": share, f"R01{n}G7": flt(100 - share, 2) if flt(row.get("total")) else None})
    adjustments = [r for r in rows if r.get("table") == 2]
    if adjustments:
        columns = {c: {} for c in ("G2D", "G3S", "G4D", "G5S", "G6", "G7", "G8", "G9", "G10", "G11")}
        sums = {c: 0.0 for c in ("G6", "G7", "G8", "G9", "G10", "G11")}
        base_column, vat_column = {20: "G6", 7: "G7", 14: "G8"}, {20: "G9", 7: "G10", 14: "G11"}
        for n, row in enumerate(adjustments, 1):
            columns["G2D"][n] = getdate(row["date"]) if row.get("date") else None
            columns["G3S"][n] = str(row.get("number") or "")
            columns["G4D"][n] = None
            columns["G5S"][n] = ""
            for column in ("G6", "G7", "G8", "G9", "G10", "G11"):
                columns[column][n] = None
            columns[base_column[row["percent"]]][n] = _cell(row["base"])
            columns[vat_column[row["percent"]]][n] = _cell(row["vat"])
            sums[base_column[row["percent"]]] += flt(row["base"])
            sums[vat_column[row["percent"]]] += flt(row["vat"])
        out.update({f"T2RXXXX{c}": v for c, v in columns.items()})
        out.update({f"R02{c}": amount(v) for c, v in sums.items()})
    return out or None


def _appendix_3(doc, lines):
    """Д3 — the application for the budget refund (line 20.2): the period, the sum of line 20.2.1 to the account of the
    payer (the main bank account of the organization). The refund against other payments (20.2.2) needs the codes of the
    budget classification of those payments, which BeeOne does not keep: such a refund is not made in XML."""
    refund = amount(sum(lines.get(code, 0.0) for code in values.VAT_FIELDS["R202GB"]))
    if not refund:
        return None
    if amount(sum(lines.get(code, 0.0) for code in values.VAT_FIELDS["R2022GB"])):
        raise XmlExportError(_("Рядок 20.2.2 (зарахування бюджетного відшкодування в рахунок інших платежів): коди "
                               "платежів додатка Д3 не ведуться в BeeOne, заява формується лише на рахунок платника"))
    account = frappe.db.get_value("Organization", doc.organization, "main_bank_account")
    bank = frappe.db.get_value("Bank Account", account, ["iban", "bank"], as_dict=True) if account else None
    if not (bank and bank.iban):
        raise XmlExportError(_("Додаток Д3: вкажіть основний банківський рахунок (IBAN) організації {0}").format(
            doc.organization))
    end = getdate(doc.period_to)
    return {"R0303G2": end.month, "R0303G3": end.year,
            "R0304G2": amount(sum(lines.get(code, 0.0) for code in values.VAT_FIELDS["R2021GB"])),
            "R0305G1S": bank.iban.replace(" ", ""),
            "R0305G3S": (frappe.db.get_value("Bank", bank.bank, "title") if bank.bank else None) or None}
