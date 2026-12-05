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
CHANGE_LOG: list[str] = ["Access Profile"]

# ADM-02: extend the shared declaration with group and exchange-rule history.
CHANGE_LOG += ["Access Group", "Exchange Rule"]

# ADM-06: file import is a page, not an editable catalog.
DESK["administration"].append({"doctype": "Data Import Tool", "type": "page", "target": "data_import_tool",
                               "subsection": "Обмін даними"})

# Обмін з 1С (docs/інтеграції/обмін-з-1С.md): пакети змін і питання обміну.
DESK["administration"].append({"doctype": "OneC Sync", "type": "page", "target": "onec_sync", "subsection": "Обмін даними"})
DESK["administration"].append({"doctype": "OneC Sync Issue", "subsection": "Обмін даними"})
# T-2731: сумнівні місця в даних 1С (docs/інтеграції/перевірка-даних-1С.md)
DESK["administration"].append({"doctype": "OneC Data Check", "subsection": "Обмін даними", "column": "reps"})
# T-2736: звірка з 1С (docs/інтеграції/звірка-з-1С.md)
DESK["administration"].append({"doctype": "OneC Reconciliation", "subsection": "Обмін даними", "column": "reps"})
DESK["administration"].append({"doctype": "OneC Ledger Check", "subsection": "Обмін даними"})
