# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for Exchange Rule Mapping child table (ADM-006)."""

try:
    from frappe.model.document import Document
except (ImportError, ModuleNotFoundError):
    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                self.__dict__.update(d)


class ExchangeRuleMapping(Document):
    """Child table for mapping external fields to HiveFirm fields in Exchange Rule."""
    pass
