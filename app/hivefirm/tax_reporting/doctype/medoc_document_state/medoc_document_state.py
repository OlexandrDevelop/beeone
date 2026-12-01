# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The state of a document in M.E.Doc (docs/звітність/медове-стикування.md): the ExDocID, the last transfer through
HiveFirm Конектор and the statuses read from M.E.Doc; one per document, written by tax_reporting/medoc_docking.py."""

from frappe.model.document import Document


class MEDocDocumentState(Document):
    pass
