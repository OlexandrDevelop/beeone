# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""How the fields of a blank of M.E.Doc lie in the XML of ДПС (docs/звітність/медове-стикування.md): learned by
BeeOne Конектор (/v1/calibrate) and written by tax_reporting/medoc_forms.py; one per blank."""

from frappe.model.document import Document


class MEDocFormMap(Document):
    pass
