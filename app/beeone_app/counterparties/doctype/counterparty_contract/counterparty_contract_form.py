# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Header behavior of the Counterparty Contract: counterparty, organization, kind (KNT-017),
settlement fields and visibility by kind (KNT-019), number, date, valid until, name, comment and
deletion mark (KNT-018); FND-004, FND-005.

Source of truth: docs/контрагенти/договори-контрагентів.md, "Поведінка полів › Шапка"
(Контрагент, Організація, Вид договору, Номер, Дата, Дійсний до, Найменування, Коментар, Валюта
розрахунків, Ведення взаєморозрахунків, Строк оплати, Ліміт заборгованості, Винагорода комісіонера).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.counterparties.contract_name import build_name, looks_automatic

DOCTYPE = "Counterparty Contract"
COPIED = (
    "counterparty", "organization", "contract_kind",
    "settlement_currency", "settlement_mode", "payment_term_days", "payment_terms", "credit_limit", "commission_percent",
    "contract_name", "comment",
    "price_type", "counterparty_price_type", "discount_type", "counterparty_bank_account",
)
CREDIT_LIMIT_ROLES = ("Адміністратор", "Керівник")
CUSTOMER = "with_customer"
SUPPLIER = "with_supplier"
COMMISSION_AGENT = "with_commission_agent"
CONSIGNOR = "with_consignor"
KINDS = (CUSTOMER, SUPPLIER, COMMISSION_AGENT, CONSIGNOR, "other")

# Fields shown only for the listed kinds; a field that is not shown for the kind is cleared.
FIELDS_BY_KIND = {
    CUSTOMER: ("price_type", "discount_type", "credit_limit"),
    SUPPLIER: ("counterparty_price_type",),
    COMMISSION_AGENT: ("price_type", "discount_type", "commission_percent"),
    CONSIGNOR: ("counterparty_price_type", "commission_percent"),
    "other": (),
}
KIND_FIELDS = tuple(sorted({f for fields in FIELDS_BY_KIND.values() for f in fields}))
ZERO_DEFAULTS = {"credit_limit": 0, "commission_percent": 0}


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not _get(doc, "creation")


def kind_for_counterparty(counterparty):
    """Default kind by the counterparty flags: only supplier -> supplier; otherwise customer."""
    if not counterparty:
        return CUSTOMER
    flags = frappe.db.get_value("Counterparty", counterparty, ["is_customer", "is_supplier"], as_dict=True)
    if flags and flags.is_supplier and not flags.is_customer:
        return SUPPLIER
    return CUSTOMER


def allowed_kinds():
    """Contract kinds that may be chosen; commission kinds depend on the functional options."""
    from beeone_app.company.settings import is_enabled

    kinds = [CUSTOMER, SUPPLIER]
    if is_enabled("use_commission_out"):
        kinds.append(COMMISSION_AGENT)
    if is_enabled("use_commission_in"):
        kinds.append(CONSIGNOR)
    kinds.append("other")
    return kinds


def _default_organization():

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def on_create_contract(doc):
    """Counterparty and kind from the creation context, organization from user settings."""
    context = _context(doc)
    doc.counterparty = context.get("counterparty") or None
    doc.organization = _default_organization()
    kind = context.get("contract_kind")
    doc.contract_kind = kind if kind in KINDS else kind_for_counterparty(doc.counterparty)
    doc.settlement_currency = _accounting_currency()
    doc.settlement_mode = "by_contract"
    doc.payment_term_days = 0
    doc.credit_limit = 0
    doc.commission_percent = 0
    doc.price_type = _default_price_type() if doc.contract_kind in (CUSTOMER, COMMISSION_AGENT) else None
    doc.counterparty_price_type = None
    doc.discount_type = None
    doc.counterparty_bank_account = _main_bank_account(doc.counterparty)
    doc.contract_name = None
    doc.contract_number = None
    doc.contract_date = frappe.utils.today()
    doc.valid_until = None
    doc.comment = None
    doc.deletion_mark = 0


def _default_price_type():
    """Sale price type of the user settings, else the "Основний вид цін продажу" constant."""
    from beeone_app.company.settings import get_setting

    value = frappe.db.get_value("User Default", {"user": frappe.session.user}, "sale_price_type")
    return value or get_setting("default_sales_price_type") or None


