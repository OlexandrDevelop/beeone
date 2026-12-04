# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the POS Register form (ROZ-040, FND-004).

Source of truth: docs/роздріб/каси-рро.md, "Поведінка полів › Шапка".
Choice restrictions and their server checks are ROZ-041 (below), checks on save are ROZ-042, the cashiers table is ROZ-043 (the end of the file).
"""

import frappe

from beeone_app.company.doctype.cash_box.cash_box_form import default_organization
from beeone_app.company.settings import get_setting
from beeone_app.company.utils import next_code
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "POS Register"
CODE_DIGITS = 9
TITLE_PREFIX = "Каса "
MAIN_CASH_BOX = "Основна каса"
ORGANIZATION_DEPENDENTS = ("store", "warehouse", "fiscal_device", "cash_box", "acquiring_contract", "retail_contract")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _only(doctype, filters):
    """The single matching record, else None."""
    found = frappe.get_all(doctype, filters=filters, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


def _fill_fiscal_device(doc):
    if not doc.organization or doc.fiscal_device:
        return
    busy = frappe.get_all(
        "POS Register",
        filters={"name": ["!=", doc.name or ""], "fiscal_device": ["is", "set"]},
        pluck="fiscal_device",
        ignore_permissions=True,
    )
    filters = {"organization": doc.organization, "deletion_mark": 0}
    if busy:
        filters["name"] = ["not in", busy]
    doc.fiscal_device = _only("Fiscal Device Setting", filters)


def _fill_cash_box(doc):
    if not doc.organization or doc.cash_box:
        return
    filters = {"organization": doc.organization, "deletion_mark": 0}
    if doc.currency:
        filters["currency"] = doc.currency
    doc.cash_box = _only("Cash Box", filters) or _only("Cash Box", {**filters, "title": MAIN_CASH_BOX})


def _fill_acquiring(doc):
    if not doc.organization or doc.acquiring_contract:
        return
    doc.acquiring_contract = _only(
        "Acquiring Terminal", {"organization": doc.organization, "deletion_mark": 0, "is_inactive": 0}
    )


def _main_contract(counterparty, organization):
    """The main customer contract of the counterparty in the organization (`main_contract` when the structure has it)."""
    if not counterparty or not organization:
        return None
    filters = {
        "counterparty": counterparty,
        "organization": organization,
        "contract_kind": "with_customer",
        "deletion_mark": 0,
    }
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all(
        "Counterparty Contract", filters=filters, pluck="name", order_by="creation asc, name asc", limit=1
    )
    return found[0] if found else None


def _fill_retail_contract(doc):
    if doc.retail_customer and not doc.retail_contract:
        doc.retail_contract = _main_contract(doc.retail_customer, doc.organization)


def _fill_dependents(doc):
    """Item 1 for the fields that depend on the organization and the currency."""
    _fill_fiscal_device(doc)
    _fill_cash_box(doc)
    _fill_acquiring(doc)
    _fill_retail_contract(doc)


@on_create(DOCTYPE)
def on_create_pos_register(doc):
    doc.code = doc.code or next_code(DOCTYPE, CODE_DIGITS)
    doc.organization = default_organization()
    doc.currency = get_setting("accounting_currency") or None
    doc.allow_negative_stock = 0
    doc.print_receipt = 1
    doc.deletion_mark = 0
    doc.retail_customer = frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"}, "name")
    doc.business_line = get_setting("default_business_line") or None
    _fill_dependents(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    for field in ORGANIZATION_DEPENDENTS:
        doc.set(field, None)
    _fill_dependents(doc)


def _autofilled_title(title):
    """The title is empty or was composed as «Каса {store title}»."""
    if not title:
        return True
    if not title.startswith(TITLE_PREFIX):
        return False
    return bool(frappe.db.exists("Business Unit", {"title": title[len(TITLE_PREFIX):]}))


@on_change(DOCTYPE, "store")
def on_change_store(doc, row=None):
    if not doc.store:
        return
    title, price_type = frappe.db.get_value("Business Unit", doc.store, ["title", "retail_price_type"]) or (None, None)
    if _autofilled_title(doc.title):
        doc.title = TITLE_PREFIX + (title or doc.store)
    doc.warehouse = doc.store
    doc.price_type = price_type


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    doc.cash_box = None
    _fill_cash_box(doc)


@on_change(DOCTYPE, "retail_customer")
def on_change_retail_customer(doc, row=None):
    doc.retail_contract = None
    _fill_retail_contract(doc)


@on_copy(DOCTYPE)
def on_copy_pos_register(doc, source):
    doc.code = next_code(DOCTYPE, CODE_DIGITS)
    doc.title = (_get(source, "title") or "") + " (копія)"
    doc.fiscal_device = None  # one register - one device
    doc.deletion_mark = 0
    doc.disabled = 0


# ---------------------------------------------------------------- choices and server checks (ROZ-041)
#
# Every @choice gives the filter of the form. At save the platform applies the same filter with the name of the value,
# which cannot carry the verbatim messages of the docs; so the filters answer «no restriction» while the document is
# being saved (_action is set by Frappe only in save) and `check_choices` throws the messages of the docs.
# Fields the structure lacks (Business Unit.organization, Counterparty.is_retail, Business Line.is_inactive) are
# restricted only when they exist.

RETAIL_CUSTOMER = "retail_customer"


def _saving(doc):
    return bool(getattr(doc, "_action", None))


def _choice(fieldname):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if _saving(doc) else fn(doc)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname)(wrapper)
        return fn

    return decorator


def _has(doctype, fieldname):
    return frappe.get_meta(doctype).has_field(fieldname)


def _org_filter(doctype, doc):
    """The filter by the organization of the register for the catalogs that have the field."""
    if _has(doctype, "organization"):
        return {"organization": _get(doc, "organization") or ""}
    return {}


def _title(doctype, name):
    return (frappe.db.get_value(doctype, name, "title") if _has(doctype, "title") else None) or name


def _allowed_organizations():
    """The organizations the session user may use (RLS, User Permission); None when the user is not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def _busy_devices(doc):
    return frappe.get_all(
        "POS Register",
        filters={"name": ["!=", _get(doc, "name") or ""], "fiscal_device": ["is", "set"]},
        pluck="fiscal_device",
        ignore_permissions=True,
    )


