# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Asset Impairment document, «Зменшення (відновлення) корисності необоротних активів» (T-2869).

Source of truth: docs/майно/зменшення-корисності.md (алгоритми А1…А3, «Перевірки», «Рухи по регістрах»); П(С)БО 28.
The calculation of a row is in beeone_app/assets/impairment.py, the accounting rules ЗК-1…ЗК-4 are in
beeone_app/ledger/postings/asset_impairment.py. The loss raises the accumulated depreciation of the register «Майно» (the
cost stays; an asset without a depreciation account, land, lowers the cost), the reversal lowers it. After the posting
the straight line is restarted from the next month on the new carrying amount over the rest of the term (п. 15, 18).
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate

from beeone_app.assets import impairment
from beeone_app.assets.doctype.asset_revaluation.asset_revaluation import MONTHS, ONCE_METHODS
from beeone_app.core.document import BeeOneDocument, reflects_in_management
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Impairment"
TABLE = "assets"
ASSET_BALANCE = "Asset Balance"
PARAMS = "Asset Depreciation Params"
DEFAULT_PREFIX = "ЗК"
NO_DEPRECIATION = "none"
RESTARTED_METHOD = "straight_line"


def ensure_movement_registers():
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    wanted = [name for name in (ASSET_BALANCE,) if frappe.db.exists("Register", name)]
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
    return add_months(getdate(day).replace(day=1), 1)


