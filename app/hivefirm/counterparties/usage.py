# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Where a counterparty contract is used: documents (Link fields) and register dimensions (KNT-022)."""

import frappe

CONTRACT = "Counterparty Contract"
OWN_DOCTYPES = ("Counterparty", CONTRACT)
DIMENSION = "contract"


def _link_fields():
    """(doctype, fieldname) of every Link to the contract, except the counterparty and the contract itself."""
    rows = frappe.get_all(
        "DocField",
        filters={"fieldtype": "Link", "options": CONTRACT, "parenttype": "DocType"},
        fields=["parent", "fieldname"],
    )
    rows += frappe.get_all(
        "Custom Field", filters={"fieldtype": "Link", "options": CONTRACT}, fields=["dt as parent", "fieldname"]
    )
    seen = set()
    result = []
    for row in rows:
        key = (row.parent, row.fieldname)
        if row.parent in OWN_DOCTYPES or key in seen:
            continue
        seen.add(key)
        result.append(key)
    return result


def _register_doctypes():
    """Doctypes of the registers that have the `contract` dimension."""
    parents = frappe.get_all(
        "Register Field",
        filters={"parenttype": "Register", "fieldname": DIMENSION, "role": "Dimension"},
        pluck="parent",
    )
    return [frappe.db.get_value("Register", parent, "register_doctype") or parent for parent in parents]


def _rows(doctype, fieldname, contract, limit=None):
    if not frappe.db.table_exists(doctype) or not frappe.db.has_column(doctype, fieldname):
        return []
    return frappe.get_all(doctype, filters={fieldname: contract}, pluck="name", limit=limit, order_by="creation asc")


def contract_usage(contract, limit=None):
    """All records that refer to the contract, as a list of (doctype, name)."""
    found = []
    seen = set()
    sources = _link_fields() + [(doctype, DIMENSION) for doctype in _register_doctypes()]
    for doctype, fieldname in sources:
        for name in _rows(doctype, fieldname, contract, limit):
            if (doctype, name) not in seen:
                seen.add((doctype, name))
                found.append((doctype, name))
        if limit and len(found) >= limit:
            break
    return found


def has_documents(contract):
    """True when any document or register record refers to the contract."""
    return bool(contract_usage(contract, limit=1))


def has_settlement_movements(contract):
    """True when a register with the `contract` dimension has a movement of the contract (False if none exist)."""
    return any(_rows(doctype, DIMENSION, contract, limit=1) for doctype in _register_doctypes())


SEGMENT = "Counterparty Segment"


def segment_usage(segment, limit=None):
    """All records that refer to the segment (mailings, automatic discounts), as a list of (doctype, name).

    The sources are found by the metadata: every Link field to `Counterparty Segment`, including
    the child tables (the parent document is reported), except the segment itself.
    """
    rows = frappe.get_all(
        "DocField", filters={"fieldtype": "Link", "options": SEGMENT, "parenttype": "DocType"}, fields=["parent", "fieldname"]
    )
    rows += frappe.get_all(
        "Custom Field", filters={"fieldtype": "Link", "options": SEGMENT}, fields=["dt as parent", "fieldname"]
    )
    found = []
    seen = set()
    for row in rows:
        key = (row.parent, row.fieldname)
        if row.parent == SEGMENT or key in seen:
            continue
        seen.add(key)
        if not frappe.db.table_exists(row.parent) or not frappe.db.has_column(row.parent, row.fieldname):
            continue
        for name in frappe.get_all(row.parent, filters={row.fieldname: segment}, pluck="name", limit=limit, order_by="creation asc"):
            holder = row.parent
            if frappe.get_meta(row.parent).istable:
                parent = frappe.db.get_value(row.parent, name, ["parent", "parenttype"], as_dict=True)
                if not parent or not parent.parenttype:
                    continue
                holder, name = parent.parenttype, parent.parent
            if (holder, name) not in seen:
                seen.add((holder, name))
                found.append((holder, name))
        if limit and len(found) >= limit:
            break
    return found


PERSON = "Contact Person"