def _retail_customers():
    names = frappe.get_all("Counterparty", filters={"predefined_id": RETAIL_CUSTOMER}, pluck="name")
    if _has("Counterparty", "is_retail"):
        names += frappe.get_all("Counterparty", filters={"is_retail": 1}, pluck="name")
    return names


@_choice("organization")
def organization_choice(doc, row=None):
    allowed = _allowed_organizations()
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@_choice("store")
def store_choice(doc, row=None):
    return {"unit_type": "retail_store", "retail_point_kind": "automated", **_org_filter("Business Unit", doc)}


@_choice("warehouse")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", ["warehouse", "retail_store"]], **_org_filter("Business Unit", doc)}


@_choice("fiscal_device")
def fiscal_device_choice(doc, row=None):
    filters = {"organization": _get(doc, "organization") or "", "deletion_mark": 0}
    busy = _busy_devices(doc)
    if busy:
        filters["name"] = ["not in", busy]
    return filters


@_choice("cash_box")
def cash_box_choice(doc, row=None):
    filters = {"organization": _get(doc, "organization") or "", "deletion_mark": 0}
    if _get(doc, "currency"):
        filters["currency"] = doc.currency
    return filters


@_choice("currency")
def currency_choice(doc, row=None):
    currency = get_setting("accounting_currency")
    return {"name": currency} if currency else {}


@_choice("price_type")
def price_type_choice(doc, row=None):
    filters = {"for_sale": 1, "amount_includes_vat": 1}
    if _get(doc, "currency"):
        filters["currency"] = doc.currency
    return filters


