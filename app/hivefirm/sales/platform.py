# Predefined elements cannot be deleted: the platform check runs before delete.
DOC_EVENTS = {
    "Customer Order State": {"on_trash": "frappe.beeone.catalog.on_before_delete"},
}

DESK = {
    "Продажі": ["Customer Order State"],
}


def ensure_customer_order_state_catalog():
    """Ensure the Customer Order State catalog metadata is registered."""
    import frappe

    catalog_doctype = "Customer Order State"
    matches = frappe.get_all(
        "Catalog",
        filters={"catalog_doctype": catalog_doctype},
        pluck="name",
    )
    if len(matches) > 1:
        raise RuntimeError(f"Multiple Catalog records found for {catalog_doctype}")

    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if catalog.has_groups or catalog.predefined_field != "predefined_id":
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=0 and predefined_field='predefined_id'"
            )
        return

    frappe.get_doc(
        {
            "doctype": "Catalog",
            "catalog_doctype": catalog_doctype,
            "has_groups": 0,
            "predefined_field": "predefined_id",
        }
    ).insert(ignore_permissions=True)
