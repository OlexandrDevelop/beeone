DESK = {
    "Sales": ["UOM", "VAT Rate", "Item Category"],
    "Purchases": ["UOM", "VAT Rate", "Item Category"],
    "Inventory": ["UOM", "Item Category"],
    "Номенклатура": ["Item", "Item UOM", "Item Variant", "Item Category"],
}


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
