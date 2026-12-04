# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Acquiring Terminal: behavior of the header fields — organization, acquirer, contract, bank account, currency,
commission, availability (GRO-264); FND-004.

Source of truth: docs/гроші/еквайрингові-договори.md, "Поведінка полів › Шапка".
Server checks, choice limits and prohibitions are GRO-265.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "Acquiring Terminal"
OTHER_KIND = "other"
COMMISSION_ITEM = "bank_services"  # predefined id of «Банківські послуги»
DELETION_ROLES = ("Бухгалтер-обліковець", "Керівник")
# documents that refer to the terminal: (doctype, link field)
DOCUMENT_LINKS = (
    ("Card Payment", "acquiring_terminal"),
    ("Bank Receipt", "acquiring_terminal"),
    ("Acquiring Settlements", "acquiring_terminal"),
)


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not _get(doc, "creation")


def _user_organization():
    """The main organization of the user (User Default); the constant default_organization is the fallback."""
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _account_currency(account):
    return frappe.db.get_value("Bank Account", account, "currency") if account else None


def _account_organization(account):
    owner = frappe.db.get_value("Bank Account", account, ["owner_doctype", "owner"], as_dict=True)
    return owner.owner if owner and owner.owner_doctype == "Organization" else None


def _single_other_contract(acquirer, organization):
    """The only «Інший» contract of the acquirer in the organization; none or several give None."""
    if not acquirer or not organization:
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": acquirer, "organization": organization, "contract_kind": OTHER_KIND, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


def _predefined_item():
    return frappe.db.get_value("Income Expense Item", {"predefined_id": COMMISSION_ITEM})


def _has_documents(doc):
    name = _get(doc, "name")
    if _is_new(doc) or not name:
        return False
    return any(frappe.db.exists(doctype, {field: name}) for doctype, field in DOCUMENT_LINKS)


@on_create(DOCTYPE)
def on_create_terminal(doc):
    doc.organization = _user_organization()
    doc.bank_account = (
        frappe.db.get_value("Organization", doc.organization, "main_bank_account") if doc.organization else None
    )
    doc.currency = _account_currency(doc.bank_account)
    doc.commission_percent = 0
    doc.commission_withheld = 1
    doc.is_inactive = 0
    doc.deletion_mark = 0
    doc.acquirer_contract = _single_other_contract(_get(doc, "acquirer"), doc.organization)


