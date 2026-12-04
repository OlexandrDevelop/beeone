"""Platform registration for the services subsystem."""

DESK = {
    "services": [
        "Resource Kind",
        "Work Kind",
        {"doctype": "Enterprise Resource", "subsection": "Ресурси і їх завантаження"},
        {"doctype": "Time Sheet Entry", "subsection": "Облік робочого часу"},
        {"doctype": "Piecework Order", "subsection": "Відрядні наряди"},
    ],
}

POSTED_EDITABLE = ["Time Sheet Entry"]
