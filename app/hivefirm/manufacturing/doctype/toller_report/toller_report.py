# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Toller Report document (VYR-017, VYR-018): structure, numbering and checks.

Field behaviour is in toller_report_form.py. Posting and register movements are added by later tasks.
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗД"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations",)


class TollerReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_contract()
        self.check_processing_fee()
        self.check_quantities()
        self.check_received_materials()

    def before_submit(self):
        if not self.get("products") or not self.get("materials_used"):
            frappe.throw(_("Заповніть таблиці „Готова продукція“ і „Витрачена сировина“"))

    def check_contract(self):
        """«Договір {д} не належить замовнику {к}»."""
        if not self.contract:
            return
        owner = frappe.db.get_value("Counterparty Contract", self.contract, "counterparty")
        if owner != self.counterparty:
            frappe.throw(
                _("Договір {0} не належить замовнику {1}").format(
                    frappe.bold(self.contract), frappe.bold(_title("Counterparty", "counterparty_name", self.counterparty))
                )
            )

    def check_processing_fee(self):
        if flt(self.processing_fee) < 0:
            frappe.throw(_("Вартість переробки не може бути від'ємною"))

    def check_quantities(self):
        for table in ("products", "materials_used"):
            for row in self.get(table) or []:
                if flt(row.quantity) <= 0:
                    frappe.throw(_("Рядок {0}: кількість має бути більшою за нуль").format(row.idx))

    def check_received_materials(self):
        """The quantity written off does not exceed the raw material received from the customer (balance of 022)."""
        from hivefirm.manufacturing.doctype.toller_report.toller_report_form import received_balances

        written_off = {}
        for row in self.get("materials_used") or []:
            written_off[row.item] = written_off.get(row.item, 0) + flt(row.quantity, 3)
        if not written_off:
            return
        balances = received_balances(self)
        for item, quantity in written_off.items():
            received = flt(balances.get(item, {}).get("quantity"), 3)
            if quantity > received:
                frappe.throw(
                    _("Сировини {0} замовника {1} прийнято {2}, списується {3}").format(
                        _title("Item", "item_name", item),
                        _title("Counterparty", "counterparty_name", self.counterparty),
                        _number(received),
                        _number(quantity),
                    )
                )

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


def _number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")
