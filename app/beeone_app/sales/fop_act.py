# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Акт виконаних робіт» of the mode «ФОП» on the simple page (fop-invoice, the switch «Акт»), not the accounting form.

An act is made on its own (client, services, currency — as an invoice) or from a posted invoice; it is posted at once,
as the invoice of the page is. The page shows it as the client sees it and sends it, gives a link or the PDF.
"""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate, nowtime
from frappe.utils.data import cint

from beeone_app.sales import fop_invoice as inv
from beeone_app.sales.doctype.customer_order import pricing

ACT = "Service Act"
PRINT_FORMAT = "Акт виконаних робіт (1С)"
LINK_DAYS = 90
LIST_LIMIT = 30


def _load(name, ptype="read"):
    doc = frappe.get_doc(ACT, name)
    doc.check_permission(ptype)
    return doc


def _department():
    return inv._setting("default_department") or frappe.db.get_value(
        "Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}, "name")


def _row_title(row):
    return row.get("content") or (frappe.db.get_value("Item", row.item, "item_name") if row.get("item") else "") or ""


def state(name) -> dict:
    doc = _load(name)
    client = frappe.db.get_value("Counterparty", doc.counterparty, ["name", "counterparty_name", "edrpou", "itn", "main_email"],
                                 as_dict=True) or {}
    return {
        "kind": "act", "name": doc.name, "number": doc.get("number") or doc.name, "date": str(doc.posting_date),
        "client": client, "counterparty_name": client.get("counterparty_name"), "email": client.get("main_email"),
        "currency": doc.currency, "amount": flt(doc.document_amount, 2), "docstatus": doc.docstatus,
        "status": "Складено" if doc.docstatus == 1 else "Чернетка",
        "rows": [{"service": _row_title(r), "qty": flt(r.qty), "price": flt(r.price)} for r in doc.get("services") or []],
    }


@frappe.whitelist()
def get_act(name) -> dict:
    return state(name)


@frappe.whitelist()
def create_act(data) -> dict:
    """A posted Service Act from the screen, without an invoice. `data` is the one of `fop_invoice.create_invoice`."""
    inv._check(ACT, "create")
    data = frappe.parse_json(data)
    org = data.get("organization") or inv.organization()
    if not org:
        frappe.throw("Не вказано організацію: задайте її в налаштуваннях")
    currency = data.get("currency") or inv._setting("accounting_currency")
    counterparty = data.get("counterparty") or (inv._new_counterparty(data.get("new_counterparty") or {})
                                                if data.get("new_counterparty") else None)
    if not counterparty:
        frappe.throw("Оберіть клієнта або введіть нового")
    no_vat = cint(data.get("no_vat"))
    rows = inv._rows(data.get("rows"), no_vat)
    posting_date = str(getdate(data.get("posting_date") or nowdate()))

    doc = frappe.new_doc(ACT)
    doc.update({
        "organization": org,
        "counterparty": inv._customer(counterparty),
        "contract": inv._contract(counterparty, org, currency),
        "department": _department(),
        "business_line": inv._setting("default_business_line"),
        "currency": currency,
        "posting_date": posting_date,
        "posting_time": nowtime(),
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "not_taxable" if no_vat else "taxable",
        "amount_includes_vat": 0,
    })
    if currency != inv._setting("accounting_currency"):
        rate, multiplicity = pricing._currency_rate(currency, posting_date)
        doc.exchange_rate, doc.exchange_multiplicity = float(rate), int(multiplicity)
    for row in rows:
        doc.append("services", row)
    for row in doc.get("services"):
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, ("services",))
    doc.insert()
    doc.submit()
    return state(doc.name)


@frappe.whitelist()
def from_invoice(name) -> dict:
    """«Акт» of an invoice of the page: the act with the client and the services of the invoice, shown on the page."""
    return state(inv.create_act(name)["name"])


@frappe.whitelist()
def send_act(name, recipient=None) -> dict:
    """«Надіслати»: an e-mail to the client with the PDF of the act, put in the e-mail queue."""
    doc = _load(name, "email")
    recipient = (recipient or frappe.db.get_value("Counterparty", doc.counterparty, "main_email") or "").strip()
    if not recipient:
        frappe.throw("Вкажіть email клієнта")
    number = doc.get("number") or doc.name
    attachment = frappe.attach_print(ACT, doc.name, print_format=PRINT_FORMAT, doc=doc, file_name=f"Акт {number}")
    frappe.sendmail(
        recipients=[recipient],
        subject=f"Акт виконаних робіт № {number}",
        message=f"Доброго дня! Надсилаємо акт виконаних робіт № {number} на суму {flt(doc.document_amount, 2):.2f} {doc.currency}.",
        attachments=[attachment],
        reference_doctype=ACT,
        reference_name=doc.name,
    )
    return {"recipient": recipient}


@frappe.whitelist()
def share_link(name) -> str:
    """«Посилання»: the print view of the act that opens with the key for 90 days, without a login."""
    from urllib.parse import urlencode

    doc = _load(name)
    key = doc.get_document_share_key(expires_on=add_days(nowdate(), LINK_DAYS))
    return frappe.utils.get_url("/printview?" + urlencode({"doctype": ACT, "name": doc.name, "format": PRINT_FORMAT, "key": key}))


@frappe.whitelist()
def get_acts() -> list:
    """«Мої акти»: the last acts of the organization."""
    inv._check(ACT)
    org = inv.organization()
    rows = frappe.get_list(ACT, filters={"organization": org, "deletion_mark": 0, "docstatus": 1},
                           fields=["name", "number", "posting_date", "counterparty", "document_amount", "currency"],
                           order_by="posting_date desc, creation desc", limit_page_length=LIST_LIMIT) if org else []
    names = dict(frappe.get_all("Counterparty", filters={"name": ["in", [r.counterparty for r in rows] or [""]]},
                                fields=["name", "counterparty_name"], as_list=True))
    return [{"name": r.name, "number": r.number or r.name, "date": str(r.posting_date), "client": names.get(r.counterparty) or "",
             "amount": flt(r.document_amount, 2), "currency": r.currency, "status": "Складено"} for r in rows]
