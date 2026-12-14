# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Platform registration for the tax_reporting subsystem."""

DESK = {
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

SCHEDULED_JOBS = [
    *globals().get("SCHEDULED_JOBS", []),
    {"cron": "0 8 * * *", "method": "beeone_app.tax_reporting.fop_reminders.run_daily"},
    {"cron": "30 8 * * *", "method": "beeone_app.tax_reporting.fop_declaration.notify_accepted"},
]
