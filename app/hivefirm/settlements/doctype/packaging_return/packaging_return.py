# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Packaging Return document (VZR-032): structure, numbering, total and rights by kind.

The amount of the return (A1), the checks of the balance and the movements are added by later tasks
(docs/взаєморозрахунки/повернення-тари.md).
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПТ"

# the roles that work with every kind, and the role of each kind (Менеджер із закупівель / Менеджер з продажу)
ALL_KIND_ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор", "System Manager")
KIND_ROLES = {"to_supplier": "Закупівельник", "from_customer": "Менеджер з продажу"}


def check_kind_right(doc):
    """Only the accountant (and heads) work with both kinds, the managers only with their own kind."""
    roles = set(frappe.get_roles())
    if roles.intersection(ALL_KIND_ROLES) or KIND_ROLES.get(doc.operation_kind) in roles:
        return
    frappe.throw(_("Недостатньо прав для виду операції „{0}“").format(_(doc.operation_kind)), frappe.PermissionError)


class PackagingReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Повернення тари {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        check_kind_right(self)
        self.total_amount = flt(sum(flt(row.amount) for row in self.get("packaging") or []), 2)

    def before_submit(self):
        check_kind_right(self)
