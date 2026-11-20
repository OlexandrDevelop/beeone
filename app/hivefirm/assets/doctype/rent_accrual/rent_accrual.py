# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Rent Accrual document, «Нарахування оренди» (MAI-027, MAI-028): structure, numbering, rights.

Field reactions and the A1 calculation are in rent_accrual_form.py (MAI-028); checks on write and posting are here (MAI-029).
Source: docs/майно/нарахування-оренди.md (Нумерація і дата; Поля шапки; Табличні частини; Права; Перевірки при записі і проведенні).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, getdate

from hivefirm.assets import lease_state
from hivefirm.assets.doctype.rent_accrual import rent_accrual_form as form  # noqa: F401  registers the reactions
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НО"


class RentAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НО-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        super().validate()
        self.check_month_end()
        self.check_rows()
        if posting.period_locked(self):
            frappe.throw(_("Cannot edit locked period"))

    def _check_before_post(self):
        super()._check_before_post()
        if not self.get("leases"):
            frappe.throw(_("Додайте договори оренди"))

    def check_month_end(self):
        if self.posting_date and getdate(self.posting_date) != form.month_end(self.posting_date):
            frappe.throw(_("Оренда нараховується на кінець місяця"))

    def check_rows(self):
        seen = set()
        for row in self.get("leases") or []:
            number, lease = row.idx, row.lease
            if not lease:
                continue
            if not self.lease_fits(lease):
                frappe.throw(_("Рядок {0}: договір {1} не підходить до документа").format(number, lease))
            if lease in seen:
                frappe.throw(_("Рядок {0}: договір {1} вже є в документі").format(number, lease))
            seen.add(lease)
            if not self.posting_date:
                continue
            end_date = frappe.db.get_value("Lease Agreement", lease, "end_date")
            if not lease_state.rented_days(lease, self.posting_date, end_date):
                frappe.throw(_("Рядок {0}: за договором {1} у цьому місяці майна в оренді немає").format(number, lease))
            accrued = lease_state.accrued_in_month(lease, self.posting_date, exclude=self.name)
            if accrued:
                frappe.throw(
                    _("Рядок {0}: оренду за договором {1} за цей місяць уже нараховано документом {2}").format(
                        number, lease, accrued
                    )
                )
            if flt(row.amount) <= 0:
                frappe.throw(_("Рядок {0}: сума має бути більше нуля").format(number))

    def lease_fits(self, lease) -> bool:
        values = frappe.db.get_value(
            "Lease Agreement", lease, ["lease_kind", "organization", "deletion_mark"], as_dict=True
        )
        return bool(
            values
            and values.lease_kind == lease_state.OPERATING
            and values.organization == self.organization
            and not values.deletion_mark
        )
