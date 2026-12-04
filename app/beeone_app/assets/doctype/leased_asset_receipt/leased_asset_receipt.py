# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Leased Asset Receipt document, «Отримання майна в оренду» (MAI-019, MAI-020).

Source of truth: docs/майно/отримання-в-оренду.md. Header behavior is in leased_asset_receipt_form.py.
MAI-021 adds the movements («Управлінський» УП-ОР-1 / УП-ОР-2 of the finance lease; the register «Майно» is not written)
and the check on cancelling. The accounting entries ОР-1, ФЛ-1, ФЛ-2 are BUH-222, BUH-223.
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, formatdate, get_first_day, getdate

from beeone_app.assets import lease_state
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Leased Asset Receipt"
DEFAULT_PREFIX = "ОО"
FINANCE = "finance"
MANAGEMENT_ENTRY = "Management Entry"


def ensure_movement_registers():
    """Declare «Management Entry» among the registers of the document (idempotent; keeps the other registers)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", MANAGEMENT_ENTRY):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    if MANAGEMENT_ENTRY in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, list(current) + [MANAGEMENT_ENTRY])


def on_doctype_update():
    ensure_movement_registers()


class LeasedAssetReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()

    def before_cancel(self):
        later = self.later_document()
        if later:
            frappe.throw(
                _("За договором {0} є пізніші документи: {1}. Спершу скасуйте їх").format(self.lease, later),
                frappe.ValidationError,
            )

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
        from beeone_app.assets.doctype.leased_asset_receipt.leased_asset_receipt_form import lease_values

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

    # ------------------------------------------------------------ movements and cancelling

    def later_document(self):
        """The name of a posted later document of the lease that forbids cancelling, or None.

        Operating: a rent accrual for the month of receipt or later, a return. Finance: an accrual on the finance
        lease, an acceptance of the asset."""
        if self.operation_kind == FINANCE:
            found = frappe.db.get_value(
                "Lease Interest Accrual", {"lease": self.lease, "docstatus": 1}, "name", order_by="posting_date, name"
            )
            if found:
                return found
            asset = frappe.db.get_value("Lease Agreement", self.lease, "asset")
            if not asset:
                return None
            rows = frappe.db.sql(
                """select a.name from "tabAsset Acquisition" a
                join "tabAsset Acquisition Item" i on i.parent = a.name and i.parenttype = 'Asset Acquisition'
                where i.asset = %s and a.docstatus = 1 order by a.posting_date, a.name limit 1""",
                (asset,),
            )
            return rows[0][0] if rows else None
        rows = frappe.db.sql(
            """select a.name from "tabRent Accrual" a
            join "tabRent Accrual Row" r on r.parent = a.name and r.parenttype = 'Rent Accrual'
            where r.lease = %s and a.docstatus = 1 and a.posting_date >= %s order by a.posting_date, a.name limit 1""",
            (self.lease, get_first_day(getdate(self.posting_date))),
        )
        if rows:
            return rows[0][0]
        return frappe.db.get_value(
            "Leased Asset Return", {"lease": self.lease, "docstatus": 1}, "name", order_by="posting_date, name"
        )

    def make_movements(self) -> dict:
        """No «Майно» record (only the acceptance writes it); «Управлінський» for the finance lease."""
        return {MANAGEMENT_ENTRY: self._management_entries()}

    def _management_entries(self) -> list[dict]:
        """УП-ОР-1: Дт 60 (as УП-ПОМ-2 credits) Кт 36 (lessor; contract) on `amount`; УП-ОР-2: Дт 34 (ПДВ) Кт 36 on
        `vat_amount`, if > 0. The operating lease has no management entries."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

        if self.operation_kind != FINANCE:
            return []
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        lessor = frappe.db.get_value("Lease Agreement", self.lease, ["counterparty", "contract"], as_dict=True)
        creditor = (lessor.counterparty, lessor.contract)
        result = []
        if flt(self.amount) > 0:
            result.append(
                _entry(self, chart, "60", "36", float(flt(self.amount, 2)), "УП-ОР-1 Отримання майна у фінансову оренду",
                    credit_values=creditor)
            )
        if flt(self.vat_amount) > 0:
            result.append(
                _entry(self, chart, "34", "36", float(flt(self.vat_amount, 2)), "УП-ОР-2 ПДВ лізингодавця",
                    debit_values=("vat",), credit_values=creditor)
            )
        return result


# ------------------------------------------------------------ create on the basis (MAI-022)


@frappe.whitelist()
def make_receipt_from_lease(source_name):
    """Lease Agreement → Leased Asset Receipt: organization, lease, kind and value of the lease."""
    from beeone_app.assets.doctype.leased_asset_receipt.leased_asset_receipt_form import lease_values

    frappe.has_permission(DOCTYPE, "create", throw=True)
    lease = frappe.get_doc("Lease Agreement", source_name)
    doc = frappe.new_doc(DOCTYPE)
    doc.organization = lease.organization
    doc.lease = lease.name
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for field, value in lease_values(lease.name).items():
        doc.set(field, value)
    return doc


def _posted_receipt(source_name, kind):
    receipt = frappe.get_doc(DOCTYPE, source_name)
    if receipt.docstatus != 1:
        frappe.throw(_("Отримання майна в оренду не проведено"))
    if (receipt.operation_kind == FINANCE) != (kind == FINANCE):
        frappe.throw(
            _("Прийняття до обліку створюється з фінансового отримання")
            if kind == FINANCE
            else _("Повернення створюється з операційного отримання")
        )
    return receipt


@frappe.whitelist()
def make_asset_acquisition(source_name):
    """Finance receipt → Asset Acquisition «Із капітальних інвестицій»: the asset of the lease at `amount`
    (`amount + vat_amount` when the organization is not a VAT payer)."""
    from beeone_app.company.policy import is_vat_payer

    frappe.has_permission("Asset Acquisition", "create", throw=True)
    receipt = _posted_receipt(source_name, FINANCE)
    cost = flt(receipt.amount, 2)
    if not is_vat_payer(receipt.organization, receipt.posting_date):
        cost = flt(cost + flt(receipt.vat_amount), 2)
    doc = frappe.new_doc("Asset Acquisition")
    doc.organization = receipt.organization
    doc.operation_kind = "from_investments"
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    row = {"cost": cost, "qty": 1}
    asset = frappe.db.get_value("Lease Agreement", receipt.lease, "asset")
    if asset:
        row["asset"] = asset
    doc.append("assets", row)
    doc.total_cost = cost
    return doc


@frappe.whitelist()
def make_return(source_name):
    """Operating receipt → Leased Asset Return: organization, lease, value."""
    frappe.has_permission("Leased Asset Return", "create", throw=True)
    receipt = _posted_receipt(source_name, "operating")
    doc = frappe.new_doc("Leased Asset Return")
    doc.organization = receipt.organization
    doc.lease = receipt.lease
    doc.amount = receipt.amount
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc
