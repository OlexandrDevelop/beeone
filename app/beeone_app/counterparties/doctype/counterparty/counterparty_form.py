# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
Form behavior of the Counterparty kind and codes (KNT-010), flags (KNT-011, FND-004) and groups (KNT-009).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Шапка".
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.counterparties.access import allowed_access_groups, can_change_access_group

LEGAL_ENTITY = "legal_entity"
RETAIL_CUSTOMER = "retail_customer"
KIND_CODE_LABELS = {LEGAL_ENTITY: "Код ЄДРПОУ"}
OTHER_KIND_CODE_LABEL = "РНОКПП"
EDRPOU_MAX_LENGTH = {LEGAL_ENTITY: 8}
OTHER_KIND_MAX_LENGTH = 10

FLAGS = ("is_customer", "is_supplier", "is_other_party")
_NO_DEFAULT_LISTS = ("segment", "group")

GROUP_FIELDS = ("code", "counterparty_name", "parent_counterparty", "comment", "deletion_mark")
_GROUP_CLEARED = {
    "full_name": "",
    "counterparty_kind": None,
    "edrpou": "",
    "itn": "",
    "is_customer": 0,
    "is_supplier": 0,
    "is_other_party": 0,
    "is_consignor": 0,
    "is_commission_agent": 0,
    "branch_code": "",
    "access_group": None,
    "responsible": None,
    "lead_source": None,
    "main_bank_account": None,
    "main_contract": None,
}


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _list_context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    context = (flags or {}).get("create_context") or {}
    return context.get("list")


@on_create("Counterparty")
def on_create_counterparty(doc):
    """Flags by the list the element is created from; no dependency between flags."""
    list_name = _list_context(doc)
    # The code is assigned on the first write; the name may hold the quick-create text and is kept
    _set(doc, "code", "")
    _set(doc, "full_name", "")
    _set(doc, "comment", "")
    values = {"is_customer": 0, "is_supplier": 0, "is_other_party": 0}
    if list_name == "suppliers":
        values["is_supplier"] = 1
    elif list_name not in _NO_DEFAULT_LISTS:
        values["is_customer"] = 1
    for field, value in values.items():
        _set(doc, field, value)
    _set(doc, "is_consignor", 0)
    _set(doc, "is_commission_agent", 0)
    _set(doc, "branch_code", "")
    _set(doc, "counterparty_kind", LEGAL_ENTITY)
    _set(doc, "edrpou", "")
    _set(doc, "itn", "")
    # A group is created only by the "Create group" command, which passes is_group=1.
    _set(doc, "is_group", 1 if int(_get(doc, "is_group", 0) or 0) else 0)
    context = (_get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)) or {}
    _set(doc, "parent_counterparty", (context.get("create_context") or {}).get("parent") or None)
    _set(doc, "access_group", _default_access_group(context.get("create_context") or {}))
    # KNT-015: the employee of the current user; the source is empty (basis: KNT-051 fills both)
    _set(doc, "responsible", _user_employee())
    _set(doc, "lead_source", None)
    _set(doc, "main_bank_account", None)
    _set(doc, "main_contract", None)


def _user_employee():
    """The working employee linked to the current user, if any."""
    return frappe.db.get_value(
        "Employee", {"user": frappe.session.user, "deletion_mark": 0, "state": ["!=", "dismissed"]}, "name"
    )


def _default_access_group(context):
    """The group of the list the element is created from; else the only group the user is limited to."""
    if context.get("access_group"):
        return context["access_group"]
    allowed = allowed_access_groups()
    return allowed[0] if allowed and len(allowed) == 1 else None


