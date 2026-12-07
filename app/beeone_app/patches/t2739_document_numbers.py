# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2739: «Номер» (`number`) of the existing documents, as in 1C (docs/компанія/нумерація.md).

- A document named by its number and year (from 1C or after T-2739: `УО000000004-26`, `УО000000004-26-2`, `6-25`) gets
  the number without the year and the service suffix.
- A document numbered by BeeOne before T-2739 (`НЗ-26-00000001`) gets a new number of the 1C format (prefix of the
  base + prefix of the organization + counter), in the order of its date.
- The old all-organizations rules with kind abbreviations (`ТД`, `ЗМ`, ...) created by default are removed: the number
  no longer contains the kind of the document."""

import re

import frappe

NATIVE = re.compile(r"^[^\d\-]+-\d{2,4}-\d+$")


def execute():
    from beeone_app.company.numbering_defaults import OLD_DEFAULT_PREFIXES
    from beeone_app.core.numbering import next_number, number_from_name

    for prefix, ref_doctype in OLD_DEFAULT_PREFIXES:
        for name in frappe.get_all("Numbering Setting", filters={"ref_doctype": ref_doctype, "prefix": prefix,
                "scope": ["in", ["", None]]}, pluck="name"):
            frappe.delete_doc("Numbering Setting", name, ignore_permissions=True, force=True)

    for doctype in frappe.get_all("DocType", filters={"autoname": "numbering", "istable": 0}, pluck="name"):
        meta = frappe.get_meta(doctype)
        if not meta.has_field("number") or not frappe.db.table_exists(doctype):
            continue
        order = "posting_date, creation" if meta.has_field("posting_date") else "creation"
        names = frappe.db.sql_list(f"select name from `tab{doctype}` where coalesce(number, '') = '' order by {order}")
        native = []
        for name in names:
            if NATIVE.match(name):
                native.append(name)
            else:
                frappe.db.sql(f"update `tab{doctype}` set number = %s where name = %s", (number_from_name(name), name))
        for name in native:
            doc = frappe.get_doc(doctype, name)
            frappe.db.sql(f"update `tab{doctype}` set number = %s where name = %s", (next_number(doc), name))
