# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-103: choice filters and visibility of the default organization, department and warehouse.

Source: docs/компанія/константи.md (Основна організація, Основний підрозділ, Основний склад).
Server checks are in hivefirm_settings.py.
"""

from hivefirm.company.settings import DEPENDENCIES, OPTION_LABELS, WAREHOUSE_TYPES, default_field_hidden, dependents
from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change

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
    from hivefirm.company.settings import is_enabled

    main = DEPENDENCIES.get(name)
    return {"read_only": bool(main) and not is_enabled(main), "hidden": bool(default_field_hidden(name))}


def _cascade_off(doc, row=None, main=None):
    """KOM-105: switching a main option off asks to switch its enabled dependent options off too."""
    if doc.get(main):
        return
    enabled = [name for name in dependents(main) if doc.get(name)]
    if not enabled:
        return
    confirm("Буде також вимкнено: " + ", ".join(OPTION_LABELS[name] for name in enabled), key=f"cascade_{main}")
    for name in enabled:
        if isinstance(doc, dict):
            doc[name] = 0
        else:
            doc.set(name, 0)


def _register(main):
    @on_change(DOCTYPE, main)
    def _handler(doc, row=None):
        _cascade_off(doc, row, main)

    return _handler


for _main in sorted(set(DEPENDENCIES.values())):
    _register(_main)
