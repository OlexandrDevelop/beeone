DESK = {
    "sales": [
        "Counterparty",
        "Counterparty Access Group",
        "Counterparty Contract",
        "Contact Person",
        "Counterparty Segment",
    ],
    "purchases": [
        "Counterparty",
        "Counterparty Access Group",
        "Counterparty Contract",
        "Contact Person",
    ],
    "crm": [
        "Counterparty",
        "Counterparty Access Group",
        "Contact Person",
        "Counterparty Segment",
    ],
}

CHANGE_LOG: list[str] = ["Counterparty", "Counterparty Contract"]

DOC_EVENTS = {
    "Counterparty": {
        "before_validate": [
            "beeone_app.counterparties.doctype.counterparty.counterparty_form.clear_group_fields",
            "beeone_app.counterparties.doctype.counterparty.counterparty_form.check_main_bank_account",
            "beeone_app.counterparties.doctype.counterparty.counterparty_form.check_main_contract",
        ],
    },
    "Bank Account": {
        "after_insert": "beeone_app.counterparties.accounts.on_account_added",
    },
    "Counterparty Contract": {
        "before_validate": "beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract_form.fill_name_on_save",
    },
}


def ensure_counterparty_contract_catalog():
    """Register the counterparty-owned catalogs: Counterparty Contract and Contact Person."""
    _ensure_owned_catalog("Counterparty Contract")
    _ensure_owned_catalog("Contact Person")
    _ensure_flat_catalog("Counterparty Segment")
    _ensure_flat_catalog("Payment Terms")
    ensure_counterparty_catalog()


def _ensure_flat_catalog(catalog_doctype):
    """Register a flat catalog without groups and without an owner."""
    import frappe

    matches = frappe.get_all("Catalog", filters={"catalog_doctype": catalog_doctype}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError(f"Multiple Catalog records found for {catalog_doctype}")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if catalog.has_groups or catalog.has_owner_hierarchy:
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; expected "
                "has_groups=0, has_owner_hierarchy=0"
            )
        return

    frappe.get_doc(
        {
            "doctype": "Catalog",
            "catalog_doctype": catalog_doctype,
            "has_groups": 0,
            "has_owner_hierarchy": 0,
        }
    ).insert(ignore_permissions=True)


def _ensure_owned_catalog(catalog_doctype):
    """Register a flat catalog owned by a counterparty."""
    import frappe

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


for _desk_section in ("sales", "purchases", "crm"):
    DESK[_desk_section].append("Counterparty Dossier")


def ensure_counterparty_catalog():
    """Register the Counterparty catalog: groups, predefined elements by `predefined_id` (KNT-007)."""
    import frappe
    from frappe.beeone import catalog_meta

    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Counterparty"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Counterparty")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if (
            not catalog.has_groups
            or catalog.has_owner_hierarchy
            or catalog.predefined_field not in (None, "", "predefined_id")
        ):
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; expected "
                "has_groups=1, has_owner_hierarchy=0, predefined_field='predefined_id'"
            )
        if not catalog.predefined_field:
            catalog.predefined_field = "predefined_id"
            catalog.save(ignore_permissions=True)
    else:
        frappe.get_doc(
            {
                "doctype": "Catalog",
                "catalog_doctype": "Counterparty",
                "has_groups": 1,
                "has_owner_hierarchy": 0,
                "predefined_field": "predefined_id",
            }
        ).insert(ignore_permissions=True)
    catalog_meta.clear_cache()


# Visibility of counterparties by access groups (KNT-053).
PERMISSIONS = {
    "has_permission": {
        "Counterparty": "beeone_app.counterparties.permissions.has_permission_counterparty",
        "Counterparty Contract": "beeone_app.counterparties.permissions.has_permission_contract",
        "Contact Person": "beeone_app.counterparties.permissions.has_permission_contact_person",
        "Contact Info": "beeone_app.counterparties.permissions.has_permission_contact_info",
        "Counterparty Access Group": "beeone_app.counterparties.permissions.has_permission_access_group",
    },
    "permission_query_conditions": {
        "Counterparty": "beeone_app.counterparties.permissions.query_counterparty",
        "Counterparty Contract": "beeone_app.counterparties.permissions.query_contract",
        "Contact Person": "beeone_app.counterparties.permissions.query_contact_person",
        "Contact Info": "beeone_app.counterparties.permissions.query_contact_info",
        "Counterparty Access Group": "beeone_app.counterparties.permissions.query_access_group",
    },
}

DOC_EVENTS["Counterparty Segment"] = {
    "onload": "beeone_app.counterparties.permissions.segment_members_onload",
    "before_validate": "beeone_app.counterparties.permissions.segment_members_before_validate",
}

BASIS = [
    dict(
        source="Lead",
        target="Counterparty",
        method="beeone_app.counterparties.leads.counterparty_from_lead",
    )
]

# KNT-047: the composition of dynamic segments is refreshed once a day; the schedule is a scheduled-job setting
SCHEDULED_JOBS = [
    {"cron": "0 3 * * *", "method": "beeone_app.counterparties.segments.refresh_all_dynamic"},
]

# Create a segment from the selection of the counterparty list (KNT-048).
BASIS += [
    {
        "source": "Counterparty",
        "target": "Counterparty Segment",
        "label": label,
        "method": "beeone_app.counterparties.segments.segment_from_filters",
        "args": args,
        "submitted": False,
    }
    for label, args in (
        ("Зберегти відбір як сегмент", {"filters": "{filters}", "kind": "dynamic"}),
        ("Зберегти відбір як статичний сегмент", {"filters": "{filters}", "kind": "static"}),
    )
]
