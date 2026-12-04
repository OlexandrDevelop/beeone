# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Revaluation document, «Переоцінка майна» (MAI-056): structure, numbering, rights.

Header behavior (MAI-057): the balances of the register «Майно» at the end of the document day, A1 recalculation (the
calculation itself is in beeone_app/assets/revaluation.py) and the checks of the record. MAI-058 adds the movements
(«Майно», «Управлінський» УП-МП-1 / УП-МП-2) and the check on cancelling. The accounting entries МП-1…МП-4 are BUH-225.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.assets import enums, revaluation
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Revaluation"
ASSET_BALANCE = "Asset Balance"
MANAGEMENT_ENTRY = "Management Entry"
DEFAULT_PREFIX = "ПМ"
ONCE_METHODS = ("once_100", "once_50_50")
NO_DEPRECIATION = "none"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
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


def later_document(doc):
    """The name of a posted depreciation (of a later month), modernization, revaluation or disposal of the asset
    after the document."""
    day = getdate(doc.posting_date)
    month = day.replace(day=1)
    moment = (day, doc.get("posting_time") or "00:00:00")
    found = frappe.db.sql(
        """select d.name from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
            where d.docstatus = 1 and d.organization = %(o)s and r.asset = %(a)s and d.period_month > %(m)s
        union all
        select name from "tabAsset Modernization"
            where docstatus = 1 and organization = %(o)s and asset = %(a)s
                and (posting_date, posting_time) > (%(d)s, %(t)s)
        union all
        select name from "tabAsset Revaluation"
            where docstatus = 1 and organization = %(o)s and asset = %(a)s and name != %(n)s
                and (posting_date, posting_time) > (%(d)s, %(t)s)
        union all
        select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
                and (d.posting_date, d.posting_time) > (%(d)s, %(t)s)
        limit 1""",
        {"o": doc.organization, "a": doc.asset, "m": month, "d": moment[0], "t": moment[1], "n": doc.name or ""},
    )
    return found[0][0] if found else None


class AssetRevaluation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()

    def before_cancel(self):
        later = later_document(self)
        if later:
            frappe.throw(_("Для активу {0} є пізніші документи: {1}").format(self.asset, later), frappe.ValidationError)

    def differences(self):
        """(Δcost, Δdep) of A1."""
        cost = revaluation.money(self.new_cost) - revaluation.money(self.old_cost)
        depreciation = revaluation.money(self.new_depreciation) - revaluation.money(self.old_depreciation)
        return cost, depreciation

    def make_movements(self) -> dict:
        from beeone_app.assets import asset_movements as movements

        cost, depreciation = self.differences()
        department, responsible = movements.current_dimensions(self, self.asset)
        # index > 1 raises cost and wear together, index < 1 lowers both: one direction for the row
        direction = "receipt" if (cost or depreciation) > 0 else "expense"
        balance = [
            movements._asset_row(self, 1, self.asset, department, responsible, abs(cost), abs(depreciation), 0, direction)
        ]
        return {ASSET_BALANCE: balance, MANAGEMENT_ENTRY: self._management_entries(cost, depreciation)}

    def _management_entries(self, cost, depreciation) -> list[dict]:
        """УП-МП-1: Дт 40 Кт 50.1 on Δcost; УП-МП-2: Дт 50.1 Кт 41 on Δdep; negative amounts — the reverse
        correspondence. The whole result goes to 50.1."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

        if not (cost or depreciation):
            return []
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        result = []
        if cost:
            debit, credit = ("40", "50.1") if cost > 0 else ("50.1", "40")
            values = {"debit_values" if cost > 0 else "credit_values": (self.asset,)}
            result.append(_entry(self, chart, debit, credit, float(abs(cost)), "Переоцінка майна: вартість", **values))
        if depreciation:
            debit, credit = ("50.1", "41") if depreciation > 0 else ("41", "50.1")
            values = {"credit_values" if depreciation > 0 else "debit_values": (self.asset,)}
            result.append(
                _entry(self, chart, debit, credit, float(abs(depreciation)), "Переоцінка майна: знос", **values)
            )
        return result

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
