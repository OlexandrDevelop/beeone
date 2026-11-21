"""Platform variables for the administration subsystem."""

DESK = {
    "administration": [
        {"doctype": "Access Profile", "subsection": "Права і профілі доступу"},
        {"doctype": "Access Group", "subsection": "Права і профілі доступу"},
        {"doctype": "Exchange Rule", "subsection": "Обмін даними"},
        {"doctype": "Change Log View", "subsection": "Сервісні обробки"},
        "Activity Log Report",
        {"doctype": "Delete Marked Items", "subsection": "Сервісні обробки"},
        {"doctype": "Batch Reposting", "subsection": "Сервісні обробки"},
        {"doctype": "Register Integrity Check", "subsection": "Сервісні обробки"},
    ],
}

# DocTypes whose changes are captured by the platform Version/change_log hook.
# The view itself is read-only and is intentionally not included here.
CHANGE_LOG: list[str] = ["Access Profile", "Access Group", "Exchange Rule"]
