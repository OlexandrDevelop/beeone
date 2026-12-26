# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Стрічка «Доходи» режиму ФОП (docs/фоп/режим-фоп.md §6.2, макет 2-dohody.png).

Стрічка за період: записи книги (Tax Book Entry — дохід / не дохід) і надходження банку без документа з жовтою міткою
«Перевірте» та питанням «Це оплата від клієнта?». «Так» — контрагент (за кодом рядка або новий), договір `with_customer`,
проведений Bank Receipt `customer_payment`. «Ні» — причина: власні кошти, позика, повернення від постачальника, переказ
між своїми рахунками. Проведений документ перемикається на місці (`posted_edit_allowed()`), інакше — скасування і копія.
«Додати дохід» — Cash Receipt або Bank Receipt `customer_payment`; без клієнта — предвизначений роздрібний покупець.
Сума в книзі — у гривні за курсом НБУ на дату надходження (`base_amount`, ПКУ п. 292.15).

`classify()` — публічна класифікація «дохід / не дохід» без запису в БД (для AI-помічника).
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowtime, today

from beeone_app.money import fop_bank
from beeone_app.money.bank_exchange import create_documents, recognize

LINE = "Bank Statement Line"
BOOK = "Tax Book Entry"
RECEIPTS = ("Bank Receipt", "Cash Receipt")

# відповіді «Ні» (причини) і «Так»
CUSTOMER = "customer"
OWNER, LOAN, SUPPLIER_REFUND, OWN_TRANSFER = "owner", "loan", "supplier_refund", "own_transfer"
REASONS = [
    {"value": OWNER, "label": "Власні кошти"},
    {"value": LOAN, "label": "Позика"},
    {"value": SUPPLIER_REFUND, "label": "Повернення від постачальника"},
    {"value": OWN_TRANSFER, "label": "Переказ між своїми рахунками"},
]
CASH_REASONS = (OWNER, SUPPLIER_REFUND, OWN_TRANSFER)  # Cash Receipt has no «loan_received»
OPERATION_KIND = {CUSTOMER: "customer_payment", OWNER: "other", LOAN: "loan_received", SUPPLIER_REFUND: "supplier_refund", OWN_TRANSFER: "other"}
# предвизначені статті доходів і витрат «Інше» (owner_contribution — ознака «Не дохід» у Bank / Cash Receipt)
OWN_ITEMS = {OWNER: ("owner_contribution", "Внесок власника"), OWN_TRANSFER: ("own_transfer", "Переказ між своїми рахунками")}
QUESTION = "Це оплата від клієнта?"
CHECK_LABEL = "Перевірте"
RULES = {
    "customer_payment": (True, "Оплата від клієнта"),
    "supplier_refund": (False, "Повернення від постачальника"),
    "loan_received": (False, "Позика"),
    "currency_sale": (False, "Продаж валюти: курсова різниця не є доходом ФОП"),
}
ITEM_REASONS = {
    "owner_contribution": (OWNER, "Власні кошти"),
    "own_transfer": (OWN_TRANSFER, "Переказ між своїми рахунками"),
}


# --- classification (read-only) --------------------------------------------------------------------------------------


def classify(doctype, name=None, statement_line=None) -> dict:
    """{"income": True | False | None, "reason": str, "kind": str} — нічого не записує.

    `doctype` — Bank Statement Line (тоді `name` або `statement_line` — рядок), Bank Receipt або Cash Receipt. `income` —
    чи потрапляє надходження в книгу як дохід; None — не розпізнано, потрібне питання «Це оплата від клієнта?».
    """
    if doctype == LINE or statement_line:
        line = statement_line or name
        line = frappe.get_doc(LINE, line) if isinstance(line, str) else line
        return _classify_line(line)
    if doctype not in RECEIPTS:
        return {"income": False, "reason": _("Це не надходження"), "kind": "unknown"}
    doc = frappe.get_doc(doctype, name)
    from beeone_app.money.operation_kinds import base_kind

    return _classify_kind(base_kind(doctype, doc.get("operation_kind")), doc.get("income_expense_item"))


def _classify_line(line) -> dict:
    if line.get("document_type") in RECEIPTS and line.get("document"):
        return classify(line.document_type, line.document)
    if flt(line.amount) <= 0:
        return {"income": False, "reason": _("Це не надходження"), "kind": "payment"}
    kind = line.get("suggested_kind")
    if not kind or not line.get("counterparty"):
        return {"income": None, "reason": _(QUESTION), "kind": "unknown"}
    return _classify_kind(kind, None)


