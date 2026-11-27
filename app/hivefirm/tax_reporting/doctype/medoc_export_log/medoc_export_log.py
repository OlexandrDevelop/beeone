# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A mark «Вивантажено в M.E.Doc» (docs/звітність/вивантаження-medoc.md): one record per export of one document,
written by tax_reporting/medoc_export.py; never edited by hand."""

from frappe.model.document import Document


class MEDocExportLog(Document):
    pass
