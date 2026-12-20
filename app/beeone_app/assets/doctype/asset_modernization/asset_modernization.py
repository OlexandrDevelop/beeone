# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Asset Modernization document, «Модернізація майна» (MAI-052): structure, numbering, rights.

MAI-053 adds algorithm А1 (the amount from the capital investments of the asset) and the checks on writing and
posting of docs/майно/модернізація-майна.md. MAI-054 adds the movements («Рухи по регістрах») and the check on
cancelling: «Майно» (receipt of `cost`), «Параметри амортизації» (new record from the first day of the next month),
the management entry УП-МД-1. The accounting entry МД-1 is BUH-225.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Modernization"
DEFAULT_PREFIX = "МД"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
# capital investments account by the group of the asset: 152 fixed assets, 153 low-value, 154 intangible
INVESTMENT_ACCOUNTS = {"low_value": "153", "intangible": "154"}
DEFAULT_INVESTMENT_ACCOUNT = "152"
PRECISION = 2
ASSET_BALANCE = "Asset Balance"
MANAGEMENT_ENTRY = "Management Entry"
PARAMS = "Asset Depreciation Params"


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
    from beeone_app.ledger.policy import ledger_enabled_on

    return bool(ledger_enabled_on(organization, day))


def investment_balance(organization, asset, day) -> float:
    """А1: the debit balance of 152 / 153 / 154 by the subconto «Необоротні активи» = `asset` on the date; 0 when
    the organization keeps no accounting."""
    if not (organization and asset and has_ledger(organization, day)):
        return 0.0
    from beeone_app.ledger import queries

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
    from beeone_app.assets.doctype.depreciation.depreciation import commissioning_date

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


def ensure_movement_registers():
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    wanted = [name for name in (ASSET_BALANCE, MANAGEMENT_ENTRY) if frappe.db.exists("Register", name)]
    current = meta.movement_registers(DOCTYPE)
    wanted += [name for name in current if name not in wanted]
    if current == wanted or ASSET_BALANCE not in wanted:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


def params_start(day):
    """The first day of the month after `day`."""
    day = getdate(day)
    return day.replace(year=day.year + 1, month=1, day=1) if day.month == 12 else day.replace(month=day.month + 1, day=1)


def later_document(doc):
    """The name of a posted depreciation (of a later month), revaluation or disposal of the asset after the document."""
    day = _day(doc.posting_date)
    month = day.replace(day=1)
    moment = (day, _get(doc, "posting_time") or "00:00:00")
    found = frappe.db.sql(
        """select d.name from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
            where d.docstatus = 1 and d.organization = %(o)s and r.asset = %(a)s and d.period_month > %(m)s
        union all
        select name from "tabAsset Revaluation"
            where docstatus = 1 and organization = %(o)s and asset = %(a)s
                and (posting_date, posting_time) > (%(d)s, %(t)s)
        union all
        select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
                and (d.posting_date, d.posting_time) > (%(d)s, %(t)s)
        limit 1""",
        {"o": doc.organization, "a": doc.asset, "m": month, "d": moment[0], "t": moment[1]},
    )
    return found[0][0] if found else None


class AssetModernization(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_cancel(self):
        later = later_document(self)
        if later:
            frappe.throw(
                _("Для активу {0} є пізніші документи: {1}").format(self.asset, later), frappe.ValidationError
            )

    def make_movements(self) -> dict:
        from beeone_app.assets import asset_movements as movements

        amount = movements.money(self.amount)
        department, responsible = movements.current_dimensions(self, self.asset)
        balance = [movements._asset_row(self, 1, self.asset, department, responsible, amount, movements.ZERO, 0, "receipt")]
        return {ASSET_BALANCE: balance, MANAGEMENT_ENTRY: self._management_entries(amount)}

    def _management_entries(self, amount) -> list[dict]:
        """УП-МД-1: Дт 40 (майно) Кт 45 (capital investments) on the amount."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

        if not amount:
            return []
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        return [_entry(self, chart, "40", "45", float(amount), "Модернізація майна", debit_values=(self.asset,))]

    def _post_movements(self):
        super()._post_movements()
        self._write_params()

    def _unpost_movements(self):
        super()._unpost_movements()
        self._remove_params()

    def _write_params(self):
        """A new record of «Параметри амортизації» from the first day of the next month: the term from the document,
        the other parameters from the slice on the date."""
        months = int(self.new_useful_life_months or 0)
        if months <= 0:
            return
        from beeone_app.assets.doctype.depreciation.depreciation import parameters

        valid_from = params_start(self.posting_date)
        current = parameters(self.organization, self.asset, valid_from)
        self._remove_params()
        values = {key: value for key, value in current.items() if value is not None}
        values["useful_life_months"] = months
        values["restart_term"] = 1
        non_production = frappe.db.get_value(
            PARAMS,
            {"organization": self.organization, "asset": self.asset, "valid_from": ("<=", valid_from)},
            "non_production",
            order_by="valid_from desc",
        )
        if non_production:
            values["non_production"] = non_production
        frappe.get_doc(
            {"doctype": PARAMS, "valid_from": valid_from, "organization": self.organization, "asset": self.asset, **values}
        ).insert(ignore_permissions=True)

    def _remove_params(self):
        from beeone_app.assets import asset_movements as movements

        movements.remove_params(self.organization, self.asset, params_start(self.posting_date))

    def validate(self):
        self._check_values()
        self._check_asset()
        self._check_period_open()
        self._check_depreciation()
        self._check_amount()

    def before_submit(self):
        ensure_movement_registers()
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
