# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-103: choice filters and visibility of the default organization, department and warehouse.

Source: docs/компанія/константи.md (Основна організація, Основний підрозділ, Основний склад).
Server checks are in beeone_settings.py.
"""

import frappe

from beeone_app.company.settings import DEPENDENCIES, OPTION_LABELS, WAREHOUSE_TYPES, default_field_hidden, dependents
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change

DOCTYPE = "BeeOne Settings"
MANDATORY_DEPENDS_ON = {"default_organization": "eval:!doc.use_multiple_organizations"}


@choice(DOCTYPE, "accounting_currency")
def _currencies(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "default_organization")
def _organizations(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "default_department")
def _departments(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "default_warehouse")
def _warehouses(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "deletion_mark": 0}


def _not_marked(doctype):
    """Exclusion of elements marked for deletion; catalogs without deletion_mark use their `disabled` flag."""
    meta = frappe.get_meta(doctype)
    if meta.has_field("deletion_mark"):
        return {"deletion_mark": 0}
    return {"disabled": 0} if meta.has_field("disabled") else {}


@choice(DOCTYPE, "default_sales_price_type")
def _sales_price_types(doc, row=None):
    return {"for_sale": 1, **_not_marked("Price Type")}


@choice(DOCTYPE, "default_purchase_price_type")
def _purchase_price_types(doc, row=None):
    return {"for_purchase": 1, **_not_marked("Price Type")}


@choice(DOCTYPE, "default_vat_rate")
def _vat_rates(doc, row=None):
    return _not_marked("VAT Rate")


@choice(DOCTYPE, "new_customer_order_state")
def _customer_order_states(doc, row=None):
    return {"state_group": "open", **_not_marked("Customer Order State")}


@choice(DOCTYPE, "new_supplier_order_state")
def _supplier_order_states(doc, row=None):
    return {"state_group": "open", **_not_marked("Supplier Order State")}


@choice(DOCTYPE, "cash_flow_item_customer_receipts")
def _receipt_items(doc, row=None):
    # an empty direction means "any"
    return {"direction": ["in", ["receipt", ""]], **_not_marked("Cash Flow Item")}


@choice(DOCTYPE, "cash_flow_item_supplier_payments")
def _payment_items(doc, row=None):
    return {"direction": ["in", ["payment", ""]], **_not_marked("Cash Flow Item")}


@choice(DOCTYPE, "default_business_line")
def _business_lines(doc, row=None):
    return _not_marked("Business Line")


def field_state(name):
    """Availability of a default field for the settings page: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import field_state as constant_state, is_enabled

    if name in ("accounting_currency", "accounting_start_date", "default_slot_minutes", "production_default_days"):
        return constant_state(name)
    main = DEPENDENCIES.get(name)
    return {"read_only": bool(main) and not is_enabled(main), "hidden": bool(default_field_hidden(name))}


def _cascade_off(doc, row=None, main=None):
    """KOM-105: switching a main option off asks to switch its enabled dependent options off too."""
    if doc.get(main):
        return
    enabled = [name for name in dependents(main) if doc.get(name)]
    if not enabled:
        return
    confirm("Буде також вимкнено: " + ", ".join(OPTION_LABELS[name] for name in enabled), key=f"cascade_{main}")
    for name in enabled:
        if isinstance(doc, dict):
            doc[name] = 0
        else:
            doc.set(name, 0)


def _register(main):
    @on_change(DOCTYPE, main)
    def _handler(doc, row=None):
        _cascade_off(doc, row, main)

    return _handler


for _main in sorted(set(DEPENDENCIES.values())):
    _register(_main)
