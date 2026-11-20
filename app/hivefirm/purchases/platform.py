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
        {"doctype": "Customs Import Declaration", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Purchases Register", "column": "reps"},
    ],
}

# A posted Supplier Order is edited in place (П17).
POSTED_EDITABLE = ["Supplier Order", "Purchase Receipt", "Supplier Invoice for Payment", "Consignor Report", "Supplier Return", "Landed Cost", "Customs Import Declaration"]

_BUYERS = ["Закупівельник", "Керівник"]

# State machine of the Supplier Order (docs/закупівлі/замовлення-постачальнику.md «Статуси»), by the groups of the state.
STATUS_MACHINES = {
    "Supplier Order": {
        "field": "order_state",
        "transitions": {
            ("open", "in_progress"): {"command": "Взяти в роботу", "roles": _BUYERS},
            ("in_progress", "completed"): {"command": "Завершити", "roles": _BUYERS},
            ("open", "canceled"): {"command": "Скасувати", "roles": _BUYERS},
            ("in_progress", "canceled"): {"command": "Скасувати", "roles": _BUYERS},
            ("canceled", "open"): {"command": "Відкрити знову", "roles": _BUYERS},
            ("completed", "in_progress"): {"command": "Повернути в роботу", "roles": ["Керівник"]},
        },
    },
}

# Create a Purchase Receipt on the basis of a posted Supplier Order (А6з of docs/закупівлі/прибуткова-накладна.md).
BASIS = [
    {
        "source": "Supplier Order",
        "target": "Purchase Receipt",
        "label": "Прибуткова накладна",
        "method": "hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_basis.make_from_supplier_order",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]
