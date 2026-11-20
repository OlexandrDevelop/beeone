# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the assets subsystem."""

import frappe

import hivefirm.assets.doctype.fixed_asset.fixed_asset  # noqa: F401  (registers the parent_asset choice)

DESK = {
    "assets": [
        {"doctype": "Fixed Asset", "subsection": "Необоротні активи", "functional_option": "use_fixed_assets"},
        {"doctype": "Asset Balance", "subsection": "Необоротні активи", "column": "reps", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear In Use", "subsection": "Спецодяг", "column": "reps", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear Issue", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"},
        {"doctype": "Asset Depreciation Params", "subsection": "Амортизація", "functional_option": "use_fixed_assets"},
        {"doctype": "Lease Agreement", "subsection": "Оренда", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear Monthly Writeoff", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"},
    ],
}


def ensure_fixed_asset_catalog():
    """Register the Fixed Asset catalog: groups, no owner hierarchy (MAI-002)."""
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Fixed Asset"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Fixed Asset")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if not catalog.has_groups or catalog.has_owner_hierarchy:
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=1 and has_owner_hierarchy=0"
            )
        return
    frappe.get_doc(
        {"doctype": "Catalog", "catalog_doctype": "Fixed Asset", "has_groups": 1, "has_owner_hierarchy": 0}
    ).insert(ignore_permissions=True)

POSTED_EDITABLE: list[str] = ["Depreciation"]

# MAI-027: Rent Accrual (docs/майно/нарахування-оренди.md)
POSTED_EDITABLE.append("Rent Accrual")
DESK["assets"].append({"doctype": "Rent Accrual", "subsection": "Оренда", "functional_option": "use_fixed_assets"})

# MAI-032: Lease Interest Accrual (docs/майно/нарахування-за-фінансовою-орендою.md)
POSTED_EDITABLE.append("Lease Interest Accrual")
DESK["assets"].append({"doctype": "Lease Interest Accrual", "subsection": "Оренда", "functional_option": "use_fixed_assets"})

POSTED_EDITABLE.append("Special Wear Issue")
# MAI-041: Special Wear Return (docs/майно/повернення-спецодягу.md)
POSTED_EDITABLE.append("Special Wear Return")
DESK["assets"].append({"doctype": "Special Wear Return", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"})
# MAI-045: Special Wear Writeoff (docs/майно/списання-спецодягу.md)
POSTED_EDITABLE.append("Special Wear Writeoff")
DESK["assets"].append({"doctype": "Special Wear Writeoff", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"})
