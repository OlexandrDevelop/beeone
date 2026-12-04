# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Manual Operation: behaviour of the header (FIN-470) and of the «Проводки» columns №, Рахунок Дт/Кт, Субконто Дт/Кт 1–3, Зміст (FIN-471).

Source: docs/фінанси/операція.md (Підсумки документа; Поведінка полів › Шапка; ТЧ Проводки › №, Рахунок Дт і Рахунок Кт, Субконто, Зміст).
Amounts, quantity, currency and the document total are FIN-472; the choice of accounts and subconto with the server checks is FIN-473;
the checks of the posting are FIN-474, FIN-475.
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Manual Operation"
TABLE = "entries"
MAX_SUBCONTO = 3
SIDES = ("debit", "credit")
DYNAMIC_TITLE = "Документ розрахунків"
COUNTERPARTY = "Counterparty"
CONTRACT = "Counterparty Contract"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _rows(doc):
    return list(_get(doc, TABLE) or [])


def _setting(key):
    from beeone_app.company.settings import get_setting

    return bool(int(get_setting(key) or 0))


# ---------------------------------------------------------------- header (FIN-470)


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def default_organization():
    """The user's organization, then the setting, then the only organization of the base."""
    from beeone_app.company.settings import get_setting

    organization = _user_default("organization") or get_setting("default_organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def fill_header_on_create(doc):
    """Current date and time, the main organization; content and comment empty, total 0."""
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "organization", default_organization())
    _set(doc, "content", None)
    _set(doc, "total_amount", 0)
    _set(doc, "comment", None)


@on_copy(DOCTYPE)
def fill_header_on_copy(doc, source):
    """New number and current date and time; content and comment stay as in the original."""
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())


def _organization_dependent(doctype):
    """A DocType of subconto that belongs to an organization: it has the field `organization`."""
    if not doctype:
        return False
    try:
        return bool(frappe.get_meta(doctype).has_field("organization"))
    except Exception:
        # bank accounts are owned through `owner_doctype` / `owner`
        return doctype == "Bank Account"


def _dependent_subconto(doc):
    """[(row, field)] of the filled subconto, Дт and Кт, whose type depends on the organization."""
    found = []
    for row in _rows(doc):
        for side in SIDES:
            for number in range(1, MAX_SUBCONTO + 1):
                if _get(row, f"subconto_{side}_{number}") and _organization_dependent(
                    _get(row, f"subconto_{side}_type_{number}")
                ):
                    found.append((row, f"subconto_{side}_{number}"))
    return found


@on_change(DOCTYPE, "organization")
def on_organization_change(doc, row=None):
    """With the confirmation the dependent subconto are cleared; a refusal leaves the organization as it was."""
    found = _dependent_subconto(doc)
    if not found:
        return
    confirm("Очистити субконто, що залежать від організації?", key="clear_organization_subconto")
    for found_row, field in found:
        _set(found_row, field, None)


@on_change(DOCTYPE, "content")
def on_content_change(doc, row=None):
    """The content goes to the rows whose «Зміст» is empty; filled ones are not touched."""
    for entry in _rows(doc):
        if not _get(entry, "entry_content"):
            _set(entry, "entry_content", _get(doc, "content"))


@on_change(DOCTYPE, "entries")
def on_entries_change(doc, row=None):
    _set(doc, "total_amount", _total_amount(doc))


def _period_locked(doc):
    """The day of the document is closed by a Period Lock of its organization (or a general one)."""
    day = frappe.utils.getdate(_get(doc, "posting_date") or frappe.utils.today())
    organization = _get(doc, "organization")
    filters = [["organization", "=", organization]] if organization else [["organization", "is", "not set"]]
    records = frappe.get_all("Period Lock", filters=filters, pluck="lock_date", ignore_permissions=True)
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date", ignore_permissions=True)
    return any(frappe.utils.getdate(d) >= day for d in records if d)


