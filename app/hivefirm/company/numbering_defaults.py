# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Initial numbering rules: default document prefixes (KOM-110, docs/компанія/константи.md)."""

import frappe

# (prefix, DocType). Prefixes of different document kinds may coincide (ЗМ, ПД, РЗ):
# a number is unique within the kind, so no cross-kind uniqueness check is made.
DEFAULT_PREFIXES = [
    ("ТД", "Customer Order"),
    ("ЗМ", "POS Shift"),
    ("ЗМ", "Month Closing"),
    ("СВ", "POS Cash Movement"),
    ("ЧП", "POS Return"),
    ("ЗР", "Retail Sales Report Doc"),
    ("Ч", "POS Receipt"),
    ("ЗД", "Task"),
    ("ПД", "Event"),
    ("ПД", "Payment Order"),
    ("РЗ", "Campaign Mailing"),
    ("РЗ", "Material Allocation"),
    ("РЗ", "Regulated Report"),
]


def _has_rule(ref_doctype):
    """A rule for the document kind in the empty scope (all organizations) exists."""
    for scope in frappe.get_all(
        "Numbering Setting", filters={"ref_doctype": ref_doctype}, pluck="scope", ignore_permissions=True
    ):
        if not scope:
            return True
    return False


def apply_default_prefixes():
    """Create a missing all-organizations rule per document kind; idempotent, never changes rules.

    A DocType that is not installed yet (subsystem absent) is skipped without error.
    """
    for prefix, ref_doctype in DEFAULT_PREFIXES:
        if not frappe.db.exists("DocType", ref_doctype):
            continue
        # Numbering Setting.validate accepts only kinds named by numbering rules.
        if frappe.db.get_value("DocType", ref_doctype, "autoname") != "numbering":
            continue
        if _has_rule(ref_doctype):
            continue
        frappe.get_doc({"doctype": "Numbering Setting", "ref_doctype": ref_doctype, "prefix": prefix}).insert(
            ignore_permissions=True
        )
