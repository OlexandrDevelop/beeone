# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-103: choice filters and visibility of the default organization, department and warehouse.

Source: docs/компанія/константи.md (Основна організація, Основний підрозділ, Основний склад).
Server checks are in hivefirm_settings.py.
"""

from hivefirm.company.settings import WAREHOUSE_TYPES, default_field_hidden
from hivefirm.core.choice import choice

DOCTYPE = "HiveFirm Settings"
MANDATORY_DEPENDS_ON = {"default_organization": "eval:!doc.use_multiple_organizations"}


@choice(DOCTYPE, "default_organization")
def _organizations(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "default_department")
def _departments(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "default_warehouse")
def _warehouses(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "deletion_mark": 0}


def field_state(name):
    """Availability of a default field for the settings page: {"read_only": bool, "hidden": bool}."""
    return {"read_only": False, "hidden": bool(default_field_hidden(name))}
