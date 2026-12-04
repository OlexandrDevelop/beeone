# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Row-level visibility of counterparties by access groups (KNT-053).

Source of truth: docs/контрагенти/групи-доступу-контрагентів.md ("Призначення", "Відкриті питання"),
docs/контрагенти/контрагенти.md ("Права › RLS"). A user with a User Permission on a Counterparty Access
Group sees the counterparties of the allowed groups and the counterparties without a group ("strict"
User Permissions are not enabled). Contracts, contact persons, contact info and segment members follow
the counterparty. "Керівник" and "Адміністратор" without a User Permission see everything.
"""

import frappe

from beeone_app.counterparties.access import (
    GROUP_DOCTYPE,
    allowed_access_groups,
    is_counterparty_visible,
    visible_counterparties_condition,
)

OWNED = ("Counterparty Contract", "Contact Person")
CONTACT_OWNERS = ("counterparty", "contact_person")


def _table(doctype):
    return f"`tab{doctype}`"


def _visible_counterparties(user):
    """Sub-select of the visible counterparty names; None when the user is not restricted."""
    condition = visible_counterparties_condition(user)
    if condition is None:
        return None
    return f"(SELECT name FROM `tabCounterparty` WHERE {condition})"


def _query_counterparty(user=None):
    return visible_counterparties_condition(user, column=f"{_table('Counterparty')}.access_group") or ""


def _query_owned(doctype):
    def query(user=None):
        visible = _visible_counterparties(user)
        if visible is None:
            return ""
        column = f"{_table(doctype)}.counterparty"
        return f"(coalesce({column}, '') = '' or {column} IN {visible})"

    return query


def _query_contact_info(user=None):
    visible = _visible_counterparties(user)
    if visible is None:
        return ""
    table = _table("Contact Info")
    return (
        f"({table}.owner_type NOT IN ('counterparty', 'contact_person')"
        f" or ({table}.owner_type = 'counterparty' and {table}.owner IN {visible})"
        f" or ({table}.owner_type = 'contact_person' and {table}.owner IN"
        f" (SELECT name FROM `tabContact Person` WHERE coalesce(counterparty, '') = ''"
        f" or counterparty IN {visible})))"
    )


def _query_access_group(user=None):
    allowed = allowed_access_groups(user)
    if allowed is None:
        return ""
    values = ", ".join(frappe.db.escape(group, percent=False) for group in allowed) or "''"
    return f"{_table(GROUP_DOCTYPE)}.name IN ({values})"


def _get(doc, fieldname):
    if isinstance(doc, str):
        return doc
    return doc.get(fieldname) if hasattr(doc, "get") else getattr(doc, fieldname, None)


def _has_counterparty(doctype, fieldname="counterparty"):
    def check(doc, ptype=None, user=None, **kwargs):
        if not doc:
            return True
        if isinstance(doc, str):
            doc = frappe.db.get_value(doctype, doc, fieldname)
            return is_counterparty_visible(doc, user)
        return is_counterparty_visible(_get(doc, fieldname), user)

    return check


def has_permission_counterparty(doc, ptype=None, user=None, **kwargs):
    if not doc:
        return True
    if isinstance(doc, str):
        return _group_allowed(frappe.db.get_value("Counterparty", doc, "access_group"), user)
    return _group_allowed(_get(doc, "access_group"), user)


def _group_allowed(group, user):
    if not group:
        return True
    allowed = allowed_access_groups(user)
    return allowed is None or group in allowed


def has_permission_contact_info(doc, ptype=None, user=None, **kwargs):
    if not doc or isinstance(doc, str) and not frappe.db.exists("Contact Info", doc):
        return True
    if isinstance(doc, str):
        doc = frappe.db.get_value("Contact Info", doc, ["owner_type", "owner"], as_dict=True)
    owner_type, owner = _get(doc, "owner_type"), _get(doc, "owner")
    if owner_type == "counterparty":
        return is_counterparty_visible(owner, user)
    if owner_type == "contact_person" and owner and frappe.db.exists("Contact Person", owner):
        return is_counterparty_visible(frappe.db.get_value("Contact Person", owner, "counterparty"), user)
    return True


def has_permission_access_group(doc, ptype=None, user=None, **kwargs):
    name = doc if isinstance(doc, str) else _get(doc, "name")
    return _group_allowed(name, user)


def segment_members_onload(doc, method=None):
    """The members of a segment shown to a restricted user: without the invisible counterparties."""
    doc.set("members", _visible_members(doc.get("members") or []))


def _visible_members(rows, user=None):
    return [row for row in rows if is_counterparty_visible(row.get("counterparty"), user)]


def segment_members_before_validate(doc, method=None):
    """A restricted user does not see some members, so saving must not drop them: they are put back."""
    if visible_counterparties_condition() is None or doc.is_new():
        return
    stored = frappe.get_all(
        "Counterparty Segment Member",
        filters={"parent": doc.name, "parenttype": doc.doctype},
        fields=["counterparty", "added_on"],
        order_by="idx",
    )
    shown = {row.get("counterparty") for row in doc.get("members") or []}
    for row in stored:
        if row.counterparty not in shown and not is_counterparty_visible(row.counterparty):
            doc.append("members", {"counterparty": row.counterparty, "added_on": row.added_on})


def segment_members(segment, user=None):
    """Members of the segment visible to the user (the composition of a segment for a restricted user)."""
    rows = frappe.get_all(
        "Counterparty Segment Member",
        filters={"parent": segment, "parenttype": "Counterparty Segment"},
        fields=["counterparty", "added_on", "idx"],
        order_by="idx",
    )
    return [row for row in rows if is_counterparty_visible(row.counterparty, user)]


query_counterparty = _query_counterparty
query_contract = _query_owned("Counterparty Contract")
query_contact_person = _query_owned("Contact Person")
query_contact_info = _query_contact_info
query_access_group = _query_access_group
has_permission_contract = _has_counterparty("Counterparty Contract")
has_permission_contact_person = _has_counterparty("Contact Person")
