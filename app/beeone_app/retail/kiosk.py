# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cashier mode (ROZ-302): a user with «Робоче місце касира» (`User Default.pos_only`) works only in the cashier workplace.

Single source of truth: docs/компанія/налаштування-користувачів.md («Робоче місце касира») and
docs/роздріб/робоче-місце-касира.md («Режим касира»).

* `guard()` (before_request): the server refuses every method, resource and page of such a user except the cashier
  workplace, its journal, the cash program and the few platform methods a page needs; every refusal is an event
  `kiosk.blocked` of the journal of the cash desk.
* `boot(bootinfo)`: the flag `beeone_pos_only`; the window shell of BeeOne is switched off for the user, the page
  `pos-workplace` is the whole screen (beeone_kiosk.js).
* `ensure_register(user)`: the automatic setup of a cash register on the first entry (`kiosk.autosetup`).
"""

import frappe
from frappe import _

CACHE_KEY = "beeone_app:pos_only:{0}"
BLOCKED = "Доступно лише робоче місце касира"
PAGE = "pos-workplace"

# methods the cashier workplace calls; any other method is refused
ALLOWED_METHOD_PREFIXES = (
    "beeone_app.retail.page.pos_workplace.",
    "beeone_app.retail.pos_log.",
    "beeone_app.retail.agent.",
    "frappe.desk.desk_page.",
    "frappe.realtime.",
    "frappe.auth.",
    "frappe.sessions.",
    "frappe.translate.",
    "frappe.www.login.",
    "frappe.core.doctype.user.user.get_",
    "frappe.desk.form.utils.get_",
    "frappe.client.get_time_zone",
    "frappe.model.utils.user_settings.",
    "frappe.core.doctype.session_default_settings.session_default_settings.get_session_default_values",
    "frappe.desk.doctype.notification_log.notification_log.",
    "frappe.desk.search.get_link_title",
    "frappe.desk.link_title.get_titles",
)
ALLOWED_METHODS = {"logout", "login", "version", "ping", "frappe.client.get_count", "frappe.utils.change_log.show_update_popup", "frappe.desk.notifications.get_notification_info", "frappe.desk.notifications.get_open_count"}
# link fields of the workplace look up only these doctypes
SEARCH_METHODS = ("frappe.desk.search.search_link", "frappe.desk.search.search_widget", "frappe.client.validate_link", "frappe.client.validate_link_and_fetch", "frappe.client.get_value")
SEARCH_DOCTYPES = {"Item", "POS Register", "Counterparty", "Discount Card", "Item Variant", "Batch", "POS Receipt", "POS Shift", "Serial Number"}
# paths outside /api: the shell of the desk (its routes are guarded on the client), assets, the socket, the print view of a receipt
ALLOWED_PATH_PREFIXES = ("/app", "/desk", "/assets", "/files", "/socket.io", "/login", "/website_script.js", "/printview", "/api/method/")


def is_pos_only(user=None) -> bool:
    user = user or frappe.session.user
    if not user or user in ("Guest", "Administrator"):
        return False
    key = CACHE_KEY.format(user)
    value = frappe.cache().get_value(key)
    if value is None:
        value = 0
        if frappe.db.has_column("User Default", "pos_only"):
            value = 1 if frappe.db.get_value("User Default", {"user": user}, "pos_only") else 0
        frappe.cache().set_value(key, value, expires_in_sec=300)
    return bool(int(value))


def clear_cache(user):
    frappe.cache().delete_value(CACHE_KEY.format(user))


def _method_allowed(method: str, form) -> bool:
    if method in ALLOWED_METHODS or method.startswith(ALLOWED_METHOD_PREFIXES):
        return True
    if method in SEARCH_METHODS:
        doctype = form.get("doctype") or form.get("txt_doctype")
        return doctype in SEARCH_DOCTYPES
    return False


def _blocked(what: str):
    from beeone_app.retail.pos_log import log_event

    log_event("kiosk.blocked", level="warning", message=BLOCKED, data={"request": what})
    frappe.db.commit()
    raise frappe.PermissionError(_(BLOCKED))


def guard():
    """before_request: the cashier mode lets through only the workplace."""
    request = getattr(frappe.local, "request", None)
    if request is None or not is_pos_only():
        return
    path = request.path or ""
    if path.startswith("/api/method/"):
        method = path[len("/api/method/"):].strip("/")
        if not _method_allowed(method, frappe.local.form_dict or {}):
            _blocked(f"method {method}")
        return
    if path.startswith("/api/"):
        _blocked(f"{request.method} {path}")
    if path == "/" or path.startswith(ALLOWED_PATH_PREFIXES):
        return
    _blocked(f"{request.method} {path}")


def boot(bootinfo):
    """The flag of the cashier mode; the window shell is not used in it."""
    pos_only = is_pos_only()
    bootinfo.beeone_pos_only = 1 if pos_only else 0
    if pos_only:
        shell = bootinfo.get("beeone_shell")
        if isinstance(shell, dict):
            shell["enabled"] = 0
        bootinfo.home_page = PAGE


def on_user_default_update(doc, method=None):
    """«так» or «ні» changes the interface at once: the cache is dropped, the sessions of the user end."""
    before = doc.get_doc_before_save()
    clear_cache(doc.user)
    if before is not None and bool(before.get("pos_only")) == bool(doc.get("pos_only")):
        return
    if doc.user != frappe.session.user:
        from frappe.sessions import clear_sessions

        clear_sessions(user=doc.user, force=True)


# ---------------------------------------------------------------- automatic setup


def _one(doctype, filters, order_by="creation asc"):
    names = frappe.get_all(doctype, filters=filters, pluck="name", order_by=order_by, limit=1, ignore_permissions=True)
    return names[0] if names else None


def _organization(defaults):
    if defaults.get("organization"):
        return defaults.organization
    orgs = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return orgs[0] if len(orgs) == 1 else None


def _store(organization, warehouse, price_type):
    meta = frappe.get_meta("Business Unit")
    def ok(name):
        if not name:
            return False
        values = frappe.db.get_value("Business Unit", name, ["unit_type", "retail_point_kind"], as_dict=True) or {}
        return values.get("unit_type") == "retail_store" and values.get("retail_point_kind") == "automated"
    if ok(warehouse):
        return warehouse
    filters = {"unit_type": "retail_store", "retail_point_kind": "automated", "deletion_mark": 0}
    if meta.has_field("organization"):
        filters["organization"] = organization
    store = _one("Business Unit", filters)
    if store:
        return store
    # a retail store has the required «Вид цін роздрібної торгівлі» (KOM-006): the price type of the new register
    doc = frappe.get_doc({"doctype": "Business Unit", "title": _("Магазин"), "unit_type": "retail_store",
                          "retail_point_kind": "automated", "retail_price_type": price_type})
    if meta.has_field("organization"):
        doc.organization = organization
    return doc.insert(ignore_permissions=True).name


def _price_type(defaults, currency):
    filters = {"for_sale": 1, "amount_includes_vat": 1, "currency": currency}
    if defaults.get("sale_price_type") and frappe.db.exists("Price Type", {**filters, "name": defaults.sale_price_type}):
        return defaults.sale_price_type
    found = _one("Price Type", filters)
    if found:
        return found
    return frappe.get_doc({"doctype": "Price Type", "title": _("Роздрібна"), **filters}).insert(ignore_permissions=True).name


def _cash_box(organization, currency, defaults):
    if defaults.get("cash_box") and frappe.db.get_value("Cash Box", defaults.cash_box, "organization") == organization:
        return defaults.cash_box
    found = _one("Cash Box", {"organization": organization, "currency": currency, "deletion_mark": 0})
    if found:
        return found
    return frappe.get_doc({"doctype": "Cash Box", "title": _("Каса організації"), "organization": organization, "currency": currency}).insert(ignore_permissions=True).name


def _retail_contract(customer, organization):
    """The contract of the retail customer: the main valid «З покупцем» one, else a new contract (counterparties rule)."""
    from frappe.utils import nowdate

    from beeone_app.counterparties.contracts import CONTRACT, MAIN_CONTRACT_NAME, get_default_contract

    found = get_default_contract(customer, organization, "with_customer", nowdate())
    if found:
        return found
    from beeone_app.company.settings import get_setting

    doc = frappe.get_doc(
        {
            "doctype": CONTRACT,
            "counterparty": customer,
            "organization": organization,
            "contract_kind": "with_customer",
            "contract_name": MAIN_CONTRACT_NAME,
            "contract_date": nowdate(),
            "settlement_currency": get_setting("accounting_currency"),
            "settlement_mode": "by_contract",
        }
    )
    doc.flags.ignore_permissions = True
    return doc.insert().name


def ensure_register(user=None):
    """The register of a user of the cashier mode: the first one where the user is a cashier, else a new one."""
    user = user or frappe.session.user
    existing = frappe.get_all("POS Register Cashier", filters={"user": user, "parenttype": "POS Register"}, pluck="parent", limit=1, ignore_permissions=True)
    if existing:
        return existing[0]
    from beeone_app.company.settings import get_setting
    from beeone_app.retail.pos_log import log_event

    defaults = frappe._dict(frappe.db.get_value("User Default", {"user": user}, ["organization", "warehouse", "sale_price_type", "cash_box"], as_dict=True) or {})
    organization = _organization(defaults)
    if not organization:
        frappe.throw(_("Вкажіть основну організацію користувача"))
    currency = get_setting("accounting_currency") or "UAH"
    price_type = _price_type(defaults, currency)
    store = _store(organization, defaults.get("warehouse"), price_type)
    customer = frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"})
    full_name = frappe.db.get_value("User", user, "full_name") or user
    register = frappe.get_doc(
        {
            "doctype": "POS Register",
            "title": f"{_('Каса')} {full_name}"[:100],
            "organization": organization,
            "store": store,
            "warehouse": store,
            "cash_box": _cash_box(organization, currency, defaults),
            "currency": currency,
            "price_type": price_type,
            "retail_customer": customer,
            "retail_contract": _retail_contract(customer, organization) if customer else None,
            "business_line": get_setting("default_business_line"),
            "cashiers": [{"user": user, "can_close_shift": 1, "can_refund": 1}],
        }
    )
    register.insert(ignore_permissions=True)
    log_event("kiosk.autosetup", message=f"Створено касу РРО „{register.title}“", pos_register=register.name, user=user,
              data={"organization": organization, "store": store, "price_type": register.price_type})
    return register.name
