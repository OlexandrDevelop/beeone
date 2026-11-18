# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the retail subsystem."""

# A posted POS Receipt keeps only its comment editable (ROZ-006); its changes are not logged.
# The same holds for a posted POS Return (ROZ-007).
POSTED_EDITABLE: list[str] = ["POS Receipt", "POS Return", "POS Cash Movement"]

DESK = {
    "retail": [
        "Fiscal Device Setting",
        "POS Register",
        {"doctype": "POS Shift", "subsection": "Робоче місце касира"},
        {"doctype": "POS Receipt", "subsection": "Чеки"},
        {"doctype": "POS Return", "subsection": "Чеки"},
        {"doctype": "POS Cash Movement", "subsection": "Робоче місце касира"},
    ],
}

_HEAD = "Керівник"

# State machine of the POS Shift (ROZ-052), format of `beeone_status_machines`.
# «Повторити закриття» is also allowed from `closing` (closing → closing); «X-звіт» changes no state.
STATUS_MACHINES = {
    "POS Shift": {
        "field": "shift_state",
        "transitions": {
            ("open", "closing"): {"command": "Закрити зміну", "roles": [_HEAD]},
            ("closing", "closed"): {"command": "Закрити зміну", "roles": [_HEAD]},
            ("closing", "close_error"): {"command": "Закрити зміну", "roles": [_HEAD]},
            ("close_error", "closing"): {"command": "Повторити закриття", "roles": [_HEAD]},
            ("closing", "closing"): {"command": "Повторити закриття", "roles": [_HEAD]},
        },
        "commands": {
            "open": ["X-звіт", "Закрити зміну"],
            "closing": ["Повторити закриття"],
            "close_error": ["Повторити закриття"],
            "closed": [],
        },
    },
}
