"""Платформні змінні підсистеми «закупівлі» (purchases)."""

DESK = {
    "purchases": [
        "Supplier Order State",
        {"doctype": "Supplier Order", "subsection": "Замовлення постачальникам"},
        {"doctype": "Supplier Invoice for Payment", "subsection": "Рахунки постачальників"},
        {"doctype": "Purchase Receipt", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Consignor Report", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Landed Cost", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Supplier Return", "subsection": "Повернення постачальникам"},
        {"doctype": "Purchases Register", "column": "reps"},
    ],
}

# A posted Supplier Order is edited in place (П17).
POSTED_EDITABLE = ["Supplier Order", "Purchase Receipt", "Supplier Invoice for Payment", "Consignor Report", "Supplier Return", "Landed Cost"]
