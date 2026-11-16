"""Platform variables for the administration subsystem."""

DESK: dict[str, list[str]] = {
    "administration": [
        "Access Profile",
        "Access Group",
        "Exchange Rule",
        "Change Log View",
        "Activity Log Report",
        "Delete Marked Items",
    ],
    "Адміністрування": [
        "Access Profile",
        "Access Group",
        "Exchange Rule",
        "Change Log View",
        "Activity Log Report",
        "Delete Marked Items",
    ],
}

# DocTypes whose changes are captured by the platform Version/change_log hook.
# The view itself is read-only and is intentionally not included here.
CHANGE_LOG: list[str] = ["Access Profile"]