def read_only_fields(doc):
    """`name` and `total_amount` always; the date and time in a closed period."""
    fields = ["name", "total_amount"]
    if _period_locked(doc):
        fields += ["posting_date", "posting_time"]
    return fields


def visible_fields(doc):
    """`organization` is shown when `use_multiple_organizations` is on."""
    return {"organization"} if _setting("use_multiple_organizations") else set()


# ---------------------------------------------------------------- account definition


def account_subconto(account):
    """[(reference_doctype, is_dynamic)] of the account in the order of its «Субконто» table, at most three."""
    if not account:
        return []
    rows = frappe.get_all(
        "Management Account Subconto",
        filters={"parent": account, "parenttype": "Management Account"},
        fields=["reference_doctype", "is_dynamic"],
        order_by="idx asc",
        limit=MAX_SUBCONTO,
        ignore_permissions=True,
    )
    return [(r.reference_doctype, bool(r.is_dynamic)) for r in rows]


def _flags(account):
    if not account:
        return {"quantity_accounting": 0, "currency_accounting": 0}
    values = frappe.db.get_value(
        "Management Account", account, ["quantity_accounting", "currency_accounting"], as_dict=True
    )
    values = values or {}
    return {
        "quantity_accounting": int(values.get("quantity_accounting") or 0),
        "currency_accounting": int(values.get("currency_accounting") or 0),
    }


def _title(reference_doctype, is_dynamic):
    return DYNAMIC_TITLE if is_dynamic or not reference_doctype else reference_doctype


def side_visibility(account):
    """Description of one side: count, titles and DocTypes of the subconto, accounting flags."""
    kinds = account_subconto(account)
    flags = _flags(account)
    return {
        "count": len(kinds),
        "titles": [_title(doctype, dynamic) for doctype, dynamic in kinds],
        "types": [None if dynamic else doctype for doctype, dynamic in kinds],
        "dynamic": [dynamic for _doctype, dynamic in kinds],
        **flags,
    }


def visibility(row):
    """What the form shows for the row: subconto of each side, `quantity`, `currency`, `currency_amount`."""
    debit = side_visibility(_get(row, "debit_account"))
    credit = side_visibility(_get(row, "credit_account"))
    quantity = bool(debit["quantity_accounting"] or credit["quantity_accounting"])
    currency = bool(debit["currency_accounting"] or credit["currency_accounting"]) and _setting("use_multi_currency")
    return {
        "debit": debit,
        "credit": credit,
        "quantity": quantity,
        "currency": currency,
        "currency_amount": currency,
    }


def visible_row_fields(doc, row):
    """Set of the visible columns of the row."""
    info = visibility(row)
    shown = {"idx", "debit_account", "credit_account", "amount", "entry_content"}
    for side in SIDES:
        shown |= {f"subconto_{side}_{n}" for n in range(1, info[side]["count"] + 1)}
    if info["quantity"]:
        shown.add("quantity")
    if info["currency"]:
        shown |= {"currency", "currency_amount"}
    return shown


# ---------------------------------------------------------------- idx, new row


def renumber(doc):
    for number, row in enumerate(_rows(doc), start=1):
        _set(row, "idx", number)


def fill_new_row(doc, row):
    """A new row: the next `idx`, accounts of the previous row, empty subconto, amount 0, content of the header."""
    rows = _rows(doc)
    previous = None
    for candidate in rows:
        if candidate is row:
            break
        previous = candidate
    _set(row, "idx", rows.index(row) + 1)
    for side in SIDES:
        _set(row, f"{side}_account", _get(previous, f"{side}_account") if previous is not None else None)
        for number in range(1, MAX_SUBCONTO + 1):
            _set(row, f"subconto_{side}_{number}", None)
            _set(row, f"subconto_{side}_type_{number}", None)
    _set(row, "amount", 0)
    _set(row, "currency", _accounting_currency())
    _set(row, "currency_amount", 0)
    _set(row, "entry_content", _get(doc, "content"))
    for side in SIDES:
        _apply_types(row, side)