def _classify_kind(kind, item) -> dict:
    if kind in RULES:
        income, reason = RULES[kind]
        return {"income": income, "reason": _(reason), "kind": kind}
    if kind == "other":
        predefined = frappe.db.get_value("Income Expense Item", item, "predefined_id") if item else None
        key, reason = ITEM_REASONS.get(predefined, (None, "Інше надходження: у книгу не потрапляє"))
        return {"income": False, "reason": _(reason), "kind": key or "other"}
    return {"income": False, "reason": _("Не оплата від клієнта: у книгу доходів не потрапляє"), "kind": kind or "unknown"}


# --- the feed --------------------------------------------------------------------------------------------------------


def get_feed(organization=None, date_from=None, date_to=None) -> dict:
    fop_bank.check_access()
    org = fop_bank.organization_of(organization)
    date_to = getdate(date_to or today())
    date_from = getdate(date_from or add_days(date_to, -89))
    rows = _book_rows(org, date_from, date_to) + _line_rows(org, date_from, date_to)
    rows.sort(key=lambda row: (str(row["date"]), row["name"]), reverse=True)
    income = round(sum(row["amount"] for row in rows if row["kind"] == "entry" and row["income"]), 2)
    return {"organization": org, "date_from": str(date_from), "date_to": str(date_to), "rows": rows, "income": income, "reasons": REASONS, "question": _(QUESTION)}


def income_total(organization, date_from, date_to) -> float:
    """Дохід у книзі за період, гривні."""
    return round(
        flt(
            frappe.db.sql(
                "select coalesce(sum(amount), 0) from `tabTax Book Entry` where organization = %s and entry_kind = 'income' and entry_date between %s and %s",
                (organization, date_from, date_to),
            )[0][0]
        ),
        2,
    )


NO_CLIENT = "Без назви клієнта"


def _client_label(counterparty) -> str | None:
    """Підпис контрагента в списку ФОП. Дохід без платника записується на предвизначеного «Роздрібного покупця»
    (T-3116 Д8; облік не змінюється): ФОПу в простому режимі показується нейтральне «Без назви клієнта»."""
    if not counterparty:
        return None
    from beeone_app.counterparties.data import RETAIL_CUSTOMER_ID

    values = frappe.db.get_value("Counterparty", counterparty, ["counterparty_name", "predefined_id"], as_dict=True) or {}
    return _(NO_CLIENT) if values.get("predefined_id") == RETAIL_CUSTOMER_ID else values.get("counterparty_name")


def _book_rows(org, date_from, date_to) -> list[dict]:
    entries = frappe.get_all(
        BOOK,
        filters={"organization": org, "entry_kind": ["in", ["income", "non_income"]], "entry_date": ["between", [date_from, date_to]]},
        fields=["name", "entry_kind", "source_document_type", "source_document", "counterparty", "amount", "entry_date", "description"],
    )
    rows = []
    for entry in entries:
        source = _source(entry.source_document_type, entry.source_document)
        rows.append(
            {
                "kind": "entry",
                "name": entry.name,
                "date": entry.entry_date,
                "counterparty": entry.counterparty,
                "counterparty_name": _client_label(entry.counterparty),
                "income": entry.entry_kind == "income",
                "amount": flt(entry.amount),  # гривні, як у книзі
                "currency": source["currency"],
                "amount_currency": source["amount_currency"],
                "source": source["label"],
                "document_type": entry.source_document_type,
                "document": entry.source_document,
                "switchable": entry.source_document_type in RECEIPTS,
                "reasons": [r for r in REASONS if entry.source_document_type == "Bank Receipt" or r["value"] in CASH_REASONS],
            }
        )
    return rows


def _source(doctype, name) -> dict:
    from beeone_app.company.settings import get_setting

    accounting = get_setting("accounting_currency")
    if doctype not in RECEIPTS:
        return {"label": _(doctype), "currency": accounting, "amount_currency": None}
    values = frappe.db.get_value(doctype, name, ["currency", "document_amount", "statement_line" if doctype == "Bank Receipt" else "name"], as_dict=True) or {}
    if doctype == "Cash Receipt":
        label = _("Каса")
    else:
        label = _("Банк") if values.get("statement_line") else _("Вручну")
    return {"label": label, "currency": values.get("currency"), "amount_currency": flt(values.get("document_amount"))}


