import beeone_app.products.doctype.serial_number.serial_number_form  # noqa: F401

DESK = {
    "sales": [
        "Item",
        "UOM",
        "VAT Rate",
        "Item Category",
    ],
    "purchases": [
        "Item",
        "UOM",
        "VAT Rate",
        "Item Category",
    ],
    "inventory": [
        "Item",
        "UOM",
        "Item Category",
        "Item UOM",
        "Item Variant",
        "Item Barcode",
        "Customs Code",
        "Item Bundle",
        "Item Catalog",
        {"doctype": "Item Bulk Edit", "subsection": "Сервісні обробки"},
        {"doctype": "Serial Number", "subsection": "Комірки і серійні номери", "functional_option": "use_serial_numbers"},
    ],
}


def mark_serial_numbers(doc, method=None):
    import frappe

    if doc.disabled and doc.has_value_changed("disabled"):
        for name in frappe.get_all("Serial Number", filters={"item": doc.name}, pluck="name"):
            frappe.db.set_value("Serial Number", name, "disabled", 1)


def delete_serial_numbers(doc, method=None):
    import frappe

    for name in frappe.get_all("Serial Number", filters={"item": doc.name}, pluck="name"):
        frappe.delete_doc("Serial Number", name, ignore_permissions=True)


DOC_EVENTS = {"Item": {
    "on_update": "beeone_app.products.platform.mark_serial_numbers",
}}


def ensure_uom_catalog():
    """Register the UOM predefined field without replacing existing metadata."""
    import frappe
    from frappe.beeone import catalog_meta

    matches = frappe.get_all(
        "Catalog", filters={"catalog_doctype": "UOM"}, pluck="name"
    )
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for UOM")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if catalog.has_groups or catalog.predefined_field not in (
            None,
            "",
            "predefined_id",
        ):
            raise RuntimeError("UOM Catalog has incompatible predefined configuration")
        if not catalog.predefined_field:
            catalog.predefined_field = "predefined_id"
            catalog.save(ignore_permissions=True)
    else:
        frappe.get_doc(
            {
                "doctype": "Catalog",
                "catalog_doctype": "UOM",
                "has_groups": 0,
                "predefined_field": "predefined_id",
            }
        ).insert(ignore_permissions=True)
    catalog_meta.clear_cache()

import beeone_app.products.doctype.item.item_form  # noqa: E402,F401  (NOM-022)

DOC_EVENTS["Item"]["before_validate"] = "beeone_app.products.doctype.item.item_form.check_returnable_packaging"

# ADM-02: change log for the nomenclature (docs/адміністрування/журнал-змін.md)
CHANGE_LOG = ["Item", "VAT Rate"]
