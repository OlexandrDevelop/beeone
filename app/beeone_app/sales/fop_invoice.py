# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Mode «ФОП»: an invoice and an act for a client from one screen (T-2890, docs/фоп/режим-фоп.md §6.5, mockup 5-rakhunok.png).

One call `create_invoice` makes a posted Sales Invoice for Payment from the data of the screen: the client (an existing
counterparty found by ЄДРПОУ / РНОКПП, or a new one made by hand), the rows (service, quantity × price), the currency and
the mark «Без ПДВ»; the bank account is the main open account of the organization in the currency of the invoice. The
buttons: `send_invoice` (an email with the PDF of the print form «Рахунок на оплату» with the QR of the NBU),
`share_link` (a public print view with a document share key of 90 days), `create_act` (a posted Service Act on the basis
of the invoice). The status «Оплачено» is not set here: it is calculated by `sales_invoice_for_payment_status` from the
register «Рахунки на оплату», which a Bank Receipt with the number of the invoice in its purpose closes.
Texts of the interface are written in Ukrainian here (the file uk.csv is not touched).
"""

import frappe
from frappe.utils import add_days, flt, get_url, getdate, nowdate, nowtime
from frappe.utils.data import cint

from beeone_app.company.printing import enabled_format
from beeone_app.counterparties import contact_info
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_basis as basis
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_parties_form as parties
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_status as status

INVOICE = "Sales Invoice for Payment"
ACT = "Service Act"
PRINT_FORMAT = "sales_invoice_for_payment_form"
LINK_DAYS = 90
SEARCH_LIMIT = 10
CODE_LENGTHS = {8: "legal_entity", 10: "sole_proprietor"}


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    return get_setting(fieldname)


def _check(doctype, ptype="read", doc=None):
    frappe.has_permission(doctype, ptype, doc=doc, throw=True)


def _load(name, ptype="read"):
    doc = frappe.get_doc(INVOICE, name)
    doc.check_permission(ptype)
    return doc


# ---------------------------------------------------------------- the screen: defaults, client search


def organization():
    return _setting("default_organization") or None


def bank_account(org, currency):
    """The main open bank account of the organization in the currency: the flagged one when there is a flag, else the oldest."""
    if not org or not currency:
        return None
    filters = {"owner_type": "organization", "owner": org, "currency": currency, "deletion_mark": 0, "is_closed": 0}
    meta = frappe.get_meta("Bank Account")
    for flag in ("is_main", "is_default"):
        if meta.has_field(flag):
            main = frappe.db.get_value("Bank Account", {**filters, flag: 1}, "name")
            if main:
                return main
    return frappe.db.get_value("Bank Account", filters, "name", order_by="creation asc")


@frappe.whitelist()
def defaults() -> dict:
    """What the screen starts with: the organization, its currencies with the account of each, the services to choose."""
    _check(INVOICE, "create")
    org = organization()
    accounts = frappe.get_all(
        "Bank Account",
        filters={"owner_type": "organization", "owner": org, "deletion_mark": 0, "is_closed": 0},
        fields=["name", "currency", "iban"],
        order_by="creation asc",
    ) if org else []
    currencies = list(dict.fromkeys(a.currency for a in accounts))
    accounting = _setting("accounting_currency")
    currency = accounting if accounting in currencies or not currencies else currencies[0]
    return {
        "organization": org,
        "currency": currency or accounting,
        "currencies": currencies,
        "bank_account": bank_account(org, currency or accounting),
        "accounts": [dict(a) for a in accounts],
        "services": frappe.get_all(
            "Item", filters={"item_type": ["in", ["service", "work"]], "disabled": 0, "is_group": 0},
            fields=["name", "item_name"], order_by="item_name", limit_page_length=50,
        ),
    }


@frappe.whitelist()
def find_counterparties(text) -> list:
    """Existing counterparties by the code (ЄДРПОУ / РНОКПП / ІПН, exact) or by a part of the name."""
    _check("Counterparty")
    text = (text or "").strip()
    if not text:
        return []
    filters = {"deletion_mark": 0, "is_group": 0}
    if text.isdigit():
        or_filters = {"edrpou": text, "itn": text}
    else:
        or_filters = {"counterparty_name": ["like", f"%{text}%"], "full_name": ["like", f"%{text}%"]}
    return frappe.get_list(
        "Counterparty", filters=filters, or_filters=or_filters,
        fields=["name", "counterparty_name", "edrpou", "itn", "main_email"],
        order_by="counterparty_name", limit_page_length=SEARCH_LIMIT,
    )


def _new_counterparty(values) -> str:
    name = (values.get("name") or "").strip()
    code = (values.get("code") or "").strip()
    if not name:
        frappe.throw("Вкажіть назву клієнта")
    if code and not (code.isdigit() and len(code) in CODE_LENGTHS):
        frappe.throw("ЄДРПОУ має 8 цифр, РНОКПП — 10")
    doc = frappe.get_doc({
        "doctype": "Counterparty",
        "counterparty_name": name,
        "counterparty_kind": CODE_LENGTHS.get(len(code), "legal_entity"),
        "edrpou": code,
        "is_customer": 1,
        "is_group": 0,
    })
    doc.insert()
    email = (values.get("email") or "").strip()
    if email:
        # `main_email` is calculated from the contact info of the counterparty
        contact_info.set_contact_info("counterparty", doc.name, [{"kind": "email", "presentation": email}])
    return doc.name


def _customer(counterparty):
    """An existing counterparty is made a customer when it is not yet (the invoice takes customers only)."""
    values = frappe.db.get_value("Counterparty", counterparty, ["is_customer", "deletion_mark", "is_group"], as_dict=True)
    if not values or values.deletion_mark or values.is_group:
        frappe.throw(f"Контрагент „{counterparty}“ не підходить для рахунку")
    if not values.is_customer:
        doc = frappe.get_doc("Counterparty", counterparty)
        doc.is_customer = 1
        doc.save()
    return counterparty


def _contract(counterparty, org, currency):
    """The main contract «З покупцем» of the counterparty; made when the client has none (the screen has no contract)."""
    contract = parties._main_contract(counterparty, org)
    # the main contract only in the currency of the document: a client paying in USD and in UAH has two contracts
    if contract and frappe.db.get_value("Counterparty Contract", contract, "settlement_currency") in (currency, None, ""):
        return contract
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": counterparty, "organization": org, "contract_kind": parties.CONTRACT_KIND,
                 "deletion_mark": 0, "settlement_currency": currency},
        pluck="name", order_by="creation asc", limit=1,
    )
    if found:
        return found[0]
    doc = frappe.get_doc({
        "doctype": "Counterparty Contract",
        "counterparty": counterparty,
        "organization": org,
        "contract_kind": parties.CONTRACT_KIND,
        "contract_date": nowdate(),
        "settlement_currency": currency,
        "settlement_mode": "by_contract",
    })
    doc.insert()
    return doc.name


# ---------------------------------------------------------------- the invoice


def _service(row, vat_rate) -> str:
    """The item of the row: the chosen one, or a service of that name (made when there is none)."""
    item = row.get("item")
    if item and frappe.db.exists("Item", item):
        return item
    title = (row.get("service") or "").strip()
    if not title:
        frappe.throw("Вкажіть послугу в кожному рядку")
    found = frappe.db.get_value("Item", {"item_name": title, "item_type": ["in", ["service", "work"]], "disabled": 0})
    if found:
        return found
    from beeone_app.products import data_uom

    doc = frappe.get_doc({"doctype": "Item", "item_name": title, "item_type": "service", "stock_uom": data_uom.piece(),
                         "vat_rate": vat_rate})
    doc.insert()
    return doc.name


def _no_vat_rate():
    """The rate «Без ПДВ» (kind «Звільнено», 0 %): the only one a document without VAT accepts."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt", "rate": 0, "disabled": 0}, "name")
    if not name:
        rate = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0})
        rate.insert()
        name = rate.name
    return name