@_choice("acquiring_contract")
def acquiring_contract_choice(doc, row=None):
    return {"organization": _get(doc, "organization") or ""}


@_choice("retail_customer")
def retail_customer_choice(doc, row=None):
    return {"name": ["in", _retail_customers() or [""]]}


@_choice("retail_contract")
def retail_contract_choice(doc, row=None):
    return {"counterparty": _get(doc, "retail_customer") or "", "organization": _get(doc, "organization") or ""}


@_choice("business_line")
def business_line_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    if _has("Business Line", "is_inactive"):
        filters["is_inactive"] = 0
    return filters


def _fits(doctype, name, filters):
    return bool(frappe.db.exists(doctype, {**filters, "name": name}))


def _check_org(doc):
    organization = _get(doc, "organization")
    allowed = _allowed_organizations()
    if organization and allowed is not None and organization not in allowed:
        frappe.throw("Немає доступу до організації", frappe.PermissionError)


def _check_store(doc):
    store = _get(doc, "store")
    if store and not _fits("Business Unit", store, store_choice(doc)):
        if frappe.db.get_value("Business Unit", store, "unit_type") == "retail_store" and _has("Business Unit", "organization"):
            if frappe.db.get_value("Business Unit", store, "retail_point_kind") == "automated":
                frappe.throw(f"Магазин „{_title('Business Unit', store)}“ належить іншій організації")
        frappe.throw(f"Магазин „{_title('Business Unit', store)}“ не автоматизована торгова точка")


def _check_warehouse(doc):
    warehouse = _get(doc, "warehouse")
    if warehouse and not _fits("Business Unit", warehouse, warehouse_choice(doc)):
        if frappe.db.get_value("Business Unit", warehouse, "unit_type") in ("warehouse", "retail_store"):
            frappe.throw(f"Склад „{_title('Business Unit', warehouse)}“ належить іншій організації")
        frappe.throw(f"Склад „{_title('Business Unit', warehouse)}“ має недопустимий тип")


def _check_fiscal_device(doc):
    device = _get(doc, "fiscal_device")
    if not device:
        return
    values = frappe.db.get_value("Fiscal Device Setting", device, ["organization", "title"], as_dict=True)
    if values and values.organization != _get(doc, "organization"):
        frappe.throw(f"Пристрій „{values.title or device}“ належить іншій організації")
    other = frappe.get_all(
        "POS Register",
        filters={"name": ["!=", _get(doc, "name") or ""], "fiscal_device": device},
        pluck="name",
        limit=1,
        ignore_permissions=True,
    )
    if other:
        frappe.throw(f"Пристрій „{values.title if values and values.title else device}“ використовується касою „{_title(DOCTYPE, other[0])}“")


def _check_cash_box(doc):
    box = _get(doc, "cash_box")
    if not box:
        return
    values = frappe.db.get_value("Cash Box", box, ["organization", "currency"], as_dict=True)
    if not values:
        return
    if values.organization != _get(doc, "organization"):
        frappe.throw(f"Каса „{_title('Cash Box', box)}“ належить іншій організації")
    if _get(doc, "currency") and values.currency != doc.currency:
        frappe.throw(f"Каса „{_title('Cash Box', box)}“ має іншу валюту")


def _check_currency(doc):
    currency = get_setting("accounting_currency")
    if _get(doc, "currency") and currency and doc.currency != currency:
        frappe.throw("Каса РРО працює тільки в національній валюті")


def _check_price_type(doc):
    price_type = _get(doc, "price_type")
    if price_type and not _fits("Price Type", price_type, price_type_choice(doc)):
        frappe.throw(f"Вид цін „{_title('Price Type', price_type)}“ не підходить для роздрібу")


def _check_acquiring(doc):
    contract = _get(doc, "acquiring_contract")
    if contract and frappe.db.get_value("Acquiring Terminal", contract, "organization") != _get(doc, "organization"):
        frappe.throw(f"Угода „{_title('Acquiring Terminal', contract)}“ належить іншій організації")