@on_create(DOCTYPE)
def fill_rows_on_create(doc):
    """Rows added together with a new document get the same defaults."""
    for row in _rows(doc):
        if not _get(row, "idx") or not _get(row, "entry_content"):
            if not _get(row, "debit_account") and not _get(row, "credit_account") and not _get(row, "amount"):
                fill_new_row(doc, row)


@on_change(DOCTYPE, "entries")
def on_row_added(doc, row=None):
    """A row without any value has just been added."""
    if row is None:
        renumber(doc)
        return
    untouched = not any(
        _get(row, key)
        for key in ("debit_account", "credit_account", "amount", "quantity", "currency_amount", "entry_content")
    )
    if untouched:
        fill_new_row(doc, row)
    renumber(doc)


@totals(DOCTYPE)
def renumber_totals(doc):
    renumber(doc)


# ---------------------------------------------------------------- accounts


def _apply_types(row, side):
    """The DocType of the value of each subconto from the definition of the account; none for a dynamic one."""
    kinds = account_subconto(_get(row, f"{side}_account"))
    for number in range(1, MAX_SUBCONTO + 1):
        kind = kinds[number - 1] if number <= len(kinds) else None
        doctype = kind[0] if kind and not kind[1] else None
        if kind is None or kind[1]:
            # a dynamic subconto keeps the pair chosen by the user; an extra one is cleared
            if kind is None:
                _set(row, f"subconto_{side}_{number}", None)
                _set(row, f"subconto_{side}_type_{number}", None)
            continue
        _set(row, f"subconto_{side}_type_{number}", doctype)


def _on_account_change(row, side):
    for number in range(1, MAX_SUBCONTO + 1):
        _set(row, f"subconto_{side}_{number}", None)
        _set(row, f"subconto_{side}_type_{number}", None)
    _apply_types(row, side)
    _set_visibility(row)


def _set_visibility(row):
    """The description returned to the form is kept in the row's flags as well as returned by `visibility`."""
    info = visibility(row)
    flags = getattr(row, "flags", None)
    if flags is not None:
        flags.visibility = info
    return info


@on_change(DOCTYPE, "entries.debit_account")
def on_debit_account_change(doc, row=None):
    if row is not None:
        _on_account_change(row, "debit")


@on_change(DOCTYPE, "entries.credit_account")
def on_credit_account_change(doc, row=None):
    if row is not None:
        _on_account_change(row, "credit")


# ---------------------------------------------------------------- subconto


def _counterparty_before(row, side, number):
    """The value of the «Контрагент» subconto that precedes the position `number`."""
    for n in range(number - 1, 0, -1):
        if _get(row, f"subconto_{side}_type_{n}") == COUNTERPARTY:
            return _get(row, f"subconto_{side}_{n}")
    return None


def _contract_matches(contract, counterparty):
    owner = frappe.db.get_value(CONTRACT, contract, "counterparty")
    return owner == counterparty


def _clear_dependent(row, side, changed):
    """Later subconto that stopped matching the changed one (a contract of another counterparty) are cleared."""
    for number in range(changed + 1, MAX_SUBCONTO + 1):
        value = _get(row, f"subconto_{side}_{number}")
        if value and _get(row, f"subconto_{side}_type_{number}") == CONTRACT:
            counterparty = _counterparty_before(row, side, number)
            if not counterparty or not _contract_matches(value, counterparty):
                _set(row, f"subconto_{side}_{number}", None)


def _on_subconto_change(row, side, number):
    if row is None:
        return
    _clear_dependent(row, side, number)


def _register_subconto():
    for side in SIDES:
        for number in range(1, MAX_SUBCONTO):
            def handler(doc, row=None, _side=side, _number=number):
                _on_subconto_change(row, _side, _number)

            on_change(DOCTYPE, f"entries.subconto_{side}_{number}")(handler)


_register_subconto()