def _line_rows(org, date_from, date_to) -> list[dict]:
    accounts = frappe.get_all("Bank Account", filters={"owner_type": "organization", "owner": org}, pluck="name")
    if not accounts:
        return []
    lines = frappe.get_all(
        LINE,
        filters={
            "bank_account": ["in", accounts],
            "amount": [">", 0],
            "line_state": ["in", ["new", "matched"]],
            "deletion_mark": 0,
            "archived": 0,
            "operation_date": ["between", [date_from, date_to]],
        },
        fields=["name", "operation_date", "amount", "currency", "counterparty", "counterparty_name", "document"],
    )
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    rows = []
    for line in lines:
        if line.document:
            continue
        rate = get_rate(line.currency, line.operation_date)
        base = round(flt(line.amount) * rate[0] / rate[1], 2) if rate else None
        rows.append(
            {
                "kind": "line",
                "name": line.name,
                "date": line.operation_date,
                "counterparty": line.counterparty,
                "counterparty_name": _client_label(line.counterparty) if line.counterparty else line.counterparty_name,
                "income": None,
                "amount": base,
                "currency": line.currency,
                "amount_currency": flt(line.amount),
                "source": _("Банк"),
                "label": _(CHECK_LABEL),
                "question": _(QUESTION),
                "switchable": False,
                "reasons": REASONS,
            }
        )
    return rows


# --- the answers about a statement line ------------------------------------------------------------------------------


def answer_line(line, answer, reason=None) -> dict:
    """«Це оплата від клієнта?»: `answer` — "yes" або "no" (тоді `reason` — одна з REASONS)."""
    fop_bank.check_access()
    line = frappe.get_doc(LINE, line)
    _check_open_line(line)
    if answer == "yes":
        choice = CUSTOMER
    elif answer == "no" and reason in dict.fromkeys(r["value"] for r in REASONS):
        choice = reason
    else:
        frappe.throw(_("Оберіть відповідь і причину"))
    organization = create_documents._organization(line)
    values = _choice_values(choice, organization, line.currency, line.operation_date, party=lambda role: _party(line, role, organization), amount=line.amount)
    party = values.pop("party", None)
    if party:
        line.db_set({"counterparty": party["counterparty"], "contract": party["contract"]}, update_modified=False)
    line.db_set({"suggested_kind": values["operation_kind"], "line_state": "matched", "allocation": frappe.as_json({k: v for k, v in values.items() if v})}, update_modified=False)
    result = create_documents.create_documents([line.name], auto_post=True, matched_only=True)
    if result["errors"]:
        frappe.throw(result["error_rows"][0]["message"])
    document = result["documents"][0]
    return {"document_type": "Bank Receipt", "document": document, "income": choice == CUSTOMER}


def _check_open_line(line):
    if flt(line.amount) <= 0:
        frappe.throw(_("Це не надходження"))
    if line.document or line.line_state not in ("new", "matched"):
        frappe.throw(_("Для рядка виписки вже створено документ"))


# --- the switch of a posted document ---------------------------------------------------------------------------------


def switch(document_type, document, target, reason=None) -> dict:
    """Перемикач «Дохід / Не дохід» проведеного надходження. `target` — "income" або "non_income" (з `reason`)."""
    fop_bank.check_access()
    if document_type not in RECEIPTS:
        frappe.throw(_("Перемикається лише надходження на рахунок або в касу"))
    if target == "income":
        choice = CUSTOMER
    elif target == "non_income" and reason in dict.fromkeys(r["value"] for r in REASONS):
        choice = reason
    else:
        frappe.throw(_("Оберіть причину"))
    if document_type == "Cash Receipt" and choice not in (CUSTOMER, *CASH_REASONS):
        frappe.throw(_("Для надходження в касу ця причина недоступна"))
    doc = frappe.get_doc(document_type, document)
    if doc.docstatus != 1:
        frappe.throw(_("Документ не проведено"))

    from beeone_app.company.settings import posted_edit_allowed

    line = frappe.db.get_value(document_type, document, "statement_line") if document_type == "Bank Receipt" else None
    party = lambda role: _party(frappe.get_doc(LINE, line) if line else None, role, doc.organization, doc)  # noqa: E731
    values = _choice_values(choice, doc.organization, doc.currency, doc.posting_date, party=party, amount=doc.document_amount, document=doc)
    if posted_edit_allowed():
        target_doc = doc
    else:
        doc.cancel()
        target_doc = frappe.copy_doc(frappe.get_doc(document_type, document))
        target_doc.docstatus = 0
        target_doc.number = None  # the copy takes its own number
    _apply(target_doc, values)
    if target_doc is doc:
        target_doc.save()
    else:
        target_doc.insert()
        target_doc.submit()
        if line:
            frappe.db.set_value(LINE, line, {"document_type": document_type, "document": target_doc.name})
    return {"document_type": document_type, "document": target_doc.name, "income": choice == CUSTOMER}


