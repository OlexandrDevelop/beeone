# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Leased Asset Receipt document, «Отримання майна в оренду» (MAI-019, MAI-020).

Source of truth: docs/майно/отримання-в-оренду.md. Header behavior is in leased_asset_receipt_form.py;
movements are not implemented here (MAI-021).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, formatdate, getdate

from hivefirm.assets import lease_state
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Leased Asset Receipt"
DEFAULT_PREFIX = "ОО"
FINANCE = "finance"


class LeasedAssetReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        super().validate()
        self.fill_from_lease()
        self.check_date()
        self.check_organization()
        self.check_amount()
        if posting.period_locked(self):
            frappe.throw(_("Cannot edit locked period"))

    def _check_before_post(self):
        super()._check_before_post()
        self.fill_from_lease()
        self.check_organization()
        self.check_amount()
        self.check_previous_receipt()
        if self.operation_kind == FINANCE:
            self.check_asset_accepted()

    # ------------------------------------------------------------ checks

    def fill_from_lease(self):
        """`operation_kind` follows the lease; the finance amount is the recognised value (read-only)."""
        if not self.lease:
            return
        from hivefirm.assets.doctype.leased_asset_receipt.leased_asset_receipt_form import lease_values

        values = lease_values(self.lease)
        self.operation_kind = values["operation_kind"]
        if self.operation_kind == FINANCE or self.is_new() and not flt(self.amount):
            self.amount = values["amount"]
        if self.operation_kind != FINANCE:
            self.vat_amount = 0

    def check_date(self):
        if not self.lease or not self.posting_date:
            return
        start = frappe.db.get_value("Lease Agreement", self.lease, "start_date")
        if start and getdate(self.posting_date) < getdate(start):
            frappe.throw(_("Дата отримання раніше початку оренди {0}").format(formatdate(start, "dd.MM.yyyy")))

    def check_organization(self):
        if self.lease and frappe.db.get_value("Lease Agreement", self.lease, "organization") != self.organization:
            frappe.throw(_("Договір оренди {0} належить іншій організації").format(self.lease))

    def check_amount(self):
        if self.lease and flt(self.amount) <= 0:
            frappe.throw(_("У договорі {0} не вказано вартість об'єкта").format(self.lease))
        if flt(self.vat_amount) < 0:
            frappe.throw(_("ПДВ не може бути від'ємним"))

    def check_previous_receipt(self):
        if self.operation_kind == FINANCE:
            other = frappe.db.get_value(
                DOCTYPE, {"lease": self.lease, "docstatus": 1, "name": ["!=", self.name]}, "name"
            )
            if other:
                frappe.throw(_("Майно за договором {0} вже отримано: {1}").format(self.lease, other))
        elif lease_state.open_receipt(self.lease, exclude=self.name):
            frappe.throw(_("Майно за договором {0} вже отримано і ще не повернено").format(self.lease))

    def check_asset_accepted(self):
        asset = frappe.db.get_value("Lease Agreement", self.lease, "asset")
        if not asset:
            return
        accepted = frappe.db.sql(
            """select 1 from "tabAsset Acquisition" a
            join "tabAsset Acquisition Item" i on i.parent = a.name and i.parenttype = 'Asset Acquisition'
            where i.asset = %s and a.docstatus = 1 limit 1""",
            (asset,),
        )
        if accepted:
            frappe.throw(_("Майно {0} уже прийнято до обліку").format(asset))
