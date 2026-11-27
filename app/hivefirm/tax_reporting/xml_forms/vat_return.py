# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the VAT return: J0200126 (Податкова декларація з ПДВ, наказ МФУ № 21 у редакції наказу № 400 від
09.08.2024, in force from the period of the August 2024 declarations) with its appendices of the same edition:

- Д1 — J0200526 «Відомості про суми ПДВ, зазначені у ПН/РК, не зареєстрованих в ЄРПН, та про податковий кредит»:
  table 1.1 (T111) the tax invoices of the period not registered in ЄРПН on the day of filling, 1.2.1 (T121) such
  adjustments of the liabilities, 2.1 (T21) the tax credit by supplier and period of the tax invoice, 2.2 (T22) the
  adjustments of the credit; by the rows of the appendix D1 of the report (fill.py → vat_return.appendix_rows);
- Д2 — J0215226 «Довідка про суму від'ємного значення…, яка зараховується до складу податкового кредиту наступного
  періоду»: line 21 of the declaration (R210GB) spread over the suppliers of table 2.1, the largest credit first (as the
  declarations 1С filed for the organization).

Д3 (J0299826 заява про бюджетне відшкодування), Д4 (J0299326 пільги), Д5 (J0215726 частка використання) and Д6
(J0215826) are not made: HiveFirm keeps no data of them (a refund, a privilege, a pro rata share are entered by hand).
The values come from the report (its rows by the map of the blank, `blanks.values.VAT_FIELDS`, its appendix rows by
the blank module); nothing is recomputed. The amounts of the declaration and of the «Усього» lines are whole hryvnias
(DGdecimal0), the rows of the tables keep the kopecks (Decimal2Column) — the builder formats both by the XSD.
"""

from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, nowdate

from hivefirm.tax_reporting.blanks import values
from hivefirm.tax_reporting.blanks.forms import vat_return as blank
from hivefirm.tax_reporting.xml_export import Document, XmlExportError
from hivefirm.tax_reporting.xml_forms import amount

C_DOC, VERSION = "J02", "26"
MAIN, D1, D2 = "001", "005", "152"
# the VAT columns of a table by the rate of a row: tables 1.1 / 1.2 / 2.1 (G7 G8 G9) and 2.2 (G5 G6 G7)
RATE_COLUMNS = {"basic": "G7", "r7": "G8", "r14": "G9"}
CREDIT_ADJUSTMENT_COLUMNS = {"basic": "G5", "r7": "G6", "r14": "G7"}
REGISTERED = "registered"
FIRST_YEAR = 1981  # the least year of YearColumn of ДПС


def documents(doc) -> list[Document]:
    """The declaration first, then Д1 (when the report has its rows) and Д2 (when line 21 carries a negative value), and Д3 (when line 20.2 > 0)."""
    if (doc.report_type or "original") == "correcting":
        raise XmlExportError(_("Уточнення декларації з ПДВ подається уточнюючим розрахунком (J0217026): він ще не "
                               "формується"))
    if frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") not in (None, "", "legal_entity"):
        raise XmlExportError(_("Декларація з ПДВ фізичної особи (F02) ще не формується в XML"))
    # the day of filling: of a filed report — its filing (the tax invoices registered later stay in table 1.1)
    fill = getdate(doc.get("filed_on") or nowdate())
    org = _organization(doc)
    signers = _signers(doc.organization)
    lines = {r.row_code: flt(r.value) for r in doc.get("rows") or []}
    rows = blank._invoices(doc)
    appendix_1 = _appendix_1(rows, fill) if rows else None
    appendix_2 = _appendix_2(doc, lines, appendix_1) if appendix_1 else None

    # Check if D3 should be included (line 20.2 / R202GB > 0)
    return_sum = flt(lines.get("20.2", 0))
    appendix_3 = _appendix_3(doc, org) if return_sum > 0 else None

    body = {**_choice(doc, ("HZ", "HZN")), **_period(doc), "HNAME": org["HNAME"], "HTIN": org["HTIN"],
            "HNPDV": org["HNPDV"], "HLOC": org["HLOC"], "HTEL": org["HTEL"], "HEMAIL": org["HEMAIL"],
            "HSTI": org["HSTI"]}
    body.update(_declaration_lines(lines))
    if appendix_1:
        # line 10.1 column A: the base of the credit of the period is the total of table 2.1 of Д1
        body["R101GA"] = appendix_1.get("R021G6")
    body.update({"HD1": bool(appendix_1), "HD2": bool(appendix_2), "HD3": bool(appendix_3), "HFILL": fill, **signers})
    out = [Document(C_DOC, MAIN, VERSION, body, title=_("Декларація з ПДВ"))]
    for sub, data, title in ((D1, appendix_1, _("Додаток Д1")), (D2, appendix_2, _("Додаток Д2"))):
        if data:
            head = {**_choice(doc, ("HZ", "HZN", "HZU")), **_period(doc), "HNAME": org["HNAME"], "HTIN": org["HTIN"],
                    "HNPDV": org["HNPDV"]}
            out.append(Document(C_DOC, sub, VERSION, {**head, **data, "HFILL": fill, **signers}, title=title))
    if appendix_3:
        head = {**_choice(doc, ("HZ", "HZN", "HZU")), **_period(doc), "HNAME": org["HNAME"], "HTIN": org["HTIN"],
                "HNPDV": org["HNPDV"]}
        out.append(Document(C_DOC, "998", VERSION, {**head, **appendix_3, "HFILL": fill, **signers},
                           title=_("Додаток Д3")))
    return out


# ---------------------------------------------------------------- the head and the declaration


def _organization(doc):
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp",
                                                                  "vat_number", "legal_address", "phone", "email"],
                              as_dict=True) or {}
    office = frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                                 "tax_office_name")
    return {"HNAME": org.get("full_name") or org.get("title") or doc.organization,
            "HTIN": org.get("edrpou") or org.get("rnokpp"), "HNPDV": org.get("vat_number"),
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
    """The R… elements of the declaration from the lines of the report (the map of the blank); 19.1 is line 19 — the
    whole negative value goes on (no registration sum limit is kept), as 1С fills it."""
    out = {field: amount(sum(lines.get(code, 0.0) for code in codes)) for field, codes in values.VAT_FIELDS.items()}
    out["R191GB"] = out.get("R190GB")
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


def _appendix_3(doc, org):
    """Appendix D3 (Application for budget refund): bank account for the refund."""
    bank_account = frappe.db.get_value("Organization", doc.organization, "main_bank_account") or ""
    return {"R0305G1S": bank_account} if bank_account else {}