def _apply(doc, values):
    """Fields of the kind on the document; the fields of other kinds are cleared, the rows are those of the kind."""
    party = values.pop("party", None)
    for fieldname in ("income_expense_item", "business_line", "loan", "loan_contract"):
        if doc.meta.has_field(fieldname):
            doc.set(fieldname, values.get(fieldname))
    doc.operation_kind = values["operation_kind"]
    if values.get("cash_flow_item"):
        doc.cash_flow_item = values["cash_flow_item"]
    if party:
        doc.counterparty = party["counterparty"]
    rows = []
    if party and values["operation_kind"] in ("customer_payment", "supplier_refund"):
        rows = [create_documents._detail(frappe._dict(contract=party["contract"], suggested_document=None, suggested_document_type=None), doc.doctype, flt(doc.document_amount, 2))]
    doc.set("payment_details", rows)


# --- manual income ---------------------------------------------------------------------------------------------------


def _num(value, digits=2) -> str:
    """12 000,00 — as the screen shows the sums."""
    return f"{value:,.{digits}f}".replace(",", "\u00a0").replace(".", ",")


def conversion(amount, currency, date) -> dict:
    """«Як пораховано» for a manual income in a foreign currency: the amount in hryvnia at the NBU rate of the date of
    receipt (ПКУ п. 292.15) — the very formula of the receipt (`round(sum × rate / multiplicity, 2)`) and of the statement
    line (`_line_rows`). `amount_uah` is None when there is no rate of the currency."""
    from beeone_app.company.settings import get_setting
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    accounting = get_setting("accounting_currency")
    currency = currency or accounting
    date = str(getdate(date or today()))
    amount = flt(amount, 2)
    found = get_rate(currency, date)
    if not found:
        return {"currency": currency, "date": date, "amount": amount, "rate": None, "amount_uah": None,
                "text": _("Не встановлено курс НБУ валюти {0} на {1}").format(currency, date)}
    rate, multiplicity = found
    uah = round(amount * rate / multiplicity, 2)
    if currency == accounting:
        text = _("{0} ₴ — гривня, перерахунок не потрібен").format(_num(amount))
    else:
        unit = f"{multiplicity} {currency}" if multiplicity != 1 else f"1 {currency}"
        text = _("{0} {1} × курс НБУ {2} ₴ за {3} на {4} = {5} ₴ (п. 292.15 ПКУ: курс на дату отримання доходу)").format(
            _num(amount), currency, _num(rate, 4), unit, date, _num(uah))
    return {"currency": currency, "date": date, "amount": amount, "rate": rate, "multiplicity": multiplicity, "amount_uah": uah, "text": text}


def _target(org, payment, currency, cash_box=None, bank_account=None):
    """The cash box / the bank account of the receipt. Without `currency` — the main one as before; with a foreign currency —
    an account (box) of the organization in that currency: the receipt is in the currency of its account."""
    if payment == "cash":
        box = cash_box or frappe.db.get_value("Organization", org, "main_cash_box") or frappe.db.get_value("Cash Box", {"owner": org}, "name") or frappe.db.get_value("Cash Box", {"organization": org}, "name")
        if currency and not cash_box and (not box or frappe.db.get_value("Cash Box", box, "currency") != currency):
            box = frappe.db.get_value("Cash Box", {"organization": org, "currency": currency}, "name")
            if not box:
                frappe.throw(_("Немає каси у валюті {0}. Додайте її або оберіть інший спосіб").format(currency))
        if not box:
            frappe.throw(_("Вкажіть касу"))
        return box, frappe.db.get_value("Cash Box", box, "currency")
    account = bank_account
    if not account and currency:
        main = frappe.db.get_value("Organization", org, "main_bank_account")
        if main and frappe.db.get_value("Bank Account", main, "currency") == currency:
            account = main
        else:
            account = frappe.db.get_value("Bank Account", {"owner_type": "organization", "owner": org, "currency": currency, "is_closed": 0}, "name")
        if not account:
            frappe.throw(_("Немає рахунку у валюті {0}. Додайте валютний рахунок або оберіть «Готівкою»").format(currency))
    account = account or fop_bank.main_account(org)
    return account, frappe.db.get_value("Bank Account", account, "currency")


