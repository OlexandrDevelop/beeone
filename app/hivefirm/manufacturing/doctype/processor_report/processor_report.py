# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Processor Report document (VYR-013, VYR-014): structure, numbering and checks.

Field behaviour is in processor_report_form.py. The balance of the raw material is controlled by the register
«Запаси» at posting; posting and register movements are added by later tasks.
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗП"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations",)


class ProcessorReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_contract()
        self.check_warehouses()
        self.check_processing_fee()
        self.check_quantities()
        self.check_distribution_base()

    def before_submit(self):
        if not self.get("products") or not self.get("materials_used"):
            frappe.throw(_("Заповніть таблиці „Продукція“ і „Витрачена сировина“"))

    def check_contract(self):
        """«Договір {д} не належить переробнику {к}»."""
        if not self.contract:
            return
        owner = frappe.db.get_value("Counterparty Contract", self.contract, "counterparty")
        if owner != self.counterparty:
            frappe.throw(
                _("Договір {0} не належить переробнику {1}").format(
                    frappe.bold(self.contract), frappe.bold(_title("Counterparty", "counterparty_name", self.counterparty))
                )
            )

    def check_warehouses(self):
        """«Склад {с} належить іншій організації»."""
        for field in ("warehouse", "processor_warehouse"):
            unit = self.get(field)
            owner = frappe.db.get_value("Business Unit", unit, "organization") if unit else None
            if owner and owner != self.organization:
                frappe.throw(_("Склад {0} належить іншій організації").format(frappe.bold(unit)))

    def check_processing_fee(self):
        if flt(self.processing_fee) < 0:
            frappe.throw(_("Вартість переробки не може бути від'ємною"))

    def check_quantities(self):
        for table in ("products", "materials_used"):
            for row in self.get(table) or []:
                if flt(row.quantity) <= 0:
                    frappe.throw(_("Рядок {0}: кількість має бути більшою за нуль").format(row.idx))

    def check_distribution_base(self):
        """Σ of `distribution_base` of the products is above zero."""
        rows = self.get("products") or []
        if rows and sum(flt(row.distribution_base) for row in rows) <= 0:
            frappe.throw(_("Вкажіть базу розподілу собівартості"))

    def onload(self):
        """The VAT payer flag of the organization policy on the posting date: `vat_amount` is visible for it."""
        vat_payer = None
        if self.organization:
            vat_payer = frappe.db.get_value(
                "Accounting Policy",
                {"organization": self.organization, "valid_from": ["<=", self.posting_date or frappe.utils.today()]},
                "vat_payer",
                order_by="valid_from desc",
            )
        self.set_onload("vat_payer", bool(vat_payer))
        for option in FUNCTIONAL_OPTIONS:
            self.set_onload(option, bool(frappe.db.get_single_value("HiveFirm Settings", option)))


def _title(doctype, field, name):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name