def subconto_filters(row, side, number, saving=False):
    """Filter of the choice of subconto `number`: contracts of the counterparty of the preceding «Контрагент»."""
    if row is None:
        return {}
    doctype = _get(row, f"subconto_{side}_type_{number}")
    filters = {}
    if doctype and not saving:
        # elements of the catalogs only: no groups, nothing marked for deletion
        filters.update(_element_filters(doctype))
    if doctype == CONTRACT:
        counterparty = _counterparty_before(row, side, number)
        if counterparty:
            filters["counterparty"] = counterparty
    return filters


def _register_choices():
    for side in SIDES:
        for number in range(1, MAX_SUBCONTO + 1):
            def provider(doc, row=None, _side=side, _number=number):
                return subconto_filters(row, _side, _number, saving=_saving(doc))

            choice(DOCTYPE, f"entries.subconto_{side}_{number}")(provider)


_register_choices()


# ---------------------------------------------------------------- amount, quantity, currency (FIN-472)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _document_date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _row_flags(row):
    """(quantity, currency): whether any account of the row is a quantity / currency one."""
    debit = _flags(_get(row, "debit_account"))
    credit = _flags(_get(row, "credit_account"))
    return (
        bool(debit["quantity_accounting"] or credit["quantity_accounting"]),
        bool(debit["currency_accounting"] or credit["currency_accounting"]),
    )


def currency_amount_for(amount, currency, date):
    """amount / (rate / multiplicity) on the date, rounded to 0.01; None when the rate is not registered."""
    from frappe.utils import flt

    from beeone_app.company.currency_rates import get_rate

    if not currency:
        return 0
    if currency == _accounting_currency():
        return flt(amount, 2)
    found = get_rate(currency, date)
    if not found or not flt(found["rate"]):
        return None
    return round(flt(amount) / (flt(found["rate"]) / (int(found["multiplicity"] or 1) or 1)), 2)


def _recalculate_currency_amount(doc, row):
    """The foreign amount follows `amount` and `currency` only; a later change of the rate or the date keeps it."""
    if row is None:
        return
    if not _row_flags(row)[1]:
        return
    if not _get(row, "currency"):
        _set(row, "currency_amount", 0)
        return
    value = currency_amount_for(_get(row, "amount"), _get(row, "currency"), _document_date(doc))
    if value is not None:
        # a missing rate keeps the typed value; the message is FIN-474
        _set(row, "currency_amount", value)


def _total_amount(doc):
    from frappe.utils import flt

    return flt(sum(abs(flt(_get(row, "amount"))) for row in _rows(doc)), 2)


@on_change(DOCTYPE, "entries.amount")
def on_amount_change(doc, row=None):
    _set(doc, "total_amount", _total_amount(doc))
    _recalculate_currency_amount(doc, row)


@on_change(DOCTYPE, "entries.currency")
def on_currency_change(doc, row=None):
    _recalculate_currency_amount(doc, row)


@totals(DOCTYPE)
def amounts_totals(doc):
    """Before the save: total = Σ |amount|; `quantity`, `currency`, `currency_amount` only where the accounts allow."""
    _set(doc, "total_amount", _total_amount(doc))
    for row in _rows(doc):
        quantity, currency = _row_flags(row)
        if not quantity:
            _set(row, "quantity", 0)
        if not currency:
            _set(row, "currency", None)
            _set(row, "currency_amount", 0)


# ---------------------------------------------------------------- choice and server checks (FIN-473)
# At save the platform applies the filter of a @choice with the name of the value and cannot carry the messages of the
# document; so the filters answer «no restriction» while a document is being saved and `check_choices` throws them.


def _saving(doc):
    """True while Frappe saves the document (`_action` is set by Frappe only in save/submit)."""
    return bool(getattr(doc, "_action", None))


def _element_filters(doctype):
    """Filter that leaves the elements of a catalog: not groups, not marked for deletion."""
    try:
        meta = frappe.get_meta(doctype)
    except Exception:
        return {}
    filters = {}
    if meta.has_field("is_group"):
        filters["is_group"] = 0
    if meta.has_field("deletion_mark"):
        filters["deletion_mark"] = 0
    return filters


