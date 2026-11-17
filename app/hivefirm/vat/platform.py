"""Платформні змінні підсистеми «пдв» (vat)."""

DESK = {
    "vat": [
        {"doctype": "Tax Invoice", "subsection": "Податкові накладні"},
        {"doctype": "Incoming Tax Invoice", "subsection": "Податкові накладні"},
    ]
}

# A posted Tax Invoice is edited in place (ERPN status, registration data).
POSTED_EDITABLE = ["Tax Invoice", "Incoming Tax Invoice"]