def add_income(amount, organization=None, payment="cash", date=None, counterparty=None, cash_box=None, bank_account=None, comment=None, currency=None) -> dict:
    """«Додати дохід»: Cash Receipt (`payment` = "cash") або Bank Receipt `customer_payment`; без клієнта — роздрібний покупець.

    `currency` — валюта надходження (UAH, USD, EUR…); сума `amount` — у цій валюті, гривневий дохід книги — за курсом НБУ на
    `date` (ПКУ п. 292.15). Повертає `explain` — «як пораховано»."""
    fop_bank.check_access()
    org = fop_bank.organization_of(organization)
    amount = flt(amount, 2)
    if amount <= 0:
        frappe.throw(_("Сума доходу має бути більшою за нуль"))
    date = str(getdate(date or today()))
    if not counterparty:
        from beeone_app.counterparties.data import retail_customer

        counterparty = retail_customer()
    name = frappe.db.get_value("Counterparty", counterparty, "counterparty_name")
    values = _choice_values(CUSTOMER, org, None, date, party=lambda role: {"counterparty": counterparty, "contract": _contract(counterparty, org, "with_customer", date)})
    place, currency = _target(org, payment, currency, cash_box, bank_account)
    if payment == "cash":
        from beeone_app.money.doctype.cash_receipt import cash_receipt_form

        doc = frappe.new_doc("Cash Receipt")
        doc.update({"cash_box": place, "accepted_from": name or counterparty, "basis": comment})
        found = cash_receipt_form.get_rate(currency, date)
    else:
        doc = frappe.new_doc("Bank Receipt")
        doc.update({"bank_account": place, "payment_purpose": comment})
        from beeone_app.money.doctype.bank_receipt import bank_receipt_form

        found = bank_receipt_form.get_rate(currency, date)
    if not found:
        frappe.throw(_("Не встановлено курс валюти {0} на {1}").format(currency, date))
    doc.update(
        {
            "organization": org,
            "posting_date": date,
            "posting_time": nowtime(),
            "currency": currency,
            "exchange_rate": found[0],
            "exchange_multiplicity": found[1],
            "document_amount": amount,
        }
    )
    _apply(doc, values)
    doc.insert()
    doc.submit()
    return {"document_type": doc.doctype, "document": doc.name, "income": True, "explain": conversion(amount, currency, date)}


# --- values of the kinds ---------------------------------------------------------------------------------------------


def _choice_values(choice, organization, currency, date, party, amount=None, document=None) -> dict:
    """The fields of the receipt for the answer: kind, item, loan, cash flow item and the counterparty with the contract."""
    values = {"operation_kind": OPERATION_KIND[choice]}
    if choice == CUSTOMER:
        values["party"] = party("customer")
        values["cash_flow_item"] = _cash_flow_item("customer_receipts")
    elif choice == SUPPLIER_REFUND:
        values["party"] = party("supplier")
        values["cash_flow_item"] = _cash_flow_item("other_receipts")
    elif choice == LOAN:
        values["party"] = lender = party("supplier")
        values["loan"] = _loan(lender["counterparty"], organization, currency, flt(amount or 0), document)
        values["loan_contract"] = frappe.db.get_value("Loan", values["loan"], "contract")
        values["cash_flow_item"] = _cash_flow_item("loan_flows")
    else:
        predefined, title = OWN_ITEMS[choice]
        values["income_expense_item"] = _item(predefined, title)
        values["cash_flow_item"] = _cash_flow_item("owner_contributions" if choice == OWNER else "other_receipts")
        from beeone_app.money.doctype.cash_payment.cash_payment_form import main_business_line

        values["business_line"] = main_business_line()
    return values