def _rows(rows, no_vat) -> list:
    result = []
    for row in rows or []:
        qty, price = flt(row.get("qty")), flt(row.get("price"))
        if qty <= 0 or price <= 0:
            frappe.throw("Кількість і ціна мають бути більшими за нуль")
        default_rate = _no_vat_rate() if no_vat else (_setting("default_vat_rate") or _no_vat_rate())
        item = _service(row, default_rate)
        values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate"], as_dict=True)
        result.append({
            "item": item, "uom_doctype": "UOM", "uom": values.stock_uom, "conversion_factor": 1,
            "qty": qty, "price": price,
            "vat_rate": default_rate if no_vat else (values.vat_rate or default_rate),
        })
    if not result:
        frappe.throw("Додайте хоча б один рядок")
    return result


@frappe.whitelist()
def create_invoice(data) -> dict:
    """A posted Sales Invoice for Payment from the screen. `data`: `counterparty` (a name) or `new_counterparty`
    ({name, code, email}); `rows` [{service | item, qty, price}]; `currency`; `no_vat`; `posting_date`, `due_date`."""
    _check(INVOICE, "create")
    data = frappe.parse_json(data)
    org = data.get("organization") or organization()
    if not org:
        frappe.throw("Не вказано організацію: задайте її в налаштуваннях")
    currency = data.get("currency") or _setting("accounting_currency")
    account = bank_account(org, currency)
    if not account:
        frappe.throw(f"В організації немає відкритого рахунку у валюті {currency}")
    counterparty = data.get("counterparty") or (_new_counterparty(data.get("new_counterparty") or {})
                                                if data.get("new_counterparty") else None)
    if not counterparty:
        frappe.throw("Оберіть клієнта або введіть нового")
    no_vat = cint(data.get("no_vat"))
    rows = _rows(data.get("rows"), no_vat)
    posting_date = str(getdate(data.get("posting_date") or nowdate()))

    doc = frappe.new_doc(INVOICE)
    doc.update({
        "organization": org,
        "counterparty": _customer(counterparty),
        "contract": _contract(counterparty, org, currency),
        "currency": currency,
        "bank_account": account,
        "posting_date": posting_date,
        "posting_time": nowtime(),
        "due_date": str(getdate(data.get("due_date") or add_days(posting_date, parties.DEFAULT_PAYMENT_DAYS))),
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "not_taxable" if no_vat else "taxable",
        "amount_includes_vat": 0,
    })
    if currency != _setting("accounting_currency"):
        rate, multiplicity = pricing._currency_rate(currency, posting_date)
        doc.exchange_rate, doc.exchange_multiplicity = float(rate), int(multiplicity)
    # the rows are counted as the form counts them: the amounts of a row, then the totals
    basis.fill_rows(doc, rows)
    for row in pricing.sale_rows(doc):
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)
    doc.insert()
    doc.submit()
    return state(doc.name)


