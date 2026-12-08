# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The print forms of the invoice for payment get the names of their folders (T-2776).
Source of truth: docs/продажі/рахунок-на-оплату.md («Друковані форми»).

Frappe takes the template of a standard print form from `<module>/print_format/<scrub(name)>/<scrub(name)>.html`.
The forms «Invoice for Payment», «Commercial Offer» and «Proforma Invoice» of Sales Invoice for Payment lay in the
folders `sales_invoice_for_payment_form`, `sales_invoice_commercial_offer`, `sales_invoice_proforma`, so the first two
printed the templates of Customer Order (`invoice_for_payment`, `commercial_offer`) and the third had no template.
The names now match their folders. A pre-model-sync guard rejects conflicting site-specific destinations before sync
can overwrite them. After sync, the patch replaces only pristine synced placeholders with the old records, preserving
their customizations and disabled state. Frappe rename updates Link references (including default and batch Print Form
Settings) and Property Setter default_print_format. References already using the new name stay valid. Standard forms
cannot be removed through delete_doc (print_format_ext.check_trash), so only the checked placeholder is deleted directly.
A site without old invoice forms (including a second run) is unchanged.
"""

import frappe
from frappe.utils import cint, flt

INVOICE = "Sales Invoice for Payment"
RENAMED = {
    "Invoice for Payment": "sales_invoice_for_payment_form",
    "Commercial Offer": "sales_invoice_commercial_offer",
    "Proforma Invoice": "sales_invoice_proforma",
}


def _old_form(name) -> bool:
    """Only invoice forms are migrated; same-named forms of other documents are kept."""
    return frappe.db.get_value("Print Format", name, "doc_type") == INVOICE


def _check_destination(new):
    """Only a pristine synced destination may be replaced; never discard a site's custom form."""
    if not frappe.db.exists("Print Format", new):
        return
    current = frappe.get_doc("Print Format", new)
    path = frappe.get_app_path("beeone_app", "sales", "print_format", new, f"{new}.json")
    # import_file creates a document from JSON with in_import=True (no new_doc defaults).
    expected = frappe.get_doc(frappe.parse_json(frappe.read_file(path))).get_valid_dict()
    for field in current.meta.fields:
        if field.fieldname == "preview_image" or field.fieldtype in frappe.model.no_value_fields:
            continue
        actual, wanted = current.get(field.fieldname), expected.get(field.fieldname)
        if field.fieldtype in ("Check", "Int"):
            actual, wanted = cint(actual), cint(wanted)
        elif field.fieldtype in ("Float", "Currency", "Percent"):
            actual, wanted = flt(actual), flt(wanted)
        else:
            actual, wanted = actual or "", wanted or ""
        if actual != wanted:
            frappe.throw(
                frappe._(
                    "T-2776: Print Format {0} has site-specific values ({1}); resolve the name conflict before retrying migration. No forms were changed."
                ).format(new, field.fieldname)
            )


def rename_form(old: str, new: str) -> bool:
    """Moves the old form and every link to it to the new name; False when there is no old form."""
    if not _old_form(old):
        return False
    _check_destination(new)
    frappe.db.delete("Print Format", {"name": new, "doc_type": INVOICE, "standard": "Yes"})
    # Print Format.after_rename moves the Property Setter default_print_format of the document type to the new name
    frappe.rename_doc("Print Format", old, new, force=True, show_alert=False, rebuild_search=False)
    return True


def preflight():
    # Also registered before model sync: sync itself could overwrite a colliding site's form.
    for old, new in RENAMED.items():
        if _old_form(old):
            _check_destination(new)


def execute():
    preflight()
    for old, new in RENAMED.items():
        rename_form(old, new)
    frappe.clear_cache(doctype=INVOICE)
