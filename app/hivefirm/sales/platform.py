# Predefined elements cannot be deleted: the platform check runs before delete.
DOC_EVENTS = {
    "Customer Order State": {"on_trash": "frappe.beeone.catalog.on_before_delete"},
}

# A posted Customer Order and Sales Invoice for Payment are edited in place (П17); its changes are logged.
POSTED_EDITABLE = ["Customer Order", "Sales Invoice for Payment"]
CHANGE_LOG = ["Customer Order", "Sales Invoice for Payment"]

DESK = {
    "Продажі": ["Customer Order State", "Customer Order", "Sales Invoice for Payment"],
}

# The right «Зміна цін у документах продажу» is a role of its own (PRD-006).
SALES_PRICE_EDITOR_ROLE = "Sales Price Editor"


def ensure_sales_roles():
    """Create the role of the right to change prices in sales documents when it is missing."""
    import frappe

    if not frappe.db.exists("Role", SALES_PRICE_EDITOR_ROLE):
        frappe.get_doc(
            {"doctype": "Role", "role_name": SALES_PRICE_EDITOR_ROLE, "desk_access": 1}
        ).insert(ignore_permissions=True)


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
