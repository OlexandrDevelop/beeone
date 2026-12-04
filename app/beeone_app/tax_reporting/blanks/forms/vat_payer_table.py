# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print blank for VAT Payer Data Table (J1312304)."""

import json

from frappe import _

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.vat_payer_table(doc)]
