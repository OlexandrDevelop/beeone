"""Платформні змінні підсистеми «пдв» (vat)."""

DESK: dict[str, list[str]] = {"vat": ["Tax Invoice"]}

# A posted Tax Invoice is edited in place (ERPN status, registration data).
POSTED_EDITABLE = ["Tax Invoice"]
