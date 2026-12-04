# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the inventory subsystem."""

import frappe

BIN_MANAGER = "Bin Manager"
# The right «Проведення інвентаризацій» is a role of its own (SKL-020).
STOCK_COUNT_POSTER = "Stock Count Poster"
# The right «Проведення списань» is a role of its own (SKL-036).
WRITE_OFF_POSTER = "Write-off Poster"
# The right «Проведення оприбуткувань» is a role of its own (SKL-028).
SURPLUS_POSTER = "Surplus Poster"
# The right «Зміна цін у документах складу» is a role of its own (SKL-030).
WAREHOUSE_PRICE_EDITOR = "Warehouse Price Editor"

# A posted Stock Count is edited in place (П17).
POSTED_EDITABLE = ["Stock Count", "Warehouse Issue Order", "Warehouse Receipt Order", "Stock Transfer", "Stock Write-off", "Stock Surplus", "Stock Reservation"]

DESK = {
    "inventory": [
        {"doctype": "Stock Count", "subsection": "Інвентаризація, оприбуткування, списання"},
        {"doctype": "Stock Write-off", "subsection": "Інвентаризація, оприбуткування, списання"},
        {"doctype": "Stock Surplus", "subsection": "Інвентаризація, оприбуткування, списання"},
        {"doctype": "Warehouse Issue Order", "subsection": "Інвентаризація, оприбуткування, списання"},
        {"doctype": "Warehouse Receipt Order", "subsection": "Інвентаризація, оприбуткування, списання"},
        {"doctype": "Stock Transfer", "subsection": "Переміщення"},
        {"doctype": "Stock Reservation", "subsection": "Переміщення", "functional_option": "use_reservation"},
        {"doctype": "Storage Bin", "subsection": "Комірки і серійні номери"},
        {"doctype": "Stock Balance Report", "subsection": "Звіти", "column": "reps"},
        {"doctype": "Warehouse Stock Report", "subsection": "Звіти", "column": "reps"},
        {"doctype": "Stock Reservations Report", "subsection": "Звіти", "column": "reps"},
        {"doctype": "Serial Number History", "subsection": "Звіти", "column": "reps"},
    ],
}


def ensure_bin_manager_role():
    """The right «Керування комірками» is the role Bin Manager (SKL-002)."""
    if not frappe.db.exists("Role", BIN_MANAGER):
        frappe.get_doc({"doctype": "Role", "role_name": BIN_MANAGER, "desk_access": 1}).insert(
            ignore_permissions=True
        )


def ensure_stock_count_poster_role():
    """The right «Проведення інвентаризацій» is the role Stock Count Poster (SKL-020)."""
    if not frappe.db.exists("Role", STOCK_COUNT_POSTER):
        frappe.get_doc({"doctype": "Role", "role_name": STOCK_COUNT_POSTER, "desk_access": 1}).insert(
            ignore_permissions=True
        )
    ensure_write_off_poster_role()
    ensure_surplus_poster_role()


def ensure_write_off_poster_role():
    """The right «Проведення списань» is the role Write-off Poster (SKL-036)."""
    if not frappe.db.exists("Role", WRITE_OFF_POSTER):
        frappe.get_doc({"doctype": "Role", "role_name": WRITE_OFF_POSTER, "desk_access": 1}).insert(
            ignore_permissions=True
        )


def ensure_surplus_poster_role():
    """The right «Проведення оприбуткувань» is the role Surplus Poster (SKL-028)."""
    if not frappe.db.exists("Role", SURPLUS_POSTER):
        frappe.get_doc({"doctype": "Role", "role_name": SURPLUS_POSTER, "desk_access": 1}).insert(
            ignore_permissions=True
        )
    if not frappe.db.exists("Role", WAREHOUSE_PRICE_EDITOR):
        frappe.get_doc({"doctype": "Role", "role_name": WAREHOUSE_PRICE_EDITOR, "desk_access": 1}).insert(
            ignore_permissions=True
        )


def ensure_storage_bin_catalog():
    """Register the Storage Bin catalog: groups, owner hierarchy by warehouse (SKL-002)."""
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Storage Bin"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Storage Bin")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if (
            not catalog.has_groups
            or not catalog.has_owner_hierarchy
            or catalog.owner_hierarchy_field != "warehouse"
        ):
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; expected has_groups=1, "
                "has_owner_hierarchy=1 and owner_hierarchy_field=warehouse"
            )
        return
    frappe.get_doc(
        {
            "doctype": "Catalog",
            "catalog_doctype": "Storage Bin",
            "has_groups": 1,
            "has_owner_hierarchy": 1,
            "owner_hierarchy_field": "warehouse",
        }
    ).insert(ignore_permissions=True)


