"""Platform variables for the manufacturing subsystem."""

DESK: dict[str, list[str]] = {
    "manufacturing": ["Operation", "Bill of Materials", "Production Order"],
}

# A posted Production Order is edited in place.
POSTED_EDITABLE = ["Production Order"]