def _check_customer(doc):
    customer = _get(doc, "retail_customer")
    if customer and customer not in _retail_customers():
        frappe.throw(f"Контрагент „{_title('Counterparty', customer)}“ не є роздрібним покупцем")
    contract = _get(doc, "retail_contract")
    if not contract:
        return
    values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
    if values and (values.counterparty != customer or values.organization != _get(doc, "organization")):
        name = frappe.db.get_value("Counterparty Contract", contract, "contract_name") or contract
        frappe.throw(f"Договір „{name}“ не належить контрагенту")


def _check_business_line(doc):
    line = _get(doc, "business_line")
    if line and not _fits("Business Line", line, business_line_choice(doc)):
        frappe.throw(f"Напрям діяльності „{_title('Business Line', line)}“ не активний")


@totals(DOCTYPE)
def check_choices(doc):
    """The server checks of the choices; they run at save only."""
    if getattr(doc, "_action", None) in (None, "cancel"):
        return
    _check_org(doc)
    _check_store(doc)
    _check_warehouse(doc)
    _check_fiscal_device(doc)
    _check_cash_box(doc)
    _check_currency(doc)
    _check_price_type(doc)
    _check_acquiring(doc)
    _check_customer(doc)
    _check_business_line(doc)
    _check_cashiers(doc)


# ---------------------------------------------------------------- cashiers table (ROZ-043)
#
# Source of truth: docs/роздріб/каси-рро.md, "Поведінка полів › ТЧ Касири". The structure default of
# `can_close_shift` is 0 (the DocType JSON is outside this task), so the docs defaults are set here when the user of
# a new row is chosen.

CASHIER_ROLE = "Касир"
CASHIERS = "cashiers"


def _row_users(doc, row=None):
    """The users already in the table, except the row being edited."""
    skip = _get(row, "name") if row is not None else None
    return [
        _get(r, "user")
        for r in (_get(doc, CASHIERS) or [])
        if _get(r, "user") and (skip is None or _get(r, "name") != skip)
    ]


def _cashier_users():
    return frappe.get_all("Has Role", filters={"role": CASHIER_ROLE, "parenttype": "User"}, pluck="parent")


@on_change(DOCTYPE, "cashiers.user")
def on_change_cashier_user(doc, row=None):
    if row is None:
        return
    if not _get(row, "creation"):  # a row not saved yet: the docs defaults of the checkboxes
        if not _get(row, "can_refund"):
            row.can_close_shift = 1
        row.can_refund = _get(row, "can_refund", 0) or 0
    user = _get(row, "user")
    row.employee = frappe.db.get_value("Employee", {"user": user}, "name") if user else None


@choice(DOCTYPE, "cashiers.user")
def cashier_user_choice(doc, row=None):
    if _saving(doc):
        return {}
    names = [u for u in _cashier_users() if u not in _row_users(doc, row)]
    return {"enabled": 1, "name": ["in", names or [""]]}


@choice(DOCTYPE, "cashiers.employee")
def cashier_employee_choice(doc, row=None):
    if _saving(doc):
        return {}
    return _org_filter("Employee", doc)


def _check_cashiers(doc):
    roles = None
    seen = set()
    for row in _get(doc, CASHIERS) or []:
        user = _get(row, "user")
        if user:
            if roles is None:
                roles = set(_cashier_users())
            if user not in roles:
                frappe.throw(f"Користувач „{user}“ не має ролі „{CASHIER_ROLE}“")
            if user in seen:
                frappe.throw("Касир уже доданий")
            seen.add(user)
        employee = _get(row, "employee")
        if employee and _has("Employee", "organization"):
            values = frappe.db.get_value("Employee", employee, ["organization", "title"], as_dict=True) if _has("Employee", "title") else None
            organization = values.organization if values else frappe.db.get_value("Employee", employee, "organization")
            if organization != _get(doc, "organization"):
                name = (values.title if values and values.title else None) or employee
                frappe.throw(f"Співробітник „{name}“ не належить організації каси")
