# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Cash Transfer document, «Переміщення коштів» (GRO-018): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-245…GRO-253; the cashier's own cash boxes by GRO-251.
"""

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ПК"


class CashTransfer(BeeOneDocument):
    def autoname(self):
        # default rule: ПК-2026-00001, the counter restarts every year
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        from beeone_app.purchases.purchase_documents_movements import cash_transfer_movements

        result = cash_transfer_movements(self)
        # УП-ПМК-1: the amounts are those of «Грошові кошти»
        from beeone_app.finance.management_postings import cash_transfer_entries

        result["Management Entry"] = cash_transfer_entries(self, result)
        return result

    def check_balances(self):
        # GRO-006: the source must not go negative on posting (role «Керівник» excepted); cancelling must not make the
        # balance of the target negative (the money is already spent)
        from beeone_app.money.balances import check_cash_balance

        check_cash_balance(
            self,
            self._collect_movements().get("Cash Balance"),
            unposting_message=_("Скасування призведе до від'ємного залишку {0}"),
        )
