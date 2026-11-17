import frappe

DESK = {
    "company": [
        "Currency",
        "Currency Rate",
        "Economic Activity",
        "Bank",
        {"doctype": "Organization", "subsection": "Організації, підрозділи, склади"},
        {"doctype": "Business Unit", "subsection": "Організації, підрозділи, склади"},
        {"doctype": "Bank Account", "subsection": "Каси, банківські рахунки, валюти"},
        {"doctype": "Cash Box", "subsection": "Каси, банківські рахунки, валюти"},
        {"doctype": "Responsible Person", "subsection": "Користувачі"},
        {"doctype": "User Default", "subsection": "Користувачі"},
        {"doctype": "Accounting Policy", "subsection": "Налаштування обліку"},
        {"doctype": "Numbering Setting", "subsection": "Налаштування обліку"},
        {"doctype": "Additional Attribute Kind", "subsection": "Налаштування обліку"},
        {"doctype": "Additional Attribute", "subsection": "Налаштування обліку"},
        {"doctype": "Opening Balance Entry", "subsection": "Введення початкових залишків"},
        {"doctype": "accounting-settings", "subsection": "Налаштування обліку", "label": "Налаштування обліку"},
    ],
}

EXTEND_CLASSES = {
    "Currency": "hivefirm.company.doctype.currency.Currency",
}

POSTED_EDITABLE = ["Opening Balance Entry"]

CHANGE_LOG = ["Organization", "HiveFirm Settings", "Bank Account", "Cash Box"]


def ensure_characteristic_chart():
    """Ensure Characteristic Chart record exists for Additional Attribute Kind."""
    try:
        from hivefirm.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart as _ensure,
        )

        _ensure()
    except Exception:
        pass


def ensure_numbering_setting():
    """Override the platform Numbering Setting metadata (KOM-017)."""
    from hivefirm.company.doctype.numbering_setting.numbering_setting import ensure_fields

    ensure_fields()
    ensure_business_unit_catalog()


def ensure_currency_rate_register():
    """Register Currency Rate as a periodic information register (KOM-009)."""
    from hivefirm.company.doctype.currency_rate.currency_rate import on_doctype_update

    on_doctype_update()


def ensure_business_unit_catalog():
    """Register the Business Unit catalog: groups, no owner hierarchy (KOM-006)."""
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Business Unit"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Business Unit")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if not catalog.has_groups or catalog.has_owner_hierarchy:
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=1 and has_owner_hierarchy=0"
            )
        return

    frappe.get_doc(
        {"doctype": "Catalog", "catalog_doctype": "Business Unit", "has_groups": 1, "has_owner_hierarchy": 0}
    ).insert(ignore_permissions=True)


after_migrate = ensure_characteristic_chart

try:
    ensure_characteristic_chart()
except Exception:
    pass


EXTEND_CLASSES["User"] = "hivefirm.company.user_ext.User"