@on_copy("Counterparty")
def on_copy_counterparty(doc, source):
    """Flags are copied from the source; the branch code is not."""
    _set(doc, "code", "")
    for field in ("counterparty_name", "full_name", "comment"):
        _set(doc, field, _get(source, field, ""))
    for field in FLAGS + ("is_consignor", "is_commission_agent"):
        _set(doc, field, int(_get(source, field, 0) or 0))
    _set(doc, "branch_code", "")
    # The kind is copied; the codes are not, so that a copy does not create a duplicate
    _set(doc, "counterparty_kind", _get(source, "counterparty_kind") or LEGAL_ENTITY)
    _set(doc, "edrpou", "")
    _set(doc, "itn", "")
    _set(doc, "is_group", int(_get(source, "is_group", 0) or 0))
    _set(doc, "parent_counterparty", _get(source, "parent_counterparty") or None)
    _set(doc, "access_group", _get(source, "access_group") or None)
    _set(doc, "responsible", _get(source, "responsible") or None)
    _set(doc, "lead_source", None)
    _set(doc, "main_bank_account", None)
    _set(doc, "main_contract", None)
    # the contact persons and the bank accounts belong to the source: they are not copied
    _set(doc, "contact_rows", [])
    _set(doc, "account_rows", [])
    # KNT-038: all rows of the source are copied; the main values are recomputed on save
    if not int(_get(source, "is_group", 0) or 0):
        rows = _copy_rows(_get(source, "name"))
        if isinstance(doc, dict):
            doc["contact_info"] = rows
        else:
            doc.contact_info = rows  # plain attribute: Document.set would turn a list into child rows


def _copy_rows(source_name):
    if not source_name:
        return []
    from beeone_app.counterparties.contact_info import ROW_FIELDS, get_contact_info

    return [{f: row.get(f) for f in ROW_FIELDS} for row in get_contact_info("counterparty", source_name)]


def _subgroups(name) -> set:
    """Names of all groups below the given one, at any depth."""
    found, level = set(), [name]
    while level:
        level = [
            child
            for child in frappe.get_all("Counterparty", filters={"parent_counterparty": ["in", level]}, pluck="name")
            if child not in found
        ]
        found.update(level)
    return found


@choice("Counterparty", "parent_counterparty", message="„{значення}“ не є групою контрагентів")
def parent_counterparty_choice(doc, row=None):
    """Only live groups; a group being edited excludes itself and its subgroups."""
    filters = {"is_group": 1, "deletion_mark": 0}
    name = _get(doc, "name")
    if name and frappe.db.exists("Counterparty", name):
        filters["name"] = ["not in", [name, *_subgroups(name)]]
    return filters


@choice("Counterparty", "access_group")
def access_group_choice(doc, row=None):
    """Live access groups allowed to the user."""
    filters = {"deletion_mark": 0}
    allowed = allowed_access_groups()
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


def _stored_responsible(doc):
    name = _get(doc, "name")
    if name and frappe.db.exists("Counterparty", name):
        return frappe.db.get_value("Counterparty", name, "responsible")
    return None


def is_dismissed(employee) -> bool:
    """The employee has a dismissal date before today."""
    date = frappe.db.get_value("Employee", employee, "dismissal_date")
    return bool(date) and frappe.utils.getdate(date) < frappe.utils.getdate()


@choice("Counterparty", "responsible")
def responsible_choice(doc, row=None):
    """Live employees not dismissed by today; the stored value stays valid so old cards still save."""
    today = frappe.utils.getdate()
    rows = frappe.get_all("Employee", filters={"deletion_mark": 0}, fields=["name", "dismissal_date"])
    names = [r.name for r in rows if not (r.dismissal_date and frappe.utils.getdate(r.dismissal_date) < today)]
    stored = _stored_responsible(doc)
    if stored and stored not in names:
        names.append(stored)
    return {"name": ["in", names or [""]]}


@choice("Counterparty", "lead_source")
def lead_source_choice(doc, row=None):
    """Lead sources not marked for deletion."""
    return {"deletion_mark": 0}


@choice("Counterparty", "main_bank_account")
def main_bank_account_choice(doc, row=None):
    """Live bank accounts owned by this counterparty."""
    return {"owner_type": "counterparty", "owner": _get(doc, "name") or "", "deletion_mark": 0}


