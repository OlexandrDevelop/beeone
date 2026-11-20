# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Revaluation document, «Переоцінка майна» (MAI-056): structure, numbering, rights.

Header behavior (MAI-057): the balances of the register «Майно» at the end of the document day, A1 recalculation (the
calculation itself is in hivefirm/assets/revaluation.py) and the checks of the record. Movements are not implemented here.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hivefirm.assets import enums, revaluation
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Asset Revaluation"
DEFAULT_PREFIX = "ПМ"
ONCE_METHODS = ("once_100", "once_50_50")
NO_DEPRECIATION = "none"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


class AssetRevaluation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        super().validate()
        self.check_asset()
        self.check_date()
        self.fill_balances()
        self.check_fair_value()
        self.recalculate()

    # ------------------------------------------------------------ asset and date

    def check_asset(self):
        if not self.asset:
            return
        asset = frappe.db.get_value(
            "Fixed Asset", self.asset, ["asset_group", "depreciation_method", "asset_state"], as_dict=True
        )
        if not asset:
            frappe.throw(_("Актив {0} не знайдено").format(self.asset))
        if asset.asset_state == "disposed":
            frappe.throw(_("Актив {0} уже вибув").format(self.asset))
        if asset.asset_group == "low_value" and asset.depreciation_method in ONCE_METHODS:
            frappe.throw(_("Для актива {0} переоцінка не виконується: МНМА зі списанням вартості одразу").format(self.asset))
        if asset.asset_state != "in_use":
            frappe.throw(_("Актив {0} не в стані «{1}»").format(self.asset, enums.label("asset_state", "in_use")))

    def check_date(self):
        if not (self.asset and self.posting_date):
            return
        accepted = frappe.db.sql(
            """select min(a.posting_date) from "tabAsset Acquisition" a
            join "tabAsset Acquisition Item" i on i.parent = a.name
            where a.docstatus = 1 and a.organization = %s and i.asset = %s""",
            (self.organization, self.asset),
        )[0][0]
        if accepted and getdate(self.posting_date) < getdate(accepted):
            frappe.throw(_("Дата документа раніше за дату прийняття активу до обліку"))
        self.check_depreciation_accrued()

    def check_depreciation_accrued(self):
        method = frappe.db.get_value("Fixed Asset", self.asset, "depreciation_method")
        if method in (NO_DEPRECIATION, *ONCE_METHODS):
            return
        month = getdate(self.posting_date).replace(day=1)
        accrued = frappe.db.sql(
            """select 1 from "tabDepreciation" d join "tabDepreciation Row" r on r.parent = d.name
            where d.docstatus = 1 and d.organization = %s and d.period_month = %s and r.asset = %s limit 1""",
            (self.organization, month, self.asset),
        )
        if not accrued:
            frappe.throw(_("Спочатку нарахуйте амортизацію за {0}").format(f"{MONTHS[month.month - 1]} {month.year}"))

    # ------------------------------------------------------------ balances and A1

    def fill_balances(self):
        """`old_cost`, `old_depreciation`: the balances of the register «Майно» at the end of the document day."""
        if not (self.asset and self.posting_date):
            return
        row = frappe.db.sql(
            """select coalesce(sum(cost), 0), coalesce(sum(depreciation), 0) from "tabAsset Balance"
            where organization = %s and asset = %s and posting_date <= %s
                and not (registrar_type = %s and registrar = %s)""",
            (self.organization, self.asset, getdate(self.posting_date), self.doctype, self.name or ""),
        )[0]
        self.old_cost = flt(revaluation.money(row[0]))
        self.old_depreciation = flt(revaluation.money(row[1]))
        if not (self.old_cost or self.old_depreciation):
            frappe.throw(_("Актив {0} не має вартості на дату переоцінки").format(self.asset))
        if self.fair_value is None or (self.is_new() and not flt(self.fair_value)):
            self.fair_value = flt(self.old_cost - self.old_depreciation)

    def check_fair_value(self):
        if not self.asset:
            return
        if flt(self.fair_value) < 0:
            frappe.throw(_("Справедлива вартість не може бути від'ємною"))
        residual = revaluation.money(self.old_cost) - revaluation.money(self.old_depreciation)
        if residual == 0:
            frappe.throw(_("Залишкова вартість дорівнює нулю: переоцінка не виконується"))
        if revaluation.money(self.fair_value) == residual:
            frappe.throw(_("Справедлива вартість дорівнює залишковій: переоцінка не потрібна"))

    def recalculate(self):
        """A1: the index, the revalued cost and wear."""
        if not self.asset:
            return
        result = revaluation.recalculate(self.old_cost, self.old_depreciation, self.fair_value)
        self.index = flt(result["index"])
        self.new_cost = flt(result["new_cost"])
        self.new_depreciation = flt(result["new_depreciation"])

    def distribution(self) -> dict:
        """A2: the split of the result into 411 / 412, 746 and 975 (for the movements and the print form)."""
        return revaluation.distribution(self)