def _main_bank_account(counterparty):
    """main_bank_account is added by KNT-025; until then the account is empty."""
    if not counterparty or not frappe.get_meta("Counterparty").has_field("main_bank_account"):
        return None
    return frappe.db.get_value("Counterparty", counterparty, "main_bank_account") or None


def counterparty_price_type_owner(value):
    return frappe.db.get_value("Counterparty Price Type", value, "counterparty") if value else None


def bank_account_owner(value):
    """(owner_type, owner) of a bank account."""
    if not value:
        return None, None
    row = frappe.db.get_value("Bank Account", value, ["owner_type", "owner"], as_dict=True)
    return (row.owner_type, row.owner) if row else (None, None)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency") or None


def clear_hidden_fields(doc):
    """Reset the fields that do not belong to the contract kind (payment_term_days stays)."""
    shown = FIELDS_BY_KIND.get(_get(doc, "contract_kind"), ())
    for field in KIND_FIELDS:
        if field in shown:
            continue
        if _get(doc, field) not in (None, "", 0):
            doc.set(field, ZERO_DEFAULTS.get(field))


@on_copy(DOCTYPE)
def on_copy_contract(doc, source):
    for field in COPIED:
        doc.set(field, _get(source, field))
    doc.contract_number = None
    doc.contract_date = frappe.utils.today()
    doc.valid_until = None
    doc.deletion_mark = 0
    # the name stays as in the original; if it is the A1 name of the original, it is recomputed
    # only after the user changes the number, date or kind
    doc.flags.source_auto_name = _auto_name(source)


def _auto_name(doc):
    """A1 name for the values of the document."""
    if not _get(doc, "contract_date"):
        return None
    return build_name(_get(doc, "contract_kind"), _get(doc, "contract_number"), _get(doc, "contract_date"))


def _stored_auto_name(doc):
    """A1 name for the stored (previous) values of a saved contract."""
    if _is_new(doc) or not _get(doc, "name"):
        return None
    row = frappe.db.get_value(
        DOCTYPE, doc.name, ["contract_kind", "contract_number", "contract_date"], as_dict=True
    )
    if not row or not row.contract_date:
        return None
    return build_name(row.contract_kind, row.contract_number, row.contract_date)


def is_automatic_name(doc):
    """The name is empty or equals A1 for the previous values (stored values, the copy source, or the A1 shape, which
    covers repeated changes before the save)."""
    name = _get(doc, "contract_name")
    if not name:
        return True
    flags = getattr(doc, "flags", None)
    source = (flags or {}).get("source_auto_name") if flags is not None else None
    return name in (_stored_auto_name(doc), source) or looks_automatic(name)


def refresh_auto_name(doc):
    """Recompute the name by A1 when it is empty or automatic and the date is known."""
    if not _get(doc, "contract_date") or not is_automatic_name(doc):
        return
    doc.contract_name = _auto_name(doc)


def fill_name_on_save(doc, method=None):
    """Write: an empty name is formed by A1 (a manual name is kept); not longer than 150 characters."""
    if _get(doc, "contract_date") and not _get(doc, "contract_name"):
        doc.contract_name = _auto_name(doc)
    name = _get(doc, "contract_name")
    if name and len(name) > 150:
        doc.contract_name = name[:150]


@on_change(DOCTYPE, "contract_number")
def on_change_contract_number(doc, row=None):
    refresh_auto_name(doc)