@choice("Counterparty", "main_contract")
def main_contract_choice(doc, row=None):
    """Live contracts owned by this counterparty; an unsaved counterparty has none to choose."""
    return {"counterparty": _get(doc, "name") or "", "deletion_mark": 0}


def check_main_contract(doc, method=None):
    """Server check: the main contract belongs to this counterparty (runs before the generic choice check)."""
    contract = _get(doc, "main_contract")
    if not contract:
        return
    row = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "contract_name"], as_dict=True)
    if row and row.counterparty == _get(doc, "name"):
        return
    label = (row.contract_name if row else None) or contract
    frappe.throw(
        f"Договір „{label}“ не належить контрагенту „{_get(doc, 'counterparty_name') or _get(doc, 'name')}“"
    )


def check_main_bank_account(doc, method=None):
    """Server check: the main bank account belongs to this counterparty (runs before the generic choice check)."""
    account = _get(doc, "main_bank_account")
    if not account:
        return
    row = frappe.db.get_value("Bank Account", account, ["owner_type", "owner", "title"], as_dict=True)
    if row and row.owner_type == "counterparty" and row.owner == _get(doc, "name"):
        return
    label = (row.title if row else None) or account
    frappe.throw(
        f"Банківський рахунок „{label}“ не належить контрагенту „{_get(doc, 'counterparty_name') or _get(doc, 'name')}“"
    )


MESSAGE_LOSE_ACCESS = "Після зміни ви не матимете доступу до контрагента. Продовжити?"


@on_change("Counterparty", "access_group")
def on_change_access_group(doc, row=None):
    """A restricted user who moves the counterparty to a group not allowed to them loses access to it."""
    group = _get(doc, "access_group")
    allowed = allowed_access_groups()
    if group and allowed is not None and group not in allowed:
        confirm(MESSAGE_LOSE_ACCESS)


def clear_group_fields(doc, method=None):
    """Server side of the group form: everything but the group fields is emptied on write."""
    if not int(_get(doc, "is_group", 0) or 0):
        return
    for field, value in _GROUP_CLEARED.items():
        _set(doc, field, value)


def visible_fields(doc) -> set:
    """Flag fields shown on the form; groups show none of them.

    For a group only the group fields are shown (GROUP_FIELDS); an element
    shows its flag fields here and the rest of its fields always.
    """
    if int(_get(doc, "is_group", 0) or 0):
        return set(GROUP_FIELDS)
    from beeone_app.company.settings import is_enabled

    visible = set(FLAGS)
    if is_enabled("use_commission_in"):
        visible.add("is_consignor")
    if is_enabled("use_commission_out"):
        visible.add("is_commission_agent")
    if is_enabled("use_vat_accounting") and (_get(doc, "itn") or "").strip():
        visible.add("branch_code")
    visible |= {"counterparty_kind", "edrpou", "itn"}
    if can_change_access_group():
        visible.add("access_group")
    if is_enabled("use_contracts"):
        visible.add("main_contract")
    visible.add("main_bank_account")
    visible.add("responsible")
    if is_enabled("use_crm"):
        visible.add("lead_source")
    return visible


def read_only_fields(doc) -> set:
    """The codes of the predefined "Retail customer" cannot be edited."""
    fields = set()
    if _is_retail_customer(doc):
        fields |= {"edrpou", "itn"}
    # Without the right the group is read-only; a new counterparty takes it from the creation context
    if not int(_get(doc, "is_group", 0) or 0) and _is_saved(doc) and not can_change_access_group():
        fields.add("access_group")
    return fields


def _is_saved(doc) -> bool:
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists("Counterparty", name))


def _is_retail_customer(doc) -> bool:
    return _get(doc, "predefined_id") == RETAIL_CUSTOMER


def edrpou_label(doc) -> str:
    """Label of the `edrpou` field by the counterparty kind."""
    kind = _get(doc, "counterparty_kind") or LEGAL_ENTITY
    return KIND_CODE_LABELS.get(kind, OTHER_KIND_CODE_LABEL)