def _cash_flow_item(predefined_id):
    from beeone_app.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def _item(predefined_id, title) -> str:
    """Предвизначена стаття доходів «Інше»; створюється один раз."""
    name = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})
    if name:
        return name
    account = frappe.db.get_value("Management Account", {"code": "60"})
    return (
        frappe.get_doc(
            {"doctype": "Income Expense Item", "title": title, "predefined_id": predefined_id, "item_kind": "income", "is_group": 0, "management_account": account}
        )
        .insert(ignore_permissions=True)
        .name
    )


# --- the counterparty, the contract, the loan ------------------------------------------------------------------------


def _party(line, role, organization, document=None) -> dict:
    """Контрагент (за кодом / IBAN / назвою рядка або створений) і його договір ролі `customer` / `supplier`."""
    counterparty = (document.get("counterparty") if document else None) or (line.get("counterparty") if line else None)
    if not counterparty and line:
        counterparty = recognize.find_counterparty(line) or _create_counterparty(line, role)
    if not counterparty:
        frappe.throw(_("Вкажіть контрагента"))
    flag = "is_customer" if role == "customer" else "is_supplier"
    if not frappe.db.get_value("Counterparty", counterparty, flag):
        frappe.db.set_value("Counterparty", counterparty, flag, 1)
    kind = "with_customer" if role == "customer" else "with_supplier"
    date = (line.get("operation_date") if line else None) or (document.get("posting_date") if document else None) or today()
    contract = _contract(counterparty, organization, kind, date, line.get("contract") if line else None)
    return {"counterparty": counterparty, "contract": contract}


def _create_counterparty(line, role):
    """Новий контрагент з `code` / `counterparty_name` / IBAN рядка; код дублікатів не створює (його шукає recognize)."""
    created = create_documents._create_counterparty(line) if role == "customer" else None
    if created:
        return created
    code = (line.get("counterparty_code") or "").strip()
    name = (line.get("counterparty_name") or "").strip() or code
    if not name:
        return None
    is_person = len(code) == create_documents.RNOKPP_LENGTH
    values = {
        "doctype": "Counterparty",
        "counterparty_name": name,
        "counterparty_kind": "individual" if is_person else "legal_entity",
        "is_customer": 1 if role == "customer" else 0,
        "is_supplier": 1 if role == "supplier" else 0,
    }
    if code and not line.get("code_invalid"):
        values["itn" if is_person else "edrpou"] = code
    doc = frappe.get_doc(values).insert(ignore_permissions=True)
    create_documents._create_bank_account(doc.name, line)
    frappe.db.set_value(LINE, line.name, "counterparty", doc.name)
    return doc.name