@on_change(DOCTYPE, "contract_date")
def on_change_contract_date(doc, row=None):
    refresh_auto_name(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Before the first save the kind is recomputed by the flags of the new counterparty."""
    if _is_new(doc):
        counterparty = _get(doc, "counterparty")
        doc.contract_kind = kind_for_counterparty(counterparty)
        if counterparty_price_type_owner(_get(doc, "counterparty_price_type")) != counterparty:
            doc.counterparty_price_type = None
        if bank_account_owner(_get(doc, "counterparty_bank_account")) != ("counterparty", counterparty):
            doc.counterparty_bank_account = None


@on_change(DOCTYPE, "contract_kind")
def on_change_contract_kind(doc, row=None):
    clear_hidden_fields(doc)
    refresh_auto_name(doc)


@choice(DOCTYPE, "settlement_currency", message="Валюта «{значення}» недоступна для вибору")
def choose_settlement_currency(doc, row=None):
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_multi_currency"):
        return {"name": _accounting_currency() or ""}
    marked = frappe.get_all("Currency", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True) \
        if frappe.get_meta("Currency").has_field("deletion_mark") else []
    return {"name": ["not in", marked]} if marked else {}


@choice(DOCTYPE, "price_type", message="Вид цін «{значення}» недоступний для вибору")
def choose_price_type(doc, row=None):
    return {"disabled": 0, "for_sale": 1}


@choice(DOCTYPE, "counterparty_price_type", message="Вид цін «{значення}» не належить контрагенту договору")
def choose_counterparty_price_type(doc, row=None):
    return {"counterparty": _get(doc, "counterparty") or "", "disabled": 0}


@choice(DOCTYPE, "discount_type", message="Вид знижки «{значення}» недоступний для вибору")
def choose_discount_type(doc, row=None):
    return {"disabled": 0}


@choice(DOCTYPE, "counterparty_bank_account", message="Банківський рахунок «{значення}» не належить контрагенту договору")
def choose_bank_account(doc, row=None):
    # accounts in the settlement currency are listed first (see order_bank_accounts); the choice is not limited by it
    return {"owner_type": "counterparty", "owner": _get(doc, "counterparty") or "", "deletion_mark": 0}


def order_bank_accounts(doc, accounts):
    """Sort the accounts so that those in the settlement currency come first (stable)."""
    currency = _get(doc, "settlement_currency")
    return sorted(accounts, key=lambda a: 0 if _get(a, "currency") == currency else 1)


def can_change_credit_limit(user=None):
    return bool(set(frappe.get_roles(user)) & set(CREDIT_LIMIT_ROLES))


@choice(DOCTYPE, "counterparty", message="„{значення}“ — група контрагентів, вибрати можна лише елемент")
def choose_counterparty(doc, row=None):
    return {"is_group": 0}


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def choose_organization(doc, row=None):
    # deletion_mark has permlevel 1: exclude by name, as the other forms do
    marked = frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True)
    return {"name": ["not in", marked]} if marked else {}


def read_only_fields(doc):
    """The owner cannot be changed after the first save."""
    fields = [] if _is_new(doc) else ["counterparty"]
    if not can_change_credit_limit():
        fields.append("credit_limit")
        fields.append("credit_lines")
    return fields


def visible_fields(doc) -> set:
    """Common fields plus the fields of the contract kind (options may hide some of them)."""
    from beeone_app.company.settings import is_enabled

    kind = _get(doc, "contract_kind")
    visible = {"settlement_mode", "payment_term_days", "payment_terms", "credit_lines", "counterparty_bank_account"}
    if is_enabled("use_multiple_organizations"):
        visible.add("organization")
    if is_enabled("use_multi_currency"):
        visible.add("settlement_currency")
    visible |= set(FIELDS_BY_KIND.get(kind, ()))
    if not is_enabled("use_discounts") or kind != CUSTOMER:
        visible.discard("discount_type")
    if "commission_percent" in visible:
        option = "use_commission_out" if kind == COMMISSION_AGENT else "use_commission_in"
        if not is_enabled(option):
            visible.discard("commission_percent")
    return visible


# Fields the form shows or hides by visible_fields(); the legacy payment_term_days and credit_limit stay hidden always.
STATEFUL_FIELDS = tuple(
    sorted((set(KIND_FIELDS) | {"organization", "settlement_currency", "settlement_mode", "payment_terms", "credit_lines",
                                "counterparty_bank_account"}) - {"payment_term_days", "credit_limit"})
)


def form_state(doc) -> dict:
    """{"hidden": [...], "read_only": [...]} for the form: visible_fields() and read_only_fields() applied to it."""
    visible = visible_fields(doc)
    return {
        "hidden": [field for field in STATEFUL_FIELDS if field not in visible],
        "read_only": [field for field in read_only_fields(doc) if field != "credit_limit"],
    }
