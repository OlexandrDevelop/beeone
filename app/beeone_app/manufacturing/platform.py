"""Platform variables for the manufacturing subsystem."""

DESK = {
    "manufacturing": [
        "Operation",
        {"doctype": "Bill of Materials", "subsection": "Специфікації"},
        {"doctype": "Production Order", "subsection": "Замовлення на виробництво"},
        {"doctype": "Material Allocation", "subsection": "Виробництво"},
        {"doctype": "Production", "subsection": "Виробництво"},
        {"doctype": "Toller Report", "subsection": "Виробництво", "functional_option": "use_production"},
        {"doctype": "Processor Report", "subsection": "Виробництво", "functional_option": "use_production"},
        {"doctype": "Work In Progress", "subsection": "Виробництво", "column": "reps"},
        {"doctype": "Material Requirements", "type": "page", "target": "material_requirements", "functional_option": "use_production", "subsection": "Виробництво"},
    ],
}

# A posted Production Order / Production is edited in place.
POSTED_EDITABLE = ["Production Order", "Material Allocation", "Production", "Toller Report", "Processor Report"]

# А3 of docs/виробництво/замовлення-на-виробництво.md: posting / cancelling a Production refreshes its order
_ORDER_STATE = "beeone_app.manufacturing.doctype.production_order.production_order_state.refresh"
DOC_EVENTS = {"Production": {"on_submit": _ORDER_STATE, "on_cancel": _ORDER_STATE}}
