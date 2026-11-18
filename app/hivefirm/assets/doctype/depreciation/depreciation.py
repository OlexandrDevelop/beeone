# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Depreciation document, «Нарахування амортизації» (MAI-006): structure, numbering, rights.

MAI-011 adds the monthly algorithms of docs/майно/нарахування-амортизації.md (А1 which assets are depreciated,
А2 the amount of the month) and the register reads they need. MAI-012 adds the checks on writing, posting and
cancelling («Перевірки при записі і проведенні», «Скасування проведення»). Movements are not implemented here.
"""

import math
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_last_day, getdate, nowdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НА"
TABLE = "assets"
CENT = Decimal("0.01")
ZERO = Decimal("0")
# methods that depend on the useful life
TERM_METHODS = ("straight_line", "reducing_balance", "accelerated_reducing", "cumulative")
HEADER_REQUIRED = (("organization", "Організація"), ("period_month", "Місяць нарахування"))
PERIOD_MESSAGE = "Дата документа в закритому періоді"


class Depreciation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self._check_header_required()
        # the server normalizes the month to its first day (the form may send any day)
        self.period_month = month_start(self.period_month)
        self._check_period_month()
        self._check_posting_date()
        self._check_period_open()
        self._check_month_unique()
        self._check_row_assets()
        self._check_row_values()

    def before_submit(self):
        self._check_period_open()
        self._check_month_unique()
        self._check_rows_on_post()

    def before_cancel(self):
        self._check_period_open()
        self._check_next_month()

    def before_update_after_submit(self):
        """Editing a posted document in place (П17) is a repost of the same checks."""
        self._check_period_open()
        self._check_month_unique()
        self._check_rows_on_post()

    def repost(self):
        self._check_period_open()
        self._check_rows_on_post()
        super().repost()

    # ------------------------------------------------------------ checks on writing

    def _check_header_required(self):
        for fieldname, label in HEADER_REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.ValidationError)

    def _check_period_month(self):
        if self.period_month > month_start(nowdate()):
            frappe.throw(_("Місяць нарахування не може бути пізнішим за поточний"), frappe.ValidationError)
        start = frappe.db.get_single_value("HiveFirm Settings", "accounting_start_date")
        if start and self.period_month < month_start(start):
            frappe.throw(_("Місяць нарахування раніше за дату початку ведення обліку"), frappe.ValidationError)

    def _check_posting_date(self):
        if not self.posting_date:
            frappe.throw(_("Не заповнено поле „{0}“").format(_("Дата")), frappe.ValidationError)
        if getdate(self.posting_date) < get_last_day(self.period_month):
            frappe.throw(_("Дата документа раніше за кінець місяця нарахування"), frappe.ValidationError)

    def _check_period_open(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_(PERIOD_MESSAGE), frappe.ValidationError)

    def _check_month_unique(self):
        """One document per organization and month. The organization row is locked first, so two parallel writes
        of the same month are serialized and the second one sees the first."""
        frappe.db.sql('select name from "tabOrganization" where name = %s for update', self.organization)
        found = frappe.db.sql(
            """select name from "tabDepreciation"
            where organization = %s and period_month = %s and docstatus < 2 and coalesce(deletion_mark, 0) = 0
                and name <> %s order by creation limit 1""",
            (self.organization, self.period_month, self.name or ""),
        )
        if found:
            frappe.throw(
                _("Амортизацію за {0} вже нараховано документом {1}").format(
                    self.period_month.strftime("%m.%Y"), found[0][0]
                ),
                frappe.ValidationError,
            )

    def _check_row_assets(self):
        seen = set()
        for row in self.get(TABLE) or []:
            if not row.asset:
                frappe.throw(_("Не заповнено поле „{0}“").format(_("Майно")), frappe.ValidationError)
            if row.asset in seen:
                frappe.throw(_("Актив „{0}“ вже є в документі").format(row.asset), frappe.ValidationError)
            seen.add(row.asset)

    def _check_row_values(self):
        for row in self.get(TABLE) or []:
            if (row.cost or 0) <= 0:
                frappe.throw(_("Первісна вартість у рядку {0} має бути більшою за нуль").format(row.idx), frappe.ValidationError)
            if not 0 <= (row.accumulated_before or 0) <= (row.cost or 0):
                frappe.throw(_("Накопичений знос у рядку {0} виходить за межі первісної вартості").format(row.idx), frappe.ValidationError)
            if (row.amount or 0) < 0:
                frappe.throw(_("Амортизація в рядку {0} не може бути від’ємною").format(row.idx), frappe.ValidationError)
            if (row.production_volume or 0) < 0:
                frappe.throw(_("Обсяг продукції в рядку {0} не може бути від’ємним").format(row.idx), frappe.ValidationError)

    # ------------------------------------------------------------ checks on posting

    def _check_rows_on_post(self):
        for row in self.get(TABLE) or []:
            self._check_row_on_post(row)

    def _check_row_on_post(self, row):
        n = row.idx
        cost, accumulated = asset_balance(self.organization, row.asset, self.period_month)
        if money(row.cost) != cost or money(row.accumulated_before) != accumulated:
            frappe.throw(_("Дані активу „{0}“ змінилися, оновіть рядок").format(row.asset), frappe.ValidationError)
        params = parameters(self.organization, row.asset, self.period_month)
        method = row.depreciation_method
        if method == "production":
            if not (row.production_volume or 0) > 0:
                frappe.throw(_("Вкажіть обсяг продукції за місяць у рядку {0}").format(n), frappe.ValidationError)
            total = Decimal(str(params.get("production_volume_total") or 0))
            used = produced_before(self.organization, row.asset, self.period_month)
            if used + Decimal(str(row.production_volume)) > total:
                frappe.throw(_("Обсяг перевищує загальний за параметрами"), frappe.ValidationError)
        limit = money(row.cost) - money(row.accumulated_before) - money(params.get("liquidation_value"))
        if money(row.amount) > max(limit, ZERO):
            frappe.throw(_("Амортизація в рядку {0} перевищує допустиму").format(n), frappe.ValidationError)

    # ------------------------------------------------------------ checks on cancelling

    def _check_next_month(self):
        later = frappe.db.sql(
            """select name, period_month from "tabDepreciation"
            where organization = %s and period_month > %s and docstatus = 1 and name <> %s
            order by period_month limit 1""",
            (self.organization, self.period_month, self.name),
        )
        if later:
            frappe.throw(
                _("Спочатку скасуйте нарахування за {0}").format(getdate(later[0][1]).strftime("%m.%Y")),
                frappe.ValidationError,
            )


def money(value) -> Decimal:
    """A value as Decimal rounded to 2 places (half up)."""
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def month_start(value):
    return getdate(value).replace(day=1)


def months_between(start, end) -> int:
    """Whole months from the first day of `start` to the first day of `end`."""
    return (end.year - start.year) * 12 + end.month - start.month


# ---------------------------------------------------------------- А2: the amount of the month


def calculate_amount(
    method,
    cost,
    accumulated,
    liquidation_value=0,
    life_months=0,
    elapsed_months=0,
    year_start_accumulated=None,
    production_volume=0,
    production_volume_total=0,
) -> Decimal:
    """А2: the amount of one month.

    `elapsed_months` — whole months between the first depreciation month (the month after the commissioning) and the
    month being calculated (0 for the first one). `year_start_accumulated` — the accumulated depreciation at the
    beginning of the calendar year of the month (defaults to `accumulated`). The result is rounded to 2 places and
    capped: 0 ≤ amount ≤ R − L; the last month of the term takes the whole rest R − L.
    """
    C, A, L = money(cost), money(accumulated), money(liquidation_value)
    R = C - A
    room = R - L
    if method in (None, "", "none") or room <= 0:
        return ZERO
    T = int(life_months or 0)
    year_start = money(A if year_start_accumulated is None else year_start_accumulated)
    year_residual = C - year_start
    raw = ZERO

    if method == "straight_line":
        raw = (C - L) / T if T else ZERO
    elif method == "reducing_balance":
        if T and C > 0:
            q = 1 - (float(L) / float(C)) ** (12 / T)
            raw = year_residual * Decimal(str(q)) / 12
    elif method == "accelerated_reducing":
        if T:
            years = math.ceil(T / 12)
            if elapsed_months // 12 + 1 >= years:
                raw = (year_residual - L) / 12
            else:
                raw = year_residual * Decimal(24) / Decimal(T) / 12
    elif method == "cumulative":
        if T:
            years = math.ceil(T / 12)
            left = max(years - elapsed_months // 12, 0)
            raw = (C - L) * Decimal(left) / Decimal(years * (years + 1) // 2) / 12
    elif method == "production":
        total = Decimal(str(production_volume_total or 0))
        if total > 0:
            raw = (C - L) * Decimal(str(production_volume or 0)) / total
    elif method == "once_100":
        raw = room
    elif method == "once_50_50":
        # the second half is written by the disposal document, not by a later month
        raw = (C - L) / 2 if elapsed_months == 0 else ZERO

    amount = money(raw)
    if method in TERM_METHODS and T and elapsed_months >= T - 1:
        amount = room
    return max(min(amount, room), ZERO)


# ---------------------------------------------------------------- register and parameters at the beginning of the month


def asset_balance(organization, asset, before) -> tuple[Decimal, Decimal]:
    """(cost, accumulated depreciation) of the register «Майно» before the date `before`."""
    row = frappe.db.sql(
        """select
            coalesce(sum(case when direction = 'expense' then -cost else cost end), 0),
            coalesce(sum(case when direction = 'expense' then -depreciation else depreciation end), 0)
        from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date < %s""",
        (organization, asset, before),
    )[0]
    return money(row[0]), money(row[1])


def year_start_accumulated(organization, asset, period_month, accumulated) -> Decimal:
    """Accumulated depreciation at the beginning of the year: what was posted by the Depreciation documents of
    the months of this year before `period_month` is taken back (the opening depreciation stays)."""
    year_first = period_month.replace(month=1)
    row = frappe.db.sql(
        """select coalesce(sum(case when direction = 'expense' then -depreciation else depreciation end), 0)
        from "tabAsset Balance"
        where organization = %s and asset = %s and registrar_type = 'Depreciation'
            and posting_date >= %s and posting_date < %s""",
        (organization, asset, year_first, period_month),
    )[0][0]
    return money(accumulated) - money(row)


def commissioning_date(organization, asset, before):
    """The earliest commissioning date among the submitted acceptances of the asset made before `before`."""
    found = frappe.db.sql(
        """select min(i.commissioning_date)
        from "tabAsset Acquisition Item" i join "tabAsset Acquisition" a on a.name = i.parent
        where a.docstatus = 1 and a.organization = %s and i.asset = %s and i.commissioning_date is not null""",
        (organization, asset),
    )[0][0]
    return getdate(found) if found else None


def disposed_before(organization, asset, before) -> bool:
    return bool(
        frappe.db.sql(
            """select 1 from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %s and i.asset = %s and d.posting_date < %s limit 1""",
            (organization, asset, before),
        )
    )


def parameters(organization, asset, period_month) -> dict:
    """The depreciation parameters valid in the month: the latest register record, else the catalog defaults."""
    record = frappe.db.get_all(
        "Asset Depreciation Params",
        filters={"organization": organization, "asset": asset, "valid_from": ["<=", period_month]},
        fields=[
            "depreciation_method", "useful_life_months", "liquidation_value", "production_volume_total",
            "department", "income_expense_item", "business_line",
        ],
        order_by="valid_from desc",
        limit_page_length=1,
    )
    if record:
        return dict(record[0])
    default = frappe.db.get_value(
        "Fixed Asset", asset, ["depreciation_method", "useful_life_months", "liquidation_value"], as_dict=True
    )
    return dict(default or {})


def asset_department(organization, asset, before):
    """The department of the asset in the register «Майно»: the latest record before the date."""
    found = frappe.db.sql(
        """select department from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date < %s and department is not null
        order by posting_date desc, posting_time desc limit 1""",
        (organization, asset, before),
    )
    return found[0][0] if found else None


def produced_before(organization, asset, period_month) -> Decimal:
    """Production volume of the asset already taken by the submitted Depreciation documents."""
    row = frappe.db.sql(
        """select coalesce(sum(r.production_volume), 0)
        from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.organization = %s and r.asset = %s and d.period_month < %s""",
        (organization, asset, period_month),
    )[0][0]
    return Decimal(str(row or 0))


# ---------------------------------------------------------------- А1 and the row for one asset


def asset_row(organization, asset, period_month, production_volume=0, check=True) -> dict | None:
    """The values of a row of the table «Майно» for the asset and the month, from the register at the beginning of
    the month. With `check` the asset must pass А1, otherwise None is returned."""
    period_month = month_start(period_month)
    commissioned = commissioning_date(organization, asset, period_month)
    cost, accumulated = asset_balance(organization, asset, period_month)
    params = parameters(organization, asset, period_month)
    method = params.get("depreciation_method")
    liquidation = money(params.get("liquidation_value"))

    if check:
        if not commissioned or commissioned >= period_month or disposed_before(organization, asset, period_month):
            return None
        if method in (None, "", "none") or cost <= 0 or cost - accumulated <= liquidation:
            return None

    first_month = add_months(month_start(commissioned), 1) if commissioned else period_month
    elapsed = max(months_between(first_month, period_month), 0)
    volume = Decimal(str(production_volume or 0))
    amount = calculate_amount(
        method,
        cost,
        accumulated,
        liquidation,
        params.get("useful_life_months"),
        elapsed,
        year_start_accumulated(organization, asset, period_month, accumulated),
        volume,
        Decimal(str(params.get("production_volume_total") or 0)) - produced_before(organization, asset, period_month),
    )
    return {
        "asset": asset,
        "department": params.get("department") or asset_department(organization, asset, period_month),
        "depreciation_method": method,
        "cost": float(cost),
        "accumulated_before": float(accumulated),
        "residual_before": float(cost - accumulated),
        "production_volume": float(volume) if method == "production" else 0,
        "amount": float(amount),
        "income_expense_item": params.get("income_expense_item"),
        "business_line": params.get("business_line"),
    }


def candidate_assets(organization, period_month) -> list[str]:
    """The assets of the organization that have a balance in the register before the month (А1 filters them later)."""
    return [
        r[0]
        for r in frappe.db.sql(
            """select asset from "tabAsset Balance" where organization = %s and posting_date < %s
            group by asset having sum(case when direction = 'expense' then -cost else cost end) > 0 order by asset""",
            (organization, month_start(period_month)),
        )
    ]
