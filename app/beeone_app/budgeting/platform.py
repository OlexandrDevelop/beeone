POSTED_EDITABLE: list[str] = ["Budget"]
DESK = {
    "budgeting": [
        "Planning Scenario",
        "Budget",
    ],
}

# Predefined «Базовий» scenario is created at the first enabling of use_budgeting (BUD-005);
# deletion of it is forbidden in the controller (on_trash).
DOC_EVENTS = {
    "BeeOne Settings": {"on_update": "beeone_app.budgeting.setup.on_update_settings"},
}
