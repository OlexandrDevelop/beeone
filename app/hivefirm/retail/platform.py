# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the retail subsystem."""

# A posted POS Receipt keeps only its comment editable (ROZ-006); its changes are not logged.
# The same holds for a posted POS Return (ROZ-007).
POSTED_EDITABLE: list[str] = ["POS Receipt", "POS Return"]

DESK = {
    "retail": [
        "Fiscal Device Setting",
        "POS Register",
        {"doctype": "POS Shift", "subsection": "Робоче місце касира"},
        {"doctype": "POS Receipt", "subsection": "Чеки"},
        {"doctype": "POS Return", "subsection": "Чеки"},
    ],
}
