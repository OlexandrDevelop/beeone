# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Modernization document, «Модернізація майна» (MAI-052): structure, numbering, rights.

MAI-053 adds algorithm А1 (the amount from the capital investments of the asset) and the checks on writing and
posting of docs/майно/модернізація-майна.md. The movements are not implemented here (MAI-054).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Asset Modernization"
DEFAULT_PREFIX = "МД"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
# capital investments account by the group of the asset: 152 fixed assets, 153 low-value, 154 intangible
INVESTMENT_ACCOUNTS = {"low_value": "153", "intangible": "154"}
DEFAULT_INVESTMENT_ACCOUNT = "152"
PRECISION = 2


def fmt(value):
    """45000 -> '45 000,00' (thousands separated by a non-breaking space)."""
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _day(value):
    return getdate(value) if value else None


def investment_account(asset) -> str:
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group")
    return INVESTMENT_ACCOUNTS.get(group, DEFAULT_INVESTMENT_ACCOUNT)


def has_ledger(organization, day=None) -> bool:
    if not organization:
        return False
    from hivefirm.ledger.policy import ledger_enabled_on

    return bool(ledger_enabled_on(organization, day))


def investment_balance(organization, asset, day) -> float:
    """А1: the debit balance of 152 / 153 / 154 by the subconto «Необоротні активи» = `asset` on the date; 0 when
    the organization keeps no accounting."""
    if not (organization and asset and has_ledger(organization, day)):
        return 0.0
    from hivefirm.ledger import queries

    total = 0.0
    for row in queries.balance(organization, [investment_account(asset)], day or frappe.utils.today(), levels=(1,)):
        if row["levels"] and row["levels"][0] == asset:
            total += flt(row.get("amount"))
    return round(max(total, 0.0), PRECISION)


def asset_amount(organization, asset, day) -> float:
    return investment_balance(organization, asset, day)


def accepted_date(organization, asset):
    """The date the asset was accepted to the books: the earliest commissioning date of its acceptances, else
    the first record of the register «Майно»."""
    from hivefirm.assets.doctype.depreciation.depreciation import commissioning_date

    found = commissioning_date(organization, asset, None)
    if found:
        return found
    row = frappe.db.sql(
        """select min(posting_date) from "tabAsset Balance" where organization = %s and asset = %s""",
        (organization, asset),
    )[0][0]
    return getdate(row) if row else None


def disposal_document(organization, asset):
    found = frappe.db.sql(
        """select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
        where d.docstatus = 1 and d.organization = %s and i.asset = %s order by d.posting_date desc limit 1""",
        (organization, asset),
    )
    return found[0][0] if found else None


def depreciation_after(organization, asset, day):
    """True when a posted Depreciation of a month after the month of `day` includes the asset."""
    month = day.replace(day=1)
    return bool(
        frappe.db.sql(
            """select 1 from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
            where d.docstatus = 1 and d.organization = %s and r.asset = %s and d.period_month > %s limit 1""",
            (organization, asset, month),
        )
    )


def owned_by(organization, asset) -> bool:
    """The asset belongs to the organization by the register «Майно»."""
    return bool(
        frappe.db.sql(
            """select 1 from "tabAsset Balance" where organization = %s and asset = %s limit 1""",
            (organization, asset),
        )
    )


class AssetModernization(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self._check_values()
        self._check_asset()
        self._check_period_open()
        self._check_depreciation()
        self._check_amount()

    def before_submit(self):
        self._check_asset()
        self._check_period_open()
        self._check_depreciation()
        self._check_amount()

    def before_update_after_submit(self):
        self.before_submit()

    def _check_values(self):
        if flt(self.amount) <= 0:
            frappe.throw(_("Сума модернізації має бути більше нуля"), frappe.ValidationError)
        if (self.new_useful_life_months or 0) < 0:
            frappe.throw(_("Новий строк корисного використання не може бути від'ємним"), frappe.ValidationError)

    def _check_asset(self):
        if not self.asset:
            return
        state = frappe.db.get_value("Fixed Asset", self.asset, "asset_state")
        if state == "disposed":
            document = disposal_document(self.organization, self.asset)
            frappe.throw(_("Актив {0} уже вибув: {1}").format(self.asset, document or ""), frappe.ValidationError)
        if state != "in_use":
            frappe.throw(_("Актив {0} не прийнято до обліку").format(self.asset), frappe.ValidationError)
        accepted = accepted_date(self.organization, self.asset)
        if accepted and _day(self.posting_date) < accepted:
            frappe.throw(_("Дата документа раніше за дату прийняття активу до обліку"), frappe.ValidationError)

    def _check_period_open(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_(PERIOD_MESSAGE), frappe.ValidationError)

    def _check_depreciation(self):
        if not (self.asset and self.posting_date):
            return
        day = _day(self.posting_date)
        if depreciation_after(self.organization, self.asset, day):
            frappe.throw(
                _("Для активу {0} проведено амортизацію за місяць після {1}. Скасуйте її або вкажіть пізнішу дату").format(
                    self.asset, day.strftime("%d.%m.%Y")
                ),
                frappe.ValidationError,
            )

    def _check_amount(self):
        if not self.asset:
            return
        day = _day(self.posting_date)
        balance = investment_balance(self.organization, self.asset, day)
        if flt(self.amount) <= balance:
            return
        message = _("Сума більша за накопичені капітальні інвестиції {0} за активом {1}").format(fmt(balance), self.asset)
        if has_ledger(self.organization, day):
            frappe.throw(message, frappe.ValidationError)
        frappe.msgprint(message, indicator="orange", alert=True)
