# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «CRM» (crm)."""

DESK = {
    "crm": [
        "Lead Stage",
        "Lead Source",
        {"doctype": "Lead", "subsection": "Ліди і воронка"},
        {"doctype": "Lead Capture Form", "subsection": "Ліди і воронка"},
        {"doctype": "Meta Lead Ads Settings", "subsection": "Ліди і воронка"},
        {"doctype": "Lead Capture Log", "subsection": "Ліди і воронка"},
        {"doctype": "Task Entry", "subsection": "Події і завдання"},
        {"doctype": "CRM Event", "subsection": "Події і завдання"},
        {"doctype": "Mailing Opt Out", "subsection": "Розсилки"},
    ],
}

# A3 (docs/crm/ліди.md): a done event / task of a lead moves it «Новий» → «В роботі»
DOC_EVENTS = {
    "CRM Event": {"on_update": "beeone_app.crm.activity.on_event_update"},
    "Task Entry": {"on_update": "beeone_app.crm.activity.on_event_update"},
}