def state(name) -> dict:
    """The invoice as the screen shows it: number, amount, status, the client and the e-mail to send to."""
    doc = _load(name)
    info = status.list_statuses([name]).get(name) or {}
    return {
        "name": doc.name,
        "number": doc.get("number") or doc.name,
        "counterparty": doc.counterparty,
        "counterparty_name": frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name"),
        "email": frappe.db.get_value("Counterparty", doc.counterparty, "main_email"),
        "currency": doc.currency,
        "amount": flt(doc.document_amount, 2),
        "status": info.get("status") or status.UNPOSTED,
        "docstatus": doc.docstatus,
    }


@frappe.whitelist()
def get_state(name) -> dict:
    return state(name)


@frappe.whitelist()
def get_invoice(name) -> dict:
    """An invoice made earlier, for the page to show it as it shows a new one: the state, the lines and the client."""
    doc = _load(name)
    out = state(name)
    out["date"] = str(doc.posting_date)
    out["rows"] = [{"service": r.content or (frappe.db.get_value("Item", r.item, "item_name") if r.item else ""),
                    "qty": flt(r.qty), "price": flt(r.price)} for r in doc.get("services") or []]
    out["rows"] += [{"service": r.content or (frappe.db.get_value("Item", r.item, "item_name") if r.item else ""),
                     "qty": flt(r.qty), "price": flt(r.price)} for r in doc.get("inventory") or []]
    out["client"] = frappe.db.get_value("Counterparty", doc.counterparty, ["name", "counterparty_name", "edrpou", "itn", "main_email"], as_dict=True)
    return out


# ---------------------------------------------------------------- the buttons


@frappe.whitelist()
def send_invoice(name, recipient=None, subject=None, message=None) -> dict:
    """«Надіслати»: an email to the client with the PDF of the print form of the invoice, put in the email queue."""
    doc = _load(name, "email")
    recipient = (recipient or frappe.db.get_value("Counterparty", doc.counterparty, "main_email") or "").strip()
    if not recipient:
        frappe.throw("Вкажіть email клієнта")
    number = doc.get("number") or doc.name
    attachment = frappe.attach_print(INVOICE, doc.name, print_format=enabled_format(PRINT_FORMAT, INVOICE), doc=doc, file_name=f"Рахунок {number}")
    frappe.sendmail(
        recipients=[recipient],
        subject=subject or f"Рахунок № {number}",
        message=message or f"Доброго дня! Надсилаємо рахунок № {number} на суму {flt(doc.document_amount, 2):.2f} {doc.currency}.",
        attachments=[attachment],
        reference_doctype=INVOICE,
        reference_name=doc.name,
    )
    return {"recipient": recipient}


@frappe.whitelist()
def share_link(name) -> str:
    """«Посилання»: the print view of the invoice that opens with the key for 90 days, without a login."""
    doc = _load(name)
    return _link(doc, doc.get_document_share_key(expires_on=add_days(nowdate(), LINK_DAYS)))


def _link(doc, key) -> str:
    from urllib.parse import urlencode

    query = urlencode({"doctype": INVOICE, "name": doc.name, "format": enabled_format(PRINT_FORMAT, INVOICE), "key": key})
    return get_url(f"/printview?{query}")


@frappe.whitelist()
def create_act(name) -> dict:
    """«Створити акт»: a posted Service Act with the same client and rows of the posted invoice."""
    _check(ACT, "create")
    act = basis.make_service_act(name)
    if not act.get("department"):
        act.department = _setting("default_department") or frappe.db.get_value(
            "Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}, "name")
    act.insert()
    act.submit()
    return {"name": act.name}
