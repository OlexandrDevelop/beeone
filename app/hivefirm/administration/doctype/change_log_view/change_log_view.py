"""Read-only helpers for the Administration Change Log View."""


def compare_versions(old: dict, new: dict) -> list[dict]:
    """Return field-level changes from two object snapshots.

    Missing fields are represented by ``None``.  Values are kept untouched so
    callers can format dates, links, and child-row values according to their
    field permissions and locale.
    """
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise TypeError("old and new versions must be dictionaries")

    changes = []
    for field in dict.fromkeys((*old.keys(), *new.keys())):
        old_value = old.get(field)
        new_value = new.get(field)
        if old_value != new_value:
            changes.append({"field": field, "old_value": old_value, "new_value": new_value})
    return changes


get_version_diff = compare_versions
