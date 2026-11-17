# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Contract catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties.doctype.counterparty_contract.counterparty_contract_form import (
    COMMISSION_AGENT,
    CONSIGNOR,
    SUPPLIER,
    can_change_credit_limit,
    clear_hidden_fields,
)

MAX_PAYMENT_TERM_DAYS = 999
REQUIRED = (
    ("counterparty", "Контрагент"),
    ("organization", "Організація"),
    ("contract_kind", "Вид договору"),
    ("contract_date", "Дата договору"),
    ("settlement_currency", "Валюта розрахунків"),
    ("settlement_mode", "Ведення взаєморозрахунків"),
)
COMMISSION_OPTIONS = {COMMISSION_AGENT: "use_commission_out", CONSIGNOR: "use_commission_in"}
PURCHASER = "Закупівельник"
WIDER_ROLES = {"Адміністратор", "Керівник", "Менеджер з продажу", "System Manager"}


class CounterpartyContract(HiveFirmCatalog):
    """Flat catalog of contracts owned by a counterparty."""

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()

    def _check_deletion_mark_permission(self):
        """Only roles with permlevel-1 write access may change deletion_mark."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        if int(self.deletion_mark or 0) == before:
            return
        if 1 not in self.meta.get_permlevel_access("write"):
            frappe.throw(
                _("No permission to set the deletion mark of a contract"),
                frappe.PermissionError,
            )

    def _keep_credit_limit(self):
        """Only roles with the right to change the debt limit may change it; others keep the stored value."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator" or can_change_credit_limit():
            return
        before = 0 if self.is_new() else frappe.db.get_value(self.doctype, self.name, "credit_limit")
        self.credit_limit = before or 0

    def validate(self):
        super().validate()
        self._keep_credit_limit()
        self._check_required()
        self._check_counterparty_is_item()
        self._check_purchaser()
        self._check_valid_until()
        self._check_non_negative()
        self._check_commission()
        self._check_currency()
        clear_hidden_fields(self)
        days = self.payment_term_days
        if days is not None and not 0 <= int(days) <= MAX_PAYMENT_TERM_DAYS:
            frappe.throw(_("Payment term must be between 0 and {0} days").format(MAX_PAYMENT_TERM_DAYS))

    def _check_required(self):
        for field, label in REQUIRED:
            if not self.get(field):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.MandatoryError)

    def _check_counterparty_is_item(self):
        if frappe.db.get_value("Counterparty", self.counterparty, "is_group"):
            frappe.throw(_("„{0}“ — група контрагентів, вибрати можна лише елемент").format(self.counterparty))

    def _check_purchaser(self):
        """A purchaser (without wider roles) creates and changes only contracts with a supplier."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        roles = set(frappe.get_roles())
        if PURCHASER not in roles or roles & WIDER_ROLES:
            return
        before = None if self.is_new() else frappe.db.get_value(self.doctype, self.name, "contract_kind")
        if self.contract_kind != SUPPLIER or before not in (None, SUPPLIER):
            frappe.throw(_("Закупівельник може працювати лише з договорами „З постачальником“"))

    def _check_valid_until(self):
        if self.valid_until and frappe.utils.getdate(self.valid_until) < frappe.utils.getdate(self.contract_date):
            frappe.throw(_("Строк дії договору не може бути раніше дати договору"))

    def _check_non_negative(self):
        if int(self.payment_term_days or 0) < 0:
            frappe.throw(_("Строк оплати не може бути відʼємним"))
        if (self.credit_limit or 0) < 0:
            frappe.throw(_("Ліміт заборгованості не може бути відʼємним"))

    def _check_commission(self):
        option = COMMISSION_OPTIONS.get(self.contract_kind)
        if not option:
            return
        from hivefirm.company.settings import is_enabled

        if not is_enabled(option):
            frappe.throw(_("Комісійна торгівля не ввімкнена"))
        if not 0 <= (self.commission_percent or 0) <= 100:
            frappe.throw(_("Винагорода має бути від 0 до 100 %"))

    def _check_currency(self):
        from hivefirm.company.settings import get_setting, is_enabled

        if not is_enabled("use_multi_currency") and self.settlement_currency != get_setting("accounting_currency"):
            frappe.throw(_("Облік у валютах не ввімкнено"))