def edrpou_max_length(doc) -> int:
    """Input filter of `edrpou`: 8 digits for a legal entity, 10 for the rest."""
    kind = _get(doc, "counterparty_kind") or LEGAL_ENTITY
    return EDRPOU_MAX_LENGTH.get(kind, OTHER_KIND_MAX_LENGTH)


def _is_valid(validator, code) -> bool:
    """Run a throwing localization validator without leaving its message in the log."""
    log = list(getattr(frappe.local, "message_log", None) or [])
    try:
        validator(code)
        return True
    except Exception:
        return False
    finally:
        frappe.local.message_log = log


def check_codes(doc) -> list:
    """Messages about `edrpou` and `itn` that do not fit the kind; empty values are not checked.

    Values are never cleared. The server-side checks and duplicate warnings are KNT-013.
    """
    from beeone_app.core.localization import validate_edrpou, validate_rnokpp

    messages = []
    kind = _get(doc, "counterparty_kind") or LEGAL_ENTITY
    code = str(_get(doc, "edrpou") or "").strip()
    if code:
        validator = validate_edrpou if kind == LEGAL_ENTITY else validate_rnokpp
        if not _is_valid(validator, code):
            messages.append(f"{edrpou_label(doc)} „{code}“ некоректний")
    itn = str(_get(doc, "itn") or "").strip()
    if itn and not (itn.isdigit() and len(itn) in (10, 12)):
        messages.append(f"ІПН „{itn}“ некоректний")
    return messages


def _report_codes(doc):
    for message in check_codes(doc):
        frappe.msgprint(message, indicator="orange")


@on_change("Counterparty", "counterparty_name")
def on_change_counterparty_name(doc, row=None):
    """Edge spaces are trimmed; full_name follows the name while it is empty or equal to the old name.

    Bank accounts and contracts are not touched. The old name is the stored one.
    """
    name = _get(doc, "counterparty_name")
    if isinstance(name, str):
        name = name.strip()
        _set(doc, "counterparty_name", name)
    if int(_get(doc, "is_group", 0) or 0):
        return
    old = ""
    doc_name = _get(doc, "name")
    if doc_name and frappe.db.exists("Counterparty", doc_name):
        old = frappe.db.get_value("Counterparty", doc_name, "counterparty_name") or ""
    full_name = (_get(doc, "full_name") or "").strip()
    if not full_name or full_name == old.strip():
        _set(doc, "full_name", name)


@on_change("Counterparty", "counterparty_kind")
def on_change_counterparty_kind(doc, row=None):
    """The label follows the kind (edrpou_label); the codes are rechecked, never cleared; full_name stays."""
    _report_codes(doc)


@on_change("Counterparty", "edrpou")
def on_change_edrpou(doc, row=None):
    """edrpou of the predefined retail customer is read-only: the stored value is put back."""
    name = _get(doc, "name")
    if name and frappe.db.exists("Counterparty", name):
        stored = frappe.db.get_value("Counterparty", name, ["predefined_id", "edrpou"], as_dict=True)
        if stored.predefined_id:
            _set(doc, "edrpou", stored.edrpou)
            return
    _report_codes(doc)


@on_change("Counterparty", "itn")
def on_change_itn(doc, row=None):
    _report_codes(doc)


def is_vat_payer(counterparty) -> bool:
    """A VAT payer has an ITN; there is no separate flag. Accepts a name or a document."""
    if isinstance(counterparty, str):
        itn = frappe.db.get_value("Counterparty", counterparty, "itn")
    else:
        itn = _get(counterparty, "itn")
    return bool((itn or "").strip())


def invoice_number_suffix(counterparty_name) -> str:
    """"/" + branch_code of the counterparty, or "" when the code is empty."""
    code = frappe.db.get_value("Counterparty", counterparty_name, "branch_code") or ""
    code = code.strip()
    return f"/{code}" if code else ""