@on_copy(DOCTYPE)
def on_copy_terminal(doc, source):
    """The rest stays as in the original; the code is given anew at the first save."""
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.code = None
    doc.terminal_id = None
    doc.deletion_mark = 0
    doc.is_inactive = 0


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The account and the contract of another organization are cleared without a question; no account -> no currency."""
    organization = _get(doc, "organization")
    account = _get(doc, "bank_account")
    if account and _account_organization(account) != organization:
        doc.bank_account = None
        doc.currency = None
    contract = _get(doc, "acquirer_contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != organization:
        doc.acquirer_contract = None


@on_change(DOCTYPE, "acquirer")
def on_change_acquirer(doc, row=None):
    doc.acquirer_contract = _single_other_contract(_get(doc, "acquirer"), _get(doc, "organization"))


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    doc.currency = _account_currency(_get(doc, "bank_account"))


@on_change(DOCTYPE, "commission_percent")
def on_change_commission_percent(doc, row=None):
    """A positive percent fills an empty expense item with «Банківські послуги»; zero clears the item."""
    if float(_get(doc, "commission_percent", 0)) > 0:
        if not _get(doc, "commission_expense_item"):
            doc.commission_expense_item = _predefined_item()
    else:
        doc.commission_expense_item = None


def read_only_fields(doc):
    """`code` and `currency` always; `organization` and `acquirer` when the terminal has documents."""
    fields = ["code", "currency"]
    if _has_documents(doc):
        fields += ["organization", "acquirer"]
    return fields


def visible_fields(doc, roles=None):
    """All fields except those hidden by the options, the commission and the roles."""
    from beeone_app.company.settings import is_enabled

    hidden = set()
    if not is_enabled("use_multiple_organizations"):
        hidden.add("organization")
    if not is_enabled("use_contracts"):
        hidden.add("acquirer_contract")
    if float(_get(doc, "commission_percent", 0)) <= 0:
        hidden |= {"commission_expense_item", "commission_withheld"}
    if not is_enabled("use_retail"):
        hidden.add("retail_point")
    if roles is None:
        roles = frappe.get_roles()
    if not set(roles) & set(DELETION_ROLES):
        hidden.add("deletion_mark")
    return {df.fieldname for df in frappe.get_meta(DOCTYPE).fields} - hidden


# ---------------------------------------------------------------- choices and server checks (GRO-265)
#
# Every @choice gives the filter of the form. At save the platform applies the same filter with the bare name of the
# value, which cannot carry the verbatim messages of the docs; so the filters answer «no restriction» while the
# document is being saved (_action is set by Frappe only in save) and `check_choices` throws the messages of the docs.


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


def _title(doctype, name, field="title"):
    meta = frappe.get_meta(doctype)
    return (frappe.db.get_value(doctype, name, field) if meta.has_field(field) else None) or name


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when the user is not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@_choice("organization")
def organization_choice(doc, row=None):
    allowed = _allowed_organizations()
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@_choice("acquirer")
def acquirer_choice(doc, row=None):
    return {"is_group": 0, "deletion_mark": 0, "counterparty_kind": "legal_entity"}


@_choice("acquirer_contract")
def acquirer_contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "acquirer") or "",
        "organization": _get(doc, "organization") or "",
        "deletion_mark": 0,
    }


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    return {
        "owner_doctype": "Organization",
        "owner": _get(doc, "organization") or "",
        "is_closed": 0,
        "deletion_mark": 0,
    }


@_choice("currency")
def currency_choice(doc, row=None):
    currency = _account_currency(_get(doc, "bank_account"))
    return {"name": currency} if currency else {}


@_choice("commission_expense_item")
def commission_item_choice(doc, row=None):
    return {"item_kind": "expense", "is_group": 0}


@_choice("retail_point")
def retail_point_choice(doc, row=None):
    return {"unit_type": "retail_store"}


def _check_organization(doc):
    organization = _get(doc, "organization")
    if not organization:
        frappe.throw("Не заповнено поле „Організація“")
    allowed = _allowed_organizations()
    if allowed is not None and organization not in allowed:
        frappe.throw("Немає доступу до організації", frappe.PermissionError)
    if not _is_new(doc):
        stored = frappe.db.get_value(DOCTYPE, doc.name, "organization")
        if stored and stored != organization and _has_documents(doc):
            frappe.throw("За терміналом є документи, змінити організацію не можна")


def _check_acquirer(doc):
    acquirer = _get(doc, "acquirer")
    if not acquirer:
        frappe.throw("Не заповнено поле „Еквайр“")
    if frappe.db.get_value("Counterparty", acquirer, "is_group"):
        frappe.throw("Еквайр має бути елементом довідника контрагентів, а не групою")


def _check_contract(doc):
    contract = _get(doc, "acquirer_contract")
    if not contract:
        return
    values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
    if not values:
        return
    name = _title("Counterparty Contract", contract, "contract_name")
    if values.counterparty != _get(doc, "acquirer"):
        frappe.throw(f"Договір „{name}“ не належить еквайру „{_title('Counterparty', doc.acquirer)}“")
    if values.organization != _get(doc, "organization"):
        frappe.throw(f"Договір „{name}“ не належить організації „{_title('Organization', doc.organization)}“")


def _check_bank_account(doc):
    account = _get(doc, "bank_account")
    if not account:
        frappe.throw("Не заповнено поле „Банківський рахунок“")
    values = frappe.db.get_value(
        "Bank Account", account, ["owner_doctype", "owner", "is_closed", "deletion_mark", "currency"], as_dict=True
    )
    if not values:
        return
    if values.owner_doctype != "Organization" or values.owner != _get(doc, "organization"):
        name = _title("Bank Account", account, "iban")
        frappe.throw(f"Рахунок „{name}“ не належить організації „{_title('Organization', doc.organization)}“")
    changed = _is_new(doc) or frappe.db.get_value(DOCTYPE, doc.name, "bank_account") != account
    if changed and (values.is_closed or values.deletion_mark):
        frappe.throw(f"Рахунок „{_title('Bank Account', account, 'iban')}“ закритий або позначений на видалення")


def _check_currency(doc):
    account = _get(doc, "bank_account")
    if not account:
        return
    if _get(doc, "currency") != _account_currency(account):
        frappe.throw("Валюта терміналу має збігатися з валютою банківського рахунку")


def _check_terminal_id(doc):
    terminal_id = _get(doc, "terminal_id")
    if not terminal_id:
        return
    other = frappe.db.exists(
        DOCTYPE, {"acquirer": _get(doc, "acquirer"), "terminal_id": terminal_id, "name": ["!=", _get(doc, "name") or ""]}
    )
    if other:
        frappe.throw(f"Термінал з ідентифікатором {terminal_id} вже існує")


def _check_commission(doc):
    percents = [float(_get(doc, field, 0) or 0) for field in ("commission_percent", "commission_percent_debit", "commission_percent_credit")]
    if any(value < 0 or value > 100 for value in percents):
        frappe.throw("Комісія має бути в межах від 0 до 100")
    item = _get(doc, "commission_expense_item")
    if any(value > 0 for value in percents) and not item:
        frappe.throw("Вкажіть статтю витрат на комісію")
    if item:
        values = frappe.db.get_value("Income Expense Item", item, ["item_kind", "is_group"], as_dict=True)
        if values and (values.item_kind != "expense" or values.is_group):
            frappe.throw("Стаття комісії має бути статтею витрат")


def _check_retail_point(doc):
    point = _get(doc, "retail_point")
    if point and frappe.db.get_value("Business Unit", point, "unit_type") != "retail_store":
        frappe.throw("Вказана точка не є роздрібним магазином")


def _check_title_and_code(doc):
    title = (_get(doc, "title") or "").strip()
    if not title:
        frappe.throw("Не заповнено поле „Найменування“")
    if frappe.db.exists(
        DOCTYPE, {"organization": _get(doc, "organization"), "title": title, "name": ["!=", _get(doc, "name") or ""]}
    ):
        frappe.throw(f"Договір еквайрингу „{title}“ вже існує в організації")
    code = _get(doc, "code")
    if code and frappe.db.exists(DOCTYPE, {"code": code, "name": ["!=", _get(doc, "name") or ""]}):
        frappe.throw(f"Код {code} вже використовується")


@totals(DOCTYPE)
def check_choices(doc):
    """The server checks of the choices and of the save; they run at save only."""
    if getattr(doc, "_action", None) in (None, "cancel"):
        return
    _check_title_and_code(doc)
    _check_organization(doc)
    _check_acquirer(doc)
    _check_contract(doc)
    _check_bank_account(doc)
    _check_currency(doc)
    _check_terminal_id(doc)
    _check_commission(doc)
    _check_retail_point(doc)


def check_terminal_usable(name):
    """For the documents: an inactive terminal or one marked for deletion cannot be used."""
    values = frappe.db.get_value(DOCTYPE, name, ["title", "is_inactive", "deletion_mark"], as_dict=True)
    if values and (values.is_inactive or values.deletion_mark):
        frappe.throw(f"Договір еквайрингу „{values.title or name}“ не використовується")


def has_settlement_balance(name):
    """The balance of the settlements with the acquirer for the terminal is not zero."""
    rows = frappe.get_all(
        "Acquiring Settlements",
        filters={"acquiring_terminal": name},
        fields=["direction", "amount_currency"],
        ignore_permissions=True,
    )
    balance = sum(float(r.amount_currency or 0) * (1 if r.direction == "receipt" else -1) for r in rows)
    return abs(balance) > 1e-9


def check_deletable(doc):
    if _has_documents(doc) or has_settlement_balance(doc.name):
        frappe.throw("Термінал використовується, видалити не можна")