def _contract(counterparty, organization, kind, date, preferred=None) -> str:
    filters = {"counterparty": counterparty, "organization": organization, "contract_kind": kind, "deletion_mark": 0}
    if preferred and frappe.db.get_value("Counterparty Contract", preferred, "contract_kind") == kind:
        return preferred
    found = frappe.db.get_value("Counterparty Contract", filters, order_by="creation")
    if found:
        return found
    from beeone_app.company.settings import get_setting

    return (
        frappe.get_doc(
            {
                "doctype": "Counterparty Contract",
                "counterparty": counterparty,
                "organization": organization,
                "contract_kind": kind,
                "contract_date": date,
                "settlement_currency": get_setting("accounting_currency"),
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


def _loan(lender, organization, currency, amount, document=None) -> str:
    """Позика кредитора, що вміщує суму; інакше нова на цю суму."""
    for name in frappe.get_all("Loan", filters={"lender": lender, "organization": organization, "deletion_mark": 0}, pluck="name"):
        drawn = frappe.db.sql(
            "select coalesce(sum(document_amount), 0) from `tabBank Receipt` where docstatus = 1 and operation_kind = 'loan_received' and loan = %s and name != %s",
            (name, document.name if document else ""),
        )[0][0]
        if flt(frappe.db.get_value("Loan", name, "principal")) - flt(drawn) >= amount:
            return name
    contract = _contract(lender, organization, "other", today())
    return (
        frappe.get_doc(
            {
                "doctype": "Loan",
                "loan_title": f"Позика {frappe.db.get_value('Counterparty', lender, 'counterparty_name')}",
                "lender": lender,
                "contract": contract,
                "organization": organization,
                "loan_kind": "loan",
                "term_kind": "short_term",
                "currency": currency,
                "principal": amount,
                "start_date": today(),
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


# --- cancel an income entered by hand --------------------------------------------------------------------------------


def cancel_income(document_type, document) -> dict:
    """«Скасувати запис» of the page: a receipt entered by hand (not from a bank statement) is cancelled — it leaves the
    book of income; a receipt of the statement is answered «не дохід» instead."""
    fop_bank.check_access()
    if document_type not in RECEIPTS:
        frappe.throw(_("Це не надходження"))
    doc = frappe.get_doc(document_type, document)
    doc.check_permission("cancel")
    if doc.get("statement_line"):
        frappe.throw(_("Надходження з банківської виписки не скасовується: позначте його «не дохід»"))
    if doc.docstatus == 1:
        doc.cancel()
    return {"ok": 1}


# --- all the movements of money (the page «Доходи», tab «Усі операції») ----------------------------------------------

MOVES = {"Bank Receipt": 1, "Cash Receipt": 1, "Bank Payment": -1, "Cash Payment": -1}
KIND_LABELS = {
    "customer_payment": "Оплата від клієнта", "supplier_refund": "Повернення від постачальника", "currency_sale": "Продаж валюти",
    "currency_exchange": "Обмін валют", "tax_payment": "Сплата податків", "supplier_payment": "Оплата постачальнику",
    "customer_refund": "Повернення клієнту", "cash_withdrawal": "Зняття готівки", "collection": "Інкасація",
    "loan_received": "Отримано позику", "loan_repayment": "Повернення позики", "payroll": "Зарплата",
    "from_acquirer": "Від еквайра", "other": "Інше", "other_settlements": "Інші розрахунки",
}


def operations(organization=None, date_from=None, date_to=None) -> dict:
    """Every posted receipt and payment of the period, bank and cash, newest first: in (+) and out (−) in their currency."""
    fop_bank.check_access()
    org = fop_bank.organization_of(organization)
    date_to = getdate(date_to or today())
    date_from = getdate(date_from or add_days(date_to, -89))
    rows = []
    for doctype, sign in MOVES.items():
        if not frappe.has_permission(doctype, "read"):
            continue
        bank = doctype.startswith("Bank")
        fields = ["name", "posting_date", "operation_kind", "currency", "document_amount", "counterparty", "comment"]
        fields += ["payment_purpose", "bank_account"] if bank else ["cash_box"]
        for d in frappe.get_list(doctype, filters={"organization": org, "docstatus": 1, "deletion_mark": 0,
                                                  "posting_date": ["between", [date_from, date_to]]},
                                 fields=fields, limit_page_length=0):
            rows.append({"doctype": doctype, "name": d.name, "date": str(d.posting_date), "sign": sign,
                         "kind": d.operation_kind, "kind_label": _(KIND_LABELS.get(d.operation_kind, d.operation_kind or "")),
                         "amount": flt(d.document_amount, 2), "currency": d.currency, "counterparty": d.counterparty,
                         "purpose": d.get("payment_purpose") or d.comment or "",
                         "account": d.get("bank_account") or d.get("cash_box") or "", "bank": int(bank)})
    from beeone_app.counterparties.data import RETAIL_CUSTOMER_ID

    names = {c.name: _(NO_CLIENT) if c.predefined_id == RETAIL_CUSTOMER_ID else c.counterparty_name
             for c in frappe.get_all("Counterparty", filters={"name": ["in", [r["counterparty"] for r in rows if r["counterparty"]] or [""]]},
                                     fields=["name", "counterparty_name", "predefined_id"])}
    accounts = dict(frappe.get_all("Bank Account", filters={"name": ["in", [r["account"] for r in rows if r["bank"]] or [""]]},
                                   fields=["name", "title"], as_list=True)) if rows else {}
    for r in rows:
        r["counterparty_name"] = names.get(r["counterparty"]) or ""
        r["account_name"] = accounts.get(r["account"]) or (_("Каса") if not r["bank"] else r["account"])
    rows.sort(key=lambda r: (r["date"], r["name"]), reverse=True)
    totals = {}
    for r in rows:
        t = totals.setdefault(r["currency"], {"in": 0.0, "out": 0.0})
        t["in" if r["sign"] > 0 else "out"] += r["amount"]
    return {"date_from": str(date_from), "date_to": str(date_to), "rows": rows,
            "totals": {k: {"in": flt(v["in"], 2), "out": flt(v["out"], 2)} for k, v in totals.items()}}