# DocTypes with a picking table part: only they may call the Item Picker dialog (SKL-075).
PICKER_DOCTYPES = [
    "Customer Order",
    "Sales Shipment",
    "Customer Return",
    "Supplier Order",
    "Supplier Invoice for Payment",
    "Purchase Receipt",
    "Supplier Return",
    "Stock Transfer",
    "Stock Write-off",
    "Stock Surplus",
    "Stock Count",
    "Stock Reservation",
    "Retail Receipt",
    # T-2549: «Підбір» of «Рахунок на оплату» as in the order
    "Sales Invoice for Payment",
]

# Purchasing callers: the price column needs the right «Бачити ціни закупівлі».
PURCHASE_PICKER_DOCTYPES = [
    "Supplier Order",
    "Supplier Invoice for Payment",
    "Purchase Receipt",
    "Supplier Return",
]
PURCHASE_PRICE_RIGHT = "Бачити ціни закупівлі"
COST_RIGHT = "Бачити собівартість"

# Create a Stock Reservation on the basis of a posted Customer Order (SKL-057).
BASIS = [
    {
        "source": "Customer Order",
        "target": "Stock Reservation",
        "label": "Резервування запасів",
        "method": "beeone_app.inventory.doctype.stock_reservation.stock_reservation.make_from_customer_order",
        "args": {"source_name": "{name}"},
        "submitted": True,
    }
]

# Create a Stock Transfer on the basis of a posted Customer Order (SKL-050).
BASIS.append(
    {
        "source": "Customer Order",
        "target": "Stock Transfer",
        "label": "Переміщення запасів",
        "method": "beeone_app.inventory.doctype.stock_transfer.stock_transfer.make_from_customer_order",
        "args": {"source_name": "{name}"},
        "submitted": True,
    }
)

# Create a Warehouse Receipt Order on the basis of a receipt, a transfer, a customer return, a surplus (SKL-064);
# the button is shown for an order warehouse and a not fully received basis (the flag is set on load).
_RECEIPT_ORDER = "beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order"
BASIS += [
    {
        "source": source,
        "target": "Warehouse Receipt Order",
        "label": "Прибутковий ордер",
        "method": f"{_RECEIPT_ORDER}.make_from_basis",
        "args": {"source_doctype": "{doctype}", "source_name": "{name}"},
        "submitted": True,
        "onload_flag": ["warehouse_receipt_order"],
    }
    for source in ("Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus")
]

# Create a Warehouse Issue Order on the basis of a posted document of an order warehouse that is not fully shipped (SKL-072).
_ISSUE_ORDER = "beeone_app.inventory.doctype.warehouse_issue_order.warehouse_issue_order"
BASIS += [
    {
        "source": source,
        "target": "Warehouse Issue Order",
        "label": "Видатковий ордер",
        "method": f"{_ISSUE_ORDER}.make_from_basis",
        "args": {"source_doctype": "{doctype}", "source_name": "{name}"},
        "submitted": True,
        "onload_flag": ["issue_order", "can_create"],
    }
    for source in ("Sales Shipment", "Stock Transfer", "Supplier Return", "Stock Write-off")
]

# Both orders hook onload of Stock Transfer: several handlers go as a list.
DOC_EVENTS = {}
for _source in ("Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus"):
    DOC_EVENTS.setdefault(_source, {}).setdefault("onload", []).append(f"{_RECEIPT_ORDER}.basis_onload")
for _source in ("Sales Shipment", "Stock Transfer", "Supplier Return", "Stock Write-off"):
    DOC_EVENTS.setdefault(_source, {}).setdefault("onload", []).append(f"{_ISSUE_ORDER}.set_onload")

# Create a Stock Surplus, a Stock Write-off, a Stock Transfer on the basis of a posted Stock Count (SKL-025);
# the availability flags are set on load of the count (stock_count.onload).
_COUNT_BASIS = "beeone_app.inventory.doctype"
BASIS += [
    {
        "source": "Stock Count",
        "target": "Stock Surplus",
        "label": "Оприбуткування запасів",
        "method": f"{_COUNT_BASIS}.stock_surplus.stock_surplus.make_from_count",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "onload_flag": ["count_basis", "surplus"],
    },
    {
        "source": "Stock Count",
        "target": "Stock Write-off",
        "label": "Списання запасів",
        "method": f"{_COUNT_BASIS}.stock_write_off.stock_write_off.make_from_count",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "onload_flag": ["count_basis", "shortage"],
    },
    {
        "source": "Stock Count",
        "target": "Stock Transfer",
        "label": "Переміщення запасів",
        "method": f"{_COUNT_BASIS}.stock_count.stock_count.make_transfer_from_count",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "onload_flag": ["count_basis", "transfer"],
    },
]

# ADM-02: change log for warehouse documents (docs/адміністрування/журнал-змін.md)
CHANGE_LOG = ["Stock Count", "Stock Surplus", "Stock Transfer", "Stock Write Off", "Warehouse Issue Order", "Warehouse Receipt Order", "Stock Reservation"]