def _account_choice(fieldname):
    def provider(doc, row=None):
        return {} if _saving(doc) else {"is_group": 0, "deletion_mark": 0}

    choice(DOCTYPE, fieldname, allow_groups=True)(provider)


for _side in SIDES:
    _account_choice(f"entries.{_side}_account")


def _allowed_organizations():
    """The organizations the session user may use (access kind «Організації», User Permission); None when unrestricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    allowed = _allowed_organizations()
    return {} if _saving(doc) or allowed is None else {"name": ["in", allowed or [""]]}


def _check_account(account):
    if not account:
        return
    values = frappe.db.get_value("Management Account", account, ["is_group", "deletion_mark"], as_dict=True)
    if not values:
        return
    if values.is_group:
        frappe.throw("Груповий рахунок не проводиться")
    if values.deletion_mark:
        frappe.throw(f"Елемент „{account}“ позначено на видалення")


def _check_value(title, doctype, value, previous):
    """The value is an existing element of `doctype`: not a group, not marked for deletion (unless unchanged)."""
    if not frappe.db.exists(doctype, value):
        frappe.throw(f"Субконто „{title}“ має бути типу {doctype}")
    meta = frappe.get_meta(doctype)
    if meta.has_field("is_group") and frappe.db.get_value(doctype, value, "is_group"):
        frappe.throw(f"Не можна вибрати групу „{value}“")
    if (
        value != previous
        and meta.has_field("deletion_mark")
        and frappe.db.get_value(doctype, value, "deletion_mark")
    ):
        frappe.throw(f"Елемент „{value}“ позначено на видалення")


def _check_side(row, side, previous):
    kinds = account_subconto(_get(row, f"{side}_account"))
    for number in range(1, MAX_SUBCONTO + 1):
        value_field = f"subconto_{side}_{number}"
        type_field = f"subconto_{side}_type_{number}"
        if number > len(kinds):
            # not defined on the account: cleared by the server
            _set(row, value_field, None)
            _set(row, type_field, None)
            continue
        doctype, dynamic = kinds[number - 1]
        value = _get(row, value_field)
        given = _get(row, type_field)
        title = _(DYNAMIC_TITLE) if dynamic or not doctype else _(doctype)
        if not value:
            if not dynamic:
                _set(row, type_field, doctype)
            continue
        if dynamic:
            if not given or not frappe.db.exists("DocType", given):
                frappe.throw(f"Субконто „{title}“ має бути парою (DocType, значення)")
            expected = given
        else:
            if given and given != doctype:
                frappe.throw(f"Субконто „{title}“ має бути типу {doctype}")
            expected = doctype
            _set(row, type_field, doctype)
        _check_value(title, expected, value, previous.get(value_field))
        if expected == CONTRACT:
            counterparty = _counterparty_before(row, side, number)
            if counterparty and not _contract_matches(value, counterparty):
                frappe.throw("Субконто „Договір контрагента“ має бути типу Counterparty Contract контрагента")


def _previous_rows(doc):
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    return {_get(r, "name"): r for r in _rows(before)} if before else {}


@totals(DOCTYPE)
def check_choices(doc):
    """Server checks of the choice; they run at save only, not when the form recalculates the totals."""
    if getattr(doc, "_action", None) in (None, "cancel"):
        return
    allowed = _allowed_organizations()
    organization = _get(doc, "organization")
    if organization and allowed is not None and organization not in allowed:
        frappe.throw(f"Організація „{organization}“ недоступна")
    before = _previous_rows(doc)
    for row in _rows(doc):
        for side in SIDES:
            _check_account(_get(row, f"{side}_account"))
        old = before.get(_get(row, "name"))
        for side in SIDES:
            previous = {
                f"subconto_{side}_{n}": _get(old, f"subconto_{side}_{n}") for n in range(1, MAX_SUBCONTO + 1)
            } if old else {}
            _check_side(row, side, previous)
