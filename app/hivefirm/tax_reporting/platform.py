# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the tax_reporting subsystem."""

DESK = {
    "vat": [
        "Report Kind",
        "Tax Parameter",
        "Reporting Setting",
        {"doctype": "Tax Book Entry", "subsection": "Реєстр і звіти з ПДВ", "column": "reps"},
        "Budget Settlement",
        {"doctype": "Regulated Report", "subsection": "Реєстр і звіти з ПДВ"},
    ],
}
