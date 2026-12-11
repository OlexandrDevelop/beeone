# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Contract catalog."""

import frappe
from frappe import _

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.counterparties import contract_warnings, contracts, credit_lines, roles, usage
from beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract_form import (
    COMMISSION_AGENT,
    CONSIGNOR,
    SUPPLIER,
    can_change_credit_limit,
    clear_hidden_fields,
    form_state,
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
LIMITED_MARK_ROLES = {"Менеджер з продажу", PURCHASER}
LOCKED_BY_DOCUMENTS = (
    ("counterparty", "контрагента"),
    ("organization", "організацію"),
    ("contract_kind", "вид"),
)
WIDER_ROLES = {"Адміністратор", "Керівник", "Менеджер з продажу", "System Manager"}


class CounterpartyContract(BeeOneCatalog):
    """Flat catalog of contracts owned by a counterparty."""

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        mark = self.deletion_mark
        allowed = self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()
        if allowed:
            self.deletion_mark = mark

    def _check_deletion_mark_permission(self):
        """Only roles with permlevel-1 write access may change deletion_mark.

        Sales managers and purchasers may do it for a contract without documents.
        Returns True when the change is allowed by that exception (the base class would reset it).
        """
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return False
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        if int(self.deletion_mark or 0) == before:
            return False
        if 1 in self.meta.get_permlevel_access("write"):
            return False
        if LIMITED_MARK_ROLES & set(frappe.get_roles()):
            if self.is_new() or not usage.has_documents(self.name):
                return True
            frappe.throw(
                _("Немає права позначати на видалення договір, за яким є документи"), frappe.PermissionError
            )
        else:
            frappe.throw(
                _("No permission to set the deletion mark of a contract"),
                frappe.PermissionError,
            )
        return False

    def _keep_credit_limit(self):
        """Only roles with the right to change the debt limit may change it; others keep the stored value."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator" or can_change_credit_limit():
            return
        before = 0 if self.is_new() else frappe.db.get_value(self.doctype, self.name, "credit_limit")
        self.credit_limit = before or 0
        credit_lines.keep_lines(self)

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
        self._check_usage_locks()
        clear_hidden_fields(self)
        self._check_prices_and_account()
        self._warn()
        days = self.payment_term_days
        if days is not None and not 0 <= int(days) <= MAX_PAYMENT_TERM_DAYS:
            frappe.throw(_("Payment term must be between 0 and {0} days").format(MAX_PAYMENT_TERM_DAYS))
        # T-2779: the credit lines by currency and the payment terms; the legacy fields are computed (А5)
        credit_lines.validate_lines(self)
        credit_lines.sync_legacy(self)

    def _warn(self):
        for text in contract_warnings.contract_warnings(self):
            frappe.msgprint(text, indicator="orange")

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
        from beeone_app.company.settings import is_enabled

        if not is_enabled(option):
            frappe.throw(_("Комісійна торгівля не ввімкнена"))
        if not 0 <= (self.commission_percent or 0) <= 100:
            frappe.throw(_("Винагорода має бути від 0 до 100 %"))

    def _check_prices_and_account(self):
        """Price types and the bank account must be usable and belong to the counterparty of the contract."""
        if self.price_type:
            row = frappe.db.get_value("Price Type", self.price_type, ["disabled", "for_sale"], as_dict=True)
            if not row or row.disabled or not row.for_sale:
                frappe.throw(_("Вид цін „{0}“ не призначений для продажу").format(self.price_type))
        if self.counterparty_price_type:
            row = frappe.db.get_value(
                "Counterparty Price Type", self.counterparty_price_type, ["counterparty", "disabled"], as_dict=True
            )
            if not row or row.counterparty != self.counterparty:
                frappe.throw(
                    _("Вид цін „{0}“ не належить контрагенту „{1}“").format(
                        self.counterparty_price_type, self.counterparty
                    )
                )
        if self.discount_type and frappe.db.get_value("Discount Type", self.discount_type, "disabled"):
            frappe.throw(_("Вид знижки „{0}“ позначений на видалення").format(self.discount_type))
        if self.counterparty_bank_account:
            account = frappe.db.get_value(
                "Bank Account",
                self.counterparty_bank_account,
                ["owner_type", "owner", "currency", "title"],
                as_dict=True,
            )
            if not account or account.owner_type != "counterparty" or account.owner != self.counterparty:
                frappe.throw(
                    _("Банківський рахунок „{0}“ не належить контрагенту „{1}“").format(
                        (account and account.title) or self.counterparty_bank_account, self.counterparty
                    )
                )
            if account.currency != self.settlement_currency:
                frappe.msgprint(_("Валюта рахунку відрізняється від валюти розрахунків договору"))

    def _check_currency(self):
        from beeone_app.company.settings import get_setting, is_enabled

        if not is_enabled("use_multi_currency") and self.settlement_currency != get_setting("accounting_currency"):
            frappe.throw(_("Облік у валютах не ввімкнено"))

    def _check_usage_locks(self):
        """After the first save the owner, organization, kind and currency are locked by documents and movements."""
        if self.is_new():
            return
        before = frappe.db.get_value(
            self.doctype,
            self.name,
            ["counterparty", "organization", "contract_kind", "settlement_currency", "settlement_mode"],
            as_dict=True,
        )
        if not before:
            return
        changed = [(f, w) for f, w in LOCKED_BY_DOCUMENTS if self.get(f) != before[f]]
        if changed and usage.has_documents(self.name):
            frappe.throw(_("За договором є документи — змінити {0} неможливо").format(changed[0][1]))
        if self.settlement_currency != before.settlement_currency and usage.has_settlement_movements(self.name):
            frappe.throw(_("За договором є розрахунки — змінити валюту неможливо"))
        if self.settlement_mode != before.settlement_mode and usage.has_settlement_movements(self.name):
            frappe.msgprint(_("За договором уже є розрахунки; нові документи вестимуться за новим способом"))

    def after_insert(self):
        self._set_commission_role()
        contracts.set_main_if_empty(self)

    def on_update(self):
        self._set_commission_role()

    def _set_commission_role(self):
        """The first consignor / commission agent contract switches on the flag of the counterparty."""
        role = roles.CONTRACT_KIND_ROLES.get(self.contract_kind)
        if role and not self.deletion_mark:
            roles.ensure_role(self.counterparty, role)

    def on_trash(self):
        """A contract used in documents or registers, or the main contract of its counterparty, cannot be deleted."""
        if frappe.db.get_value("Counterparty", self.counterparty, "main_contract") == self.name:
            frappe.throw(
                _("Договір „{0}“ використовується в „{1}“ — видалення неможливе").format(
                    self.contract_name or self.name, _("Контрагент")
                ),
                frappe.LinkExistsError,
            )
        used = usage.contract_usage(self.name, limit=1)
        if used:
            frappe.throw(
                _("Договір „{0}“ використовується в „{1}“ — видалення неможливе").format(
                    self.contract_name or self.name, used[0][0]
                ),
                frappe.LinkExistsError,
            )


@frappe.whitelist()
def get_form_state(doc):
    """Visibility and read-only fields of the form by the contract kind, the options and the roles."""
    frappe.has_permission("Counterparty Contract", "read", throw=True)
    values = frappe.parse_json(doc) if isinstance(doc, str) else doc
    return form_state(dict(values or {}))
