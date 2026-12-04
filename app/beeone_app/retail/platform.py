# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the retail subsystem."""

# A posted POS Receipt keeps only its comment editable (ROZ-006); its changes are not logged.
# The same holds for a posted POS Return (ROZ-007).
POSTED_EDITABLE: list[str] = ["POS Receipt", "POS Return", "POS Cash Movement", "Retail Sales Report Doc"]

DESK = {
    "retail": [
        "Fiscal Device Setting",
        "POS Register",
        {"doctype": "POS Workplace", "type": "page", "target": "pos-workplace", "subsection": "Робоче місце касира", "functional_option": "use_retail"},
        {"doctype": "POS Shift", "subsection": "Робоче місце касира"},
        {"doctype": "POS Receipt", "subsection": "Чеки"},
        {"doctype": "POS Return", "subsection": "Чеки"},
        {"doctype": "POS Cash Movement", "subsection": "Робоче місце касира"},
        {"doctype": "Retail Sales Report Doc", "subsection": "Звіти"},
        {"doctype": "Retail Sales Report", "subsection": "Звіти"},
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

# State machine of the POS Receipt (ROZ-082). `fiscalized → returned` is automatic (no command).
_CASHIER = "Касир"
STATUS_MACHINES["POS Receipt"] = {
    "field": "receipt_status",
    "transitions": {
        ("draft", "awaiting_payment"): {"command": "Фіскалізувати", "roles": [_CASHIER, _HEAD]},
        ("awaiting_payment", "fiscalized"): {"command": "Фіскалізувати", "roles": [_CASHIER, _HEAD]},
        ("awaiting_payment", "offline_pending"): {"command": "Фіскалізувати", "roles": [_CASHIER, _HEAD]},
        ("awaiting_payment", "fiscal_error"): {"command": "Фіскалізувати", "roles": [_CASHIER, _HEAD]},
        ("fiscal_error", "awaiting_payment"): {"command": "Повторити", "roles": [_CASHIER, _HEAD]},
        ("offline_pending", "fiscalized"): {"command": "Фіскалізувати", "roles": [_CASHIER, _HEAD]},
        ("draft", "cancelled"): {"command": "Скасувати чек", "roles": [_CASHIER, _HEAD]},
        ("awaiting_payment", "cancelled"): {"command": "Скасувати чек", "roles": [_CASHIER, _HEAD]},
        ("fiscalized", "returned"): {"command": None, "roles": []},
    },
    "commands": {
        "draft": ["Фіскалізувати", "Скасувати чек"],
        "awaiting_payment": ["Фіскалізувати", "Скасувати чек"],
        "fiscal_error": ["Повторити"],
        "offline_pending": [],
        "fiscalized": ["Повернення"],
        "cancelled": [],
        "returned": [],
    },
}

# Create on the basis of a POS Shift (ROZ-059): a retail report of a closed shift without a report, a cash-out of an open one.
BASIS = [
    {
        "source": "POS Shift",
        "target": "Retail Sales Report Doc",
        "label": "Звіт про роздрібні продажі",
        "method": "beeone_app.retail.basis.make_retail_report_from_shift",
        "args": {"source_name": "{name}"},
        "when": {"shift_state": ["closed"], "retail_report": [""]},
    },
    {
        "source": "POS Shift",
        "target": "POS Cash Movement",
        "label": "Службове внесення / видача",
        "method": "beeone_app.retail.basis.make_cash_movement_from_shift",
        "args": {"source_name": "{name}"},
        "when": {"shift_state": ["open"]},
    },
]

# ROZ-081: sending of the offline receipts every 5 minutes
SCHEDULED_JOBS = [
    *globals().get("SCHEDULED_JOBS", []),
    {"cron": "*/5 * * * *", "method": "beeone_app.retail.tasks.send_all_offline_receipts"},
]


# ROZ-301: the journal of the cashier workplace — the report and the daily cleanup by the retention
DESK.setdefault("administration", []).append({"doctype": "POS Event Log Report", "subsection": "Журнал дій каси", "column": "reps"})
SCHEDULED_JOBS = [*globals().get("SCHEDULED_JOBS", []), {"cron": "30 2 * * *", "method": "beeone_app.retail.pos_log.cleanup"}]

# ROZ-302: cashier mode — the flag in the boot and the reaction to the change of the setting
BOOT = "beeone_app.retail.kiosk.boot"
DOC_EVENTS = {
    **globals().get("DOC_EVENTS", {}),
    "User Default": {"on_update": "beeone_app.retail.kiosk.on_user_default_update"},
}

# ROZ-306: server-managed installations; only administrators can inspect/revoke.
DESK.setdefault("administration", []).append({"doctype": "POS Agent", "subsection": "Програма каси"})
