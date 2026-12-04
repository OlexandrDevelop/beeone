"""Create the predefined attribute sets «Загальні», one per scope (KOM-147)."""

from beeone_app.company.setup.attribute_sets import ensure_common_sets


def execute():
    ensure_common_sets()
