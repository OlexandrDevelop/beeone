# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""OneCLedgerCheck: проводки документа 1С проти проводок BeeOne (docs/інтеграції/звірка-з-1С.md). Пише лише
beeone_app.migration.utp.reconcile; один запис на документ 1С (останній результат)."""

from frappe.model.document import Document


class OneCLedgerCheck(Document):
    pass
