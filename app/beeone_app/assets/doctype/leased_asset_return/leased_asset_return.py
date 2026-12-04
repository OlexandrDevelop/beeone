# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Leased Asset Return document, «Повернення орендованого майна» (MAI-024, MAI-025).

Source of truth: docs/майно/повернення-з-оренди.md. The return closes the open receipt of an operating lease;
there are no management movements (the posting ОР-2 is BUH-222).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, formatdate, getdate

from beeone_app.assets import lease_state
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Leased Asset Return"
DEFAULT_PREFIX = "ПО"


class LeasedAssetReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        super().validate()
        self.check_lease_kind()
        receipt = self.fill_amount()
        if receipt:
            self.check_date(receipt)
            self.check_amount()
        if posting.period_locked(self):
            frappe.throw(_("Cannot edit locked period"))

    def _check_before_post(self):
        super()._check_before_post()
        self.check_lease_kind()
        receipt = self.fill_amount()
        if not receipt:
            frappe.throw(_("Майно за договором {0} не отримано або вже повернено").format(self.lease))
        self.check_date(receipt)
        self.check_amount()
        self.check_accrual()

    def _check_before_unpost(self):
        super()._check_before_unpost()
        if self.flags.get("reposting"):
            return
        later = lease_state.receipt_after(self.lease, self.posting_date, self.posting_time, exclude=self.name)
        if not later:
            later = lease_state.accrual_after(self.lease, self.posting_date)
        if later:
            frappe.throw(_("Після цього повернення є документ {0}: спершу скасуйте його").format(later.name))

    # ------------------------------------------------------------ checks

    def check_lease_kind(self):
        if not self.lease:
            return
        if frappe.db.get_value("Lease Agreement", self.lease, "lease_kind") != lease_state.OPERATING:
            frappe.throw(_("Договір {0}: потрібен вид оренди „Операційна оренда“").format(self.lease))

    def fill_amount(self):
        """`amount` = the value of the open receipt; returns that receipt (None when there is none)."""
        if not self.lease:
            return None
        receipt = lease_state.open_receipt(self.lease, exclude=self.name)
        self.amount = flt(receipt.amount) if receipt else 0
        return receipt

    def check_date(self, receipt):
        if self.posting_date and getdate(self.posting_date) < getdate(receipt.posting_date):
            frappe.throw(_("Дата повернення раніше отримання {0}").format(formatdate(receipt.posting_date, "dd.MM.yyyy")))

    def check_amount(self):
        if flt(self.amount) <= 0:
            frappe.throw(_("Вартість має бути більшою за нуль"))

    def check_accrual(self):
        accrual = lease_state.accrual_after(self.lease, self.posting_date)
        if accrual:
            frappe.throw(
                _("Оренду за {0} уже нараховано: спершу скасуйте нарахування {1}").format(
                    lease_state.month_label(accrual.posting_date), accrual.name
                )
            )
