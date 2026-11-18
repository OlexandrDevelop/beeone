# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Tax Invoice document (PDV-005): structure and numbering; the invoice number, the dates, the
rate and the filling by the base (PDV-010: «Нумерація і дата», A1, A2, A5).

Calculation of rows and totals (PDV-011: A3, A4, A4a, «Підсумки документа»). Checks (PDV-012), movements and ERPN exchange are added by later tasks.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПДВН"

# «Складений» fields of docs/пдв/податкова-накладна.md; the commission agent report and the retail sales report
# are added together with their DocTypes
BASE_DOCUMENT_TYPES = ("Sales Shipment", "Service Act", "Bank Receipt", "Cash Receipt")
SUMMARY_DOCUMENT_TYPES = ("Sales Shipment", "Service Act")


def _check(document_type, allowed, label):
    if document_type and document_type not in allowed:
        frappe.throw(_("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _(label)))


ORDINARY_REQUIRED = (
    "counterparty", "contract", "first_event_kind", "base_document", "buyer_tin", "buyer_name",
)


class TaxInvoice(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_conditional_mandatory()
        self.fill_dates()
        self.check_dates()
        self.fill_exchange_rate()
        self.calculate()
        self.check_invoice_number_unchanged()
        _check(self.get("base_document_type"), BASE_DOCUMENT_TYPES, "Base Document Type")
        for row in self.get("items") or []:
            _check(row.get("event_document_type"), BASE_DOCUMENT_TYPES, "Event Document Type")
        for row in self.get("bases") or []:
            _check(row.get("document_type"), SUMMARY_DOCUMENT_TYPES, "Document Type")

    def before_submit(self):
        self.assign_invoice_number()

    # ------------------------------------------------------------------ dates (docs: «Нумерація і дата»)

    def first_event_date(self):
        """The date of the first event: the date of the base document; None for a summary invoice."""
        return base_event_date(self.get("base_document_type"), self.get("base_document"))

    def fill_dates(self):
        """`invoice_date` = the date of the first event, `posting_date` = `invoice_date` when not set;
        `register_deadline` = `invoice_date` + the Tax Parameter `pn_register_days` valid on that date."""
        if not self.get("invoice_date"):
            self.invoice_date = self.first_event_date() or today()
        if not self.get("posting_date"):
            self.posting_date = self.invoice_date
        days = register_days(self.get("organization"), self.invoice_date)
        self.register_deadline = add_days(getdate(self.invoice_date), cint(days)) if days is not None else None

    def check_dates(self):
        invoice_date = getdate(self.invoice_date)
        if invoice_date > getdate(today()):
            frappe.throw(_("Дата складання ПН не може бути в майбутньому"))
        event_date = self.first_event_date()
        if event_date:
            if invoice_date < getdate(event_date):
                frappe.throw(_("Дата ПН не може бути раніше за першу подію ({0})").format(event_date))
            # the term of the register, not a constant: the date of the invoice is not later than the event + term
            days = register_days(self.get("organization"), event_date)
            if days is not None and invoice_date > add_days(getdate(event_date), cint(days)):
                frappe.throw(
                    _("Дата складання ПН пізніше граничного строку: {0}").format(
                        add_days(getdate(event_date), cint(days))
                    )
                )
        if self.get("posting_date") and getdate(self.posting_date) < invoice_date:
            frappe.throw(_("Дата обліку не може бути раніше дати складання ПН"))

    # ------------------------------------------------------------------ A2: the rate

    def fill_exchange_rate(self):
        """A2: the NBU rate on `invoice_date`; stored per one unit (rate / multiplicity), so that
        `base_uah = round(base * exchange_rate, 2)`. A missing rate blocks the document."""
        from hivefirm.company import currency_rates

        currency = self.get("currency")
        if not currency or currency == accounting_currency():
            self.exchange_rate = 1
            return
        found = currency_rates.get_rate(currency, self.invoice_date)
        if not found:
            frappe.throw(_("Не задано курс {0} на {1}").format(currency, self.invoice_date))
        self.exchange_rate = flt(found["rate"]) / (cint(found["multiplicity"]) or 1)
        if flt(self.exchange_rate) <= 0:
            frappe.throw(_("Курс має бути більше нуля"))

    def to_uah(self, amount):
        """A2: an amount of the base document in hryvnias, rounded to 0.01."""
        return round(flt(amount) * flt(self.get("exchange_rate") or 1), 2)

    # ------------------------------------------------------------------ PDV-011: rows and totals

    def calculate(self):
        """A3/A4a and «Підсумки документа»: every row is recalculated, the totals are the sums of the rounded rows."""
        for row in self.get("items") or []:
            calculate_row(row, self.get("operation_kind"))
        set_totals(self)

    # ------------------------------------------------------------------ the invoice number

    def invoice_year(self):
        return getdate(self.invoice_date).year

    def check_invoice_number_unchanged(self):
        if self.is_new() or not self.get("invoice_number"):
            return
        before = self.get_doc_before_save()
        if before and before.get("invoice_number") and before.invoice_number != self.invoice_number:
            if before.erpn_status == "registered" or not frappe.has_role("Керівник податкового обліку"):
                frappe.throw(_("Номер ПН не змінюється"))
            frappe.get_doc(
                {
                    "doctype": "Comment",
                    "comment_type": "Info",
                    "reference_doctype": self.doctype,
                    "reference_name": self.name,
                    "content": _("Номер ПН змінено вручну: {0} → {1}").format(before.invoice_number, self.invoice_number),
                }
            ).insert(ignore_permissions=True)

    def assign_invoice_number(self):
        """The first posting takes the next number of the organization in the calendar year of `invoice_date`;
        a repeated posting keeps it. The counter is taken under a lock of the organization row, so two parallel
        postings never get one number."""
        if self.get("invoice_number"):
            self.check_invoice_number_unique()
            return
        kept = self.amended_number()
        if kept:
            self.invoice_number = kept
            self.check_invoice_number_unique()
            return
        frappe.db.sql("select name from `tabOrganization` where name = %s for update", self.organization)
        last = frappe.db.sql(
            """select coalesce(max(cast(substring_index(invoice_number, '/', 1) as unsigned)), 0)
               from `tabTax Invoice`
               where organization = %s and year(invoice_date) = %s and invoice_number like '%%/%%'""",
            (self.organization, self.invoice_year()),
        )[0][0]
        self.invoice_number = f"{cint(last) + 1}/{self.branch_number()}"

    def branch_number(self):
        """Without branches the suffix is «1» (docs: Рішення: без філій — «/1»)."""
        return 1

    def amended_number(self):
        """The number of the cancelled document this one amends: a re-posting after a cancellation does not take a
        new number unless the cancelled invoice has been sent to the ERPN."""
        source = self.get("amended_from")
        if not source:
            return None
        number, status, year = frappe.db.get_value(
            self.doctype, source, ["invoice_number", "erpn_status", "invoice_date"]
        ) or (None, None, None)
        if not number or status in ("sent", "registered", "suspended"):
            return None
        return number if getdate(year).year == self.invoice_year() else None

    def check_invoice_number_unique(self):
        duplicate = frappe.db.sql(
            """select name from `tabTax Invoice`
               where organization = %s and year(invoice_date) = %s and invoice_number = %s
                 and name != %s and name != %s and docstatus < 2 limit 1""",
            (self.organization, self.invoice_year(), self.invoice_number, self.name or "", self.get("amended_from") or ""),
        )
        if duplicate:
            frappe.throw(_("ПН з номером {0} уже існує").format(self.invoice_number))

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.tax_invoice_kind == "ordinary":
            required = ORDINARY_REQUIRED
        elif self.tax_invoice_kind == "summary":
            required = ("no_invoice_reason",)
        missing = [self.meta.get_label(name) for name in required if not self.get(name)]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )


# ---------------------------------------------------------------------- helpers shared with the form


def accounting_currency():
    from hivefirm.company.settings import get_setting

    return get_setting("accounting_currency")


def register_days(organization, date):
    """`pn_register_days` of the Tax Parameter register on the date (the organization's value first)."""
    from hivefirm.company.tax_parameters import tax_parameter

    value = tax_parameter("pn_register_days", organization, date)
    return None if value is None else cint(value)


def base_event_date(document_type, document):
    """The date of the first event by the base document: the document date; for a bank receipt the date of the
    bank document when it is set."""
    if not (document_type and document):
        return None
    meta = frappe.get_meta(document_type)
    fields = [f for f in ("bank_document_date", "posting_date") if meta.has_field(f)]
    values = frappe.db.get_value(document_type, document, fields, as_dict=True) or {}
    return values.get("bank_document_date") or values.get("posting_date")


def _register_rest(organization, document_type, document, **extra):
    """Per (line_no, vat_rate): [receipt base, expense base, receipt vat, expense vat] of the first-event register."""
    rows = frappe.get_all(
        "VAT First Event",
        filters={
            "organization": organization,
            "direction": "issued",
            "event_document_type": document_type,
            "event_document": document,
            **extra,
        },
        fields=["line_no", "vat_rate", "movement", "base", "vat_amount"],
    )
    result = {}
    for row in rows:
        entry = result.setdefault((cint(row.line_no), row.vat_rate), [0.0, 0.0, 0.0, 0.0])
        shift = 0 if row.movement == "receipt" else 1
        entry[shift] += flt(row.base)
        entry[2 + shift] += flt(row.vat_amount)
    return result


def advance_rest(organization, counterparty, contract):
    """A5: the not yet offset part of the advances (prepayment invoices) of the contract: receipt - expense."""
    rows = frappe.db.sql(
        """select coalesce(sum(case movement when 'receipt' then base else -base end), 0)
           from `tabVAT First Event`
           where organization = %s and direction = 'issued' and event_kind = 'payment'
             and counterparty = %s and ifnull(contract, '') = %s""",
        (organization, counterparty, contract or ""),
    )
    return max(flt(rows[0][0]), 0)


def rows_by_base(organization, document_type, document, operation_kind, counterparty=None, contract=None):
    """A1/A5: the rows of the invoice by the base document as dicts of `Tax Invoice Item`.

    shipment: the taxable rows of the document by the part not covered yet by posted invoices (the register
    «expense» of the document) and less the advance rest of the contract; prepayment: one row per VAT rate by the
    rest of the payment. An advance in excess never makes a second invoice: the remainder is simply zero."""
    if not (document_type and document):
        return []
    doc = frappe.get_doc(document_type, document)
    if operation_kind == "prepayment":
        return _prepayment_rows(organization, doc)
    return _shipment_rows(organization, doc, counterparty or doc.get("counterparty"), contract or doc.get("contract"))


def _vat_percent(vat_rate):
    kind, rate = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"]) or (None, 0)
    return kind, flt(rate)


def _shipment_rows(organization, doc, counterparty, contract):
    table = next((t for t in ("inventory", "services") if doc.meta.has_field(t)), None)
    rest = _register_rest(organization, doc.doctype, doc.name)
    advance = advance_rest(organization, counterparty, contract)
    result = []
    for row in (doc.get(table) or []) if table else []:
        kind, percent = _vat_percent(row.vat_rate) if row.vat_rate else (None, 0)
        if kind == "not_object":
            continue
        base = flt(row.total) - flt(row.vat_amount)
        full = base
        entry = rest.get((cint(row.idx), row.vat_rate))
        if entry and entry[0] > 0:
            # the part of the row already written in posted invoices is not repeated
            base = min(base, max(entry[0] - entry[1], 0))
        if base <= 0:
            continue
        cover = min(advance, base)
        base, advance = base - cover, advance - cover
        if base <= 0:
            continue
        ratio = base / full if full else 0
        result.append(
            {
                "item": row.item,
                "uom": row.get("uom") if row.get("uom_doctype") in (None, "UOM") else None,
                "qty": round(flt(row.qty) * ratio, 4),
                "price": flt(row.price),
                "vat_rate": row.vat_rate,
                "base": round(base, 2),
                "vat_amount": round(base * percent / 100, 2),
                "total": round(base + round(base * percent / 100, 2), 2),
                "source_row": row.idx,
                "event_document_type": doc.doctype,
                "event_document": doc.name,
            }
        )
    return result


def _prepayment_rows(organization, doc):
    by_rate = {}
    for row in doc.get("payment_details") or []:
        entry = by_rate.setdefault(row.vat_rate, [0.0, 0.0])
        entry[0] += flt(row.payment_amount) - flt(row.vat_amount)
        entry[1] += flt(row.vat_amount)
    rest = _register_rest(organization, doc.doctype, doc.name)
    result = []
    for vat_rate, (base, vat) in by_rate.items():
        issued = sum(v[1] for (line, rate), v in rest.items() if rate == vat_rate)
        base = round(base - issued, 2)
        if base <= 0:
            continue
        percent = _vat_percent(vat_rate)[1] if vat_rate else 0
        vat_amount = round(base * percent / 100, 2)
        result.append(
            {
                "vat_rate": vat_rate,
                "base": base,
                "vat_amount": vat_amount,
                "total": round(base + vat_amount, 2),
                "event_document_type": doc.doctype,
                "event_document": doc.name,
            }
        )
    return result


# ---------------------------------------------------------------------- PDV-011: rows, totals, summary grouping

CENT = Decimal("0.01")


def dec(value):
    return Decimal(str(value or 0))


def round2(value):
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def vat_kind_and_percent(vat_rate):
    """(vat_kind, percent) of the rate; a missing rate has no VAT."""
    if not vat_rate:
        return None, Decimal(0)
    kind, rate = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"]) or (None, 0)
    return kind, dec(rate)


def line_vat(base, vat_rate):
    """A3: `round(base × rate / 100, 2)`; «Без ПДВ», «Не об'єкт» and the zero rate give 0."""
    kind, percent = vat_kind_and_percent(vat_rate)
    if kind in ("exempt", "not_object") or percent <= 0:
        return Decimal(0)
    return round2(dec(base) * percent / 100)


def vat_inside(total, vat_rate):
    """The advance: VAT is a part `total × rate / (100 + rate)` of the amount that includes VAT."""
    kind, percent = vat_kind_and_percent(vat_rate)
    if kind in ("exempt", "not_object") or percent <= 0:
        return Decimal(0)
    return round2(dec(total) * percent / (100 + percent))


def calculate_row(row, operation_kind):
    """A3 for a row (a document row, a dict or a form row); returns the row.

    shipment: `base = round(qty × price, 2)` when both are set (otherwise the base stays as given);
    prepayment: no qty/price, the base is kept, and when only the amount with VAT is given the VAT is taken from inside it.
    `vat_amount` and `total` follow the base (a summary row keeps the summed VAT); `exemption_code` is kept only for the «Без ПДВ» rate."""
    get = row.get if hasattr(row, "get") else (lambda k, d=None: getattr(row, k, d))

    def put(field, value):
        if hasattr(row, "set") and callable(row.set):
            row.set(field, value)
        elif isinstance(row, dict):
            row[field] = value
        else:
            setattr(row, field, value)

    vat_rate = get("vat_rate")
    if operation_kind == "prepayment":
        put("qty", None)
        put("price", None)
        if not dec(get("base")) and dec(get("total")):
            vat = vat_inside(get("total"), vat_rate)
            put("base", float(round2(dec(get("total")) - vat)))
    elif operation_kind == "shipment" and dec(get("qty")) and get("price") is not None and get("qty") is not None:
        put("base", float(round2(dec(get("qty")) * dec(get("price")))))
    base = round2(get("base"))
    # A4: the VAT of a summary row is the sum of the VAT of the documents, not recalculated from the base
    vat = round2(get("vat_amount")) if operation_kind == "summary_month" else line_vat(base, vat_rate)
    put("base", float(base))
    put("vat_amount", float(vat))
    put("total", float(base + vat))
    if vat_kind_and_percent(vat_rate)[0] != "exempt":
        put("exemption_code", None)
    return row


def set_totals(doc):
    """`total_base`, `total_vat`, `total_amount` = the sums of the already rounded rows, no float drift."""
    rows = doc.get("items") or []
    for field, column in (("total_base", "base"), ("total_vat", "vat_amount"), ("total_amount", "total")):
        value = float(sum((round2(r.get(column)) for r in rows), Decimal(0)))
        if hasattr(doc, "set") and callable(doc.set):
            doc.set(field, value)
        else:
            doc[field] = value
    return doc


def item_fill(item, vat_rate=None):
    """«Номенклатура › При зміні»: description, UKTZED (goods) or DKPP (service) code, unit and VAT rate of the item.
    The UKTZED code is 4 digits for a domestic supply and the whole 10 for an export (a taxable zero rate)."""
    if not item:
        return {}
    meta = frappe.get_meta("Item")
    wanted = ["item_name", "full_name", "item_type", "stock_uom", "vat_rate", "service_code"]
    wanted += [f for f in ("customs_code", "exemption_code") if meta.has_field(f)]
    values = frappe.db.get_value("Item", item, wanted, as_dict=True) or {}
    rate = values.get("vat_rate")
    kind, percent = vat_kind_and_percent(rate)
    if values.get("item_type") == "service":
        code = values.get("service_code")
    else:
        code = values.get("customs_code")
        if code and meta.get_field("customs_code").fieldtype == "Link":
            code = frappe.db.get_value("Customs Code", code, "customs_code") or code
        code = "".join(ch for ch in str(code or "") if ch.isdigit())
        if code and not (kind == "taxable" and percent == 0):
            code = code[:4]
    return {
        "item_description": values.get("full_name") or values.get("item_name"),
        "uktzed_code": code or None,
        "uom": values.get("stock_uom"),
        "vat_rate": rate,
        "exemption_code": values.get("exemption_code") if kind == "exempt" else None,
    }


def rows_by_bases(bases):
    """A4: the rows of a summary invoice grouped by (VAT rate, exemption code); `base` and `vat_amount` are the sums
    of the rows of the documents of «Основи» with this rate, `item` is empty."""
    groups = {}
    for entry in bases or []:
        document_type, document = entry.get("document_type"), entry.get("document")
        if not (document_type and document and document_type in SUMMARY_DOCUMENT_TYPES):
            continue
        doc = frappe.get_doc(document_type, document)
        table = next((t for t in ("inventory", "services") if doc.meta.has_field(t)), None)
        for row in (doc.get(table) or []) if table else []:
            kind = vat_kind_and_percent(row.vat_rate)[0] if row.vat_rate else None
            if kind == "not_object":
                continue
            exemption = item_fill(row.get("item"))["exemption_code"] if row.get("item") and kind == "exempt" else None
            group = groups.setdefault((row.vat_rate, exemption), [Decimal(0), Decimal(0), document_type, document])
            group[0] += dec(row.total) - dec(row.vat_amount)
            group[1] += dec(row.vat_amount)
    result = []
    for (vat_rate, exemption), (base, vat, document_type, document) in groups.items():
        base, vat = round2(base), round2(vat)
        result.append(
            {
                "vat_rate": vat_rate,
                "exemption_code": exemption,
                "base": float(base),
                "vat_amount": float(vat),
                "total": float(base + vat),
                "event_document_type": document_type,
                "event_document": document,
            }
        )
    return result
