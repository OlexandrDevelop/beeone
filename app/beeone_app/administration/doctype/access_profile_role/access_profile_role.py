# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for Access Profile Role child rows."""

try:
    from frappe.model.document import Document
except (ImportError, ModuleNotFoundError):
    class Document:
        def __init__(self, values=None):
            if values:
                self.__dict__.update(values)


class AccessProfileRole(Document):
    """One required platform Role belonging to an Access Profile."""

    pass