def later_document(doc, asset):
    """The name of a posted depreciation (of a later month), modernization, revaluation, impairment or disposal of the asset
    after the document."""
    day = getdate(doc.posting_date)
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
            where docstatus = 1 and organization = %(o)s and asset = %(a)s
                and (posting_date, posting_time) > (%(d)s, %(t)s)
        union all
        select d.name from "tabAsset Impairment Item" i join "tabAsset Impairment" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s and d.name != %(n)s
                and (d.posting_date, d.posting_time) > (%(d)s, %(t)s)
        union all
        select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
                and (d.posting_date, d.posting_time) > (%(d)s, %(t)s)
        limit 1""",
        {"o": doc.organization, "a": asset, "m": day.replace(day=1), "d": moment[0], "t": moment[1], "n": doc.name or ""},
    )
    return found[0][0] if found else None


class AssetImpairment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()
        self.check_later_documents()

    def before_cancel(self):
        for row in self.get(TABLE) or []:
            later = later_document(self, row.asset)
            if later:
                frappe.throw(_("Для активу {0} є пізніші документи: {1}").format(row.asset, later), frappe.ValidationError)

    # ------------------------------------------------------------ movements and the depreciation parameters

    def make_movements(self) -> dict:
        from beeone_app.assets import asset_movements as movements
        from beeone_app.ledger.postings.assets import asset_accounts

        rows = []
        for no, row in enumerate(self.get(TABLE) or [], 1):
            loss, recovery = impairment.money(row.impairment_loss), impairment.money(row.recovery)
            if not (loss or recovery):
                continue
            department, responsible = movements.current_dimensions(self, row.asset)
            direction = "receipt" if loss else "expense"
            amount = loss or recovery
            if asset_accounts(row.asset)[1]:
                values = (0, amount)
            else:
                # an asset without a depreciation account (land): the loss lowers the cost
                values = (amount, 0)
                direction = "expense" if loss else "receipt"
            rows.append(movements._asset_row(self, no, row.asset, department, responsible, *values, 0, direction))
        return {ASSET_BALANCE: rows}

    def _post_movements(self):
        super()._post_movements()
        if not reflects_in_management(self):
            return  # the register «Майно» is not written, so the depreciation base stays
        for row in self.get(TABLE) or []:
            if impairment.money(row.impairment_loss) or impairment.money(row.recovery):
                self._write_params(row.asset)

    def _unpost_movements(self):
        super()._unpost_movements()
        from beeone_app.assets import asset_movements as movements

        for row in self.get(TABLE) or []:
            movements.remove_params(self.organization, row.asset, params_start(self.posting_date))

    def _write_params(self, asset):
        """A record of «Параметри амортизації» from the first day of the next month with a restarted term: the straight line
        spreads the carrying amount after the document over the rest of the useful life (П(С)БО 28 п. 15, 18)."""
        from beeone_app.assets import asset_movements as movements
        from beeone_app.assets.doctype.depreciation import depreciation as dep

        valid_from = params_start(self.posting_date)
        movements.remove_params(self.organization, asset, valid_from)
        current = dep.parameters(self.organization, asset, valid_from)
        if current.get("depreciation_method") != RESTARTED_METHOD or dep.is_suspended(self.organization, asset, valid_from):
            return
        months = int(current.get("useful_life_months") or 0)
        commissioned = dep.commissioning_date(self.organization, asset, valid_from)
        if months <= 0 or not commissioned:
            return
        first_month = add_months(dep.month_start(commissioned), 1)
        restarted = dep.term_start(self.organization, asset, valid_from)
        term_from = restarted if restarted and restarted > first_month else first_month
        remaining = max(months - max(dep.months_between(term_from, valid_from), 0), 1)
        values = {key: value for key, value in current.items() if value is not None}
        values.update(useful_life_months=remaining, restart_term=1)
        non_production = frappe.db.get_value(
            PARAMS, {"organization": self.organization, "asset": asset, "valid_from": ("<=", valid_from)},
            "non_production", order_by="valid_from desc",
        )
        if non_production:
            values["non_production"] = non_production
        frappe.get_doc(
            {"doctype": PARAMS, "valid_from": valid_from, "organization": self.organization, "asset": asset, **values}
        ).insert(ignore_permissions=True)

    # ------------------------------------------------------------ validation

    def validate(self):
        self.check_rows_present()
        for row in self.get(TABLE) or []:
            self.check_asset(row)
            self.check_date(row)
        self.check_unique_assets()
        for row in self.get(TABLE) or []:
            self.recalculate(row)
        self.total_loss = flt(sum(flt(r.impairment_loss) for r in self.get(TABLE) or []))
        self.total_recovery = flt(sum(flt(r.recovery) for r in self.get(TABLE) or []))

    def check_rows_present(self):
        if not self.get(TABLE):
            frappe.throw(_("Додайте хоча б один актив"), frappe.ValidationError)

    def check_unique_assets(self):
        seen = set()
        for row in self.get(TABLE) or []:
            if row.asset in seen:
                frappe.throw(_("Актив {0} повторюється в таблиці").format(row.asset), frappe.ValidationError)
            seen.add(row.asset)

    def check_asset(self, row):
        asset = frappe.db.get_value("Fixed Asset", row.asset, ["asset_state", "asset_group", "depreciation_method"], as_dict=True)
        if not asset:
            frappe.throw(_("Актив {0} не знайдено").format(row.asset), frappe.ValidationError)
        if asset.asset_state == "disposed":
            frappe.throw(_("Актив {0} уже вибув").format(row.asset), frappe.ValidationError)
        if asset.asset_state != "in_use":
            frappe.throw(_("Актив {0} не прийнято до обліку").format(row.asset), frappe.ValidationError)
        if impairment.money(row.recoverable_amount) < 0:
            frappe.throw(_("Сума очікуваного відшкодування не може бути від'ємною"), frappe.ValidationError)

    def check_date(self, row):
        accepted = frappe.db.sql(
            """select min(a.posting_date) from "tabAsset Acquisition" a
            join "tabAsset Acquisition Item" i on i.parent = a.name
            where a.docstatus = 1 and a.organization = %s and i.asset = %s""",
            (self.organization, row.asset),
        )[0][0]
        if accepted and getdate(self.posting_date) < getdate(accepted):
            frappe.throw(_("Дата документа раніше за дату прийняття активу до обліку"), frappe.ValidationError)
        method = frappe.db.get_value("Fixed Asset", row.asset, "depreciation_method")
        if method in (NO_DEPRECIATION, *ONCE_METHODS):
            return
        month = getdate(self.posting_date).replace(day=1)
        accrued = frappe.db.sql(
            """select 1 from "tabDepreciation" d join "tabDepreciation Row" r on r.parent = d.name
            where d.docstatus = 1 and d.organization = %s and d.period_month = %s and r.asset = %s limit 1""",
            (self.organization, month, row.asset),
        )
        if not accrued:
            frappe.throw(
                _("Спочатку нарахуйте амортизацію за {0} (актив {1})").format(f"{MONTHS[month.month - 1]} {month.year}", row.asset),
                frappe.ValidationError,
            )

    def check_later_documents(self):
        """A later depreciation would be accrued on the carrying amount before the document."""
        for row in self.get(TABLE) or []:
            later = later_document(self, row.asset)
            if later:
                frappe.throw(_("Для активу {0} є пізніші документи: {1}").format(row.asset, later), frappe.ValidationError)

    def recalculate(self, row):
        """A1: the balances of the register «Майно» at the end of the document day and the loss or the reversal."""
        cost, depreciation = impairment.balances(self, row.asset)
        if not (cost or depreciation):
            frappe.throw(_("Актив {0} не має вартості на дату документа").format(row.asset), frappe.ValidationError)
        row.cost, row.depreciation = flt(cost), flt(depreciation)
        row.carrying_amount = flt(cost - depreciation)
        result = impairment.split(self, row.asset, cost - depreciation, row.recoverable_amount)
        row.impairment_loss, row.recovery = flt(result["loss"]), flt(result["recovery"])
        if not (row.impairment_loss or row.recovery):
            frappe.throw(
                _("Актив {0}: сума очікуваного відшкодування дорівнює балансовій вартості або немає втрати для відновлення").format(
                    row.asset
                ),
                frappe.ValidationError,
            )
