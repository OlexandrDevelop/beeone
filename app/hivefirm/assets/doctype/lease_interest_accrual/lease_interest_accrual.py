# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Interest Accrual document, «Нарахування за фінансовою орендою» (MAI-032): structure, numbering, rights.

Checks on save (MAI-033); posting is not implemented here.
Source: docs/майно/нарахування-за-фінансовою-орендою.md (Нумерація і дата; Поля шапки; Поведінка полів; Перевірки).
"""

import frappe
from frappe import _
from frappe.utils import getdate

from hivefirm.assets.doctype.lease_interest_accrual import lease_interest_accrual_form as form
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Lease Interest Accrual"
DEFAULT_PREFIX = "НЛ"


class LeaseInterestAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НЛ-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_date_and_lease()

    def check_date_and_lease(self):
        if not self.lease:
            return
        values = frappe.db.get_value(
            "Lease Agreement", self.lease, ["lease_kind", "organization"], as_dict=True
        )
        if not values or values.lease_kind != form.FINANCE:
            frappe.throw(_("Договір {0}: потрібен вид оренди „Фінансова оренда“").format(self.lease))
        if self.lease not in form.received_leases(self.organization):
            frappe.throw(_("Майно за договором {0} ще не отримано у фінансову оренду").format(self.lease))
        self.check_schedule_date()

    def check_schedule_date(self):
        if not self.schedule_date:
            return
        day = getdate(self.schedule_date)
        rows = form.schedule_rows(self.lease)
        row = next((r for r in rows if getdate(r.payment_date) == day), None)
        if row is None:
            frappe.throw(
                _("Дати {0} немає в графіку платежів договору {1}").format(form.fmt(day), self.lease)
            )
        done = form.accrued_dates(self.lease, self.name)
        if day in done:
            frappe.throw(_("Відсотки за {0} уже нараховано").format(form.fmt(day)))
        for earlier in rows:
            when = getdate(earlier.payment_date)
            if when < day and (earlier.interest or 0) > 0 and when not in done:
                frappe.throw(_("Спочатку нарахуйте відсотки за період {0}").format(form.fmt(when)))
        if not (row.interest or 0) > 0:
            frappe.throw(_("За цей період відсотків немає"))
        # the interest is the schedule's, never the document's own
        self.amount = form.interest_on(self.lease, day)
        if self.posting_date and getdate(self.posting_date) < day:
            frappe.throw(_("Дата документа раніше дати платежу за графіком"))
