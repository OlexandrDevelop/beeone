"""Platform variables for the manufacturing subsystem."""

DESK = {
    "manufacturing": [
        "Operation",
        {"doctype": "Bill of Materials", "subsection": "Специфікації"},
        {"doctype": "Production Order", "subsection": "Замовлення на виробництво"},
        {"doctype": "Material Allocation", "subsection": "Виробництво"},
        {"doctype": "Production", "subsection": "Виробництво"},
        {"doctype": "Work In Progress", "subsection": "Виробництво", "column": "reps"},
    ],
}

# A posted Production Order / Production is edited in place.
POSTED_EDITABLE = ["Production Order", "Material Allocation", "Production"]
