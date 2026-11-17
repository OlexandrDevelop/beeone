"""Платформні змінні підсистеми «закупівлі» (purchases)."""

DESK: dict[str, list[str]] = {"purchases": ["Supplier Order State", "Supplier Order", "Purchase Receipt", "Supplier Invoice for Payment", "Consignor Report", "Supplier Return", "Purchases Register"]}

# A posted Supplier Order is edited in place (П17).
POSTED_EDITABLE = ["Supplier Order", "Purchase Receipt", "Supplier Invoice for Payment", "Consignor Report", "Supplier Return"]
