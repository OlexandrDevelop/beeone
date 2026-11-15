DESK = {
    "Sales": ["Counterparty", "Counterparty Access Group", "Counterparty Contract"],
    "Purchases": ["Counterparty", "Counterparty Access Group", "Counterparty Contract"],
    "CRM": ["Counterparty", "Counterparty Access Group"],
}

CHANGE_LOG: list[str] = ["Counterparty", "Counterparty Contract"]


def ensure_counterparty_contract_catalog():
    """Register the Counterparty Contract catalog: flat, owned by a counterparty."""
    import frappe

    catalog_doctype = "Counterparty Contract"
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": catalog_doctype}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError(f"Multiple Catalog records found for {catalog_doctype}")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if (
            catalog.has_groups
            or not catalog.has_owner_hierarchy
            or catalog.owner_hierarchy_field != "counterparty"
        ):
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; expected "
                "has_groups=0, has_owner_hierarchy=1, owner_hierarchy_field='counterparty'"
            )
        return

    frappe.get_doc(
        {
            "doctype": "Catalog",
            "catalog_doctype": catalog_doctype,
            "has_groups": 0,
            "has_owner_hierarchy": 1,
            "owner_hierarchy_field": "counterparty",
        }
    ).insert(ignore_permissions=True)
