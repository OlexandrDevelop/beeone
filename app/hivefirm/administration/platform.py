"""Platform variables for the administration subsystem."""

DESK: dict[str, list[str]] = {
    "administration": ["Access Profile", "Exchange Rule", "Change Log View", "Activity Log Report"],
}

# DocTypes whose changes are captured by the platform Version/change_log hook.
# The view itself is read-only and is intentionally not included here.
CHANGE_LOG: list[str] = ["Access Profile"]
