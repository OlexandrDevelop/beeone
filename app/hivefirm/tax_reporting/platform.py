# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the tax_reporting subsystem."""

DESK = {
    "Звітність": ["Report Kind"],
    "vat": [
        "Report Kind",
        "Tax Parameter",
        "Reporting Setting",
        {"doctype": "Local Tax Object", "subsection": "Регламентована звітність", "column": "reps"},
        {"doctype": "Tax Book Entry", "subsection": "Реєстр і звіти з ПДВ", "column": "reps"},
        "Budget Settlement",
        {"doctype": "Regulated Report", "subsection": "Реєстр і звіти з ПДВ"},
    ],
}