def person_usage(person, limit=None):
    """All records that refer to the contact person (documents, events, tasks), as a list of (doctype, name).

    The sources are found by the metadata: every Link field to `Contact Person`, including the
    child tables (the parent document is reported), except the contact person itself.
    """
    rows = frappe.get_all(
        "DocField", filters={"fieldtype": "Link", "options": PERSON, "parenttype": "DocType"}, fields=["parent", "fieldname"]
    )
    rows += frappe.get_all(
        "Custom Field", filters={"fieldtype": "Link", "options": PERSON}, fields=["dt as parent", "fieldname"]
    )
    found = []
    seen_fields = set()
    seen = set()
    for row in rows:
        key = (row.parent, row.fieldname)
        if row.parent == PERSON or key in seen_fields:
            continue
        seen_fields.add(key)
        if not frappe.db.table_exists(row.parent) or not frappe.db.has_column(row.parent, row.fieldname):
            continue
        is_table = frappe.get_meta(row.parent).istable
        for name in frappe.get_all(row.parent, filters={row.fieldname: person}, pluck="name", limit=limit, order_by="creation asc"):
            holder = row.parent
            if is_table:
                parent = frappe.db.get_value(row.parent, name, ["parent", "parenttype"], as_dict=True)
                if not parent or not parent.parenttype:
                    continue
                holder, name = parent.parenttype, parent.parent
            if (holder, name) not in seen:
                seen.add((holder, name))
                found.append((holder, name))
        if limit and len(found) >= limit:
            break
    return found


def person_has_documents(person):
    """True when any record refers to the contact person."""
    return bool(person_usage(person, limit=1))


COUNTERPARTY = "Counterparty"
COUNTERPARTY_DIMENSION = "counterparty"
# the group link, the segment composition and contact info are not a use of the counterparty (KNT-052)
COUNTERPARTY_SKIPPED = {(COUNTERPARTY, "parent_counterparty")}
COUNTERPARTY_SKIPPED_DOCTYPES = ("Counterparty Segment Member", "Contact Info")


def counterparty_usage(counterparty, limit=None):
    """All records that refer to the counterparty, as a list of (doctype, name).

    The sources are found by the metadata: every Link field to `Counterparty` (contracts, contact persons,
    documents; a child table reports its parent document), bank accounts owned by the counterparty and the
    `counterparty` dimension of the registers. The group link, the segment members and contact info do not count.
    """
    rows = frappe.get_all(
        "DocField",
        filters={"fieldtype": "Link", "options": COUNTERPARTY, "parenttype": "DocType"},
        fields=["parent", "fieldname"],
    )
    rows += frappe.get_all(
        "Custom Field", filters={"fieldtype": "Link", "options": COUNTERPARTY}, fields=["dt as parent", "fieldname"]
    )
    sources = [(row.parent, row.fieldname) for row in rows]
    sources += [(doctype, COUNTERPARTY_DIMENSION) for doctype in _dimension_doctypes(COUNTERPARTY_DIMENSION)]
    found = []
    seen = set()
    seen_fields = set()

    def add(holder, name):
        if (holder, name) not in seen and (holder, name) != (COUNTERPARTY, counterparty):
            seen.add((holder, name))
            found.append((holder, name))

    for doctype, fieldname in sources:
        key = (doctype, fieldname)
        if key in COUNTERPARTY_SKIPPED or doctype in COUNTERPARTY_SKIPPED_DOCTYPES or key in seen_fields:
            continue
        seen_fields.add(key)
        if not frappe.db.table_exists(doctype) or not frappe.db.has_column(doctype, fieldname):
            continue
        is_table = frappe.get_meta(doctype).istable
        for name in frappe.get_all(
            doctype, filters={fieldname: counterparty}, pluck="name", limit=limit, order_by="creation asc"
        ):
            if is_table:
                parent = frappe.db.get_value(doctype, name, ["parent", "parenttype"], as_dict=True)
                if not parent or not parent.parenttype:
                    continue
                add(parent.parenttype, parent.parent)
            else:
                add(doctype, name)
        if limit and len(found) >= limit:
            return found[:limit]
    for name in frappe.get_all(
        "Bank Account", filters={"owner_type": "counterparty", "owner": counterparty}, pluck="name", limit=limit
    ):
        add("Bank Account", name)
    return found[:limit] if limit else found


def _dimension_doctypes(dimension):
    parents = frappe.get_all(
        "Register Field",
        filters={"parenttype": "Register", "fieldname": dimension, "role": "Dimension"},
        pluck="parent",
    )
    return [frappe.db.get_value("Register", parent, "register_doctype") or parent for parent in parents]
