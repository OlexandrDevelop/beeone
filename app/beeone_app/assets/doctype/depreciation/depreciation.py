# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Depreciation document, «Нарахування амортизації» (MAI-006): structure, numbering, rights.

MAI-011 adds the monthly algorithms of docs/майно/нарахування-амортизації.md (А1 which assets are depreciated,
А2 the amount of the month) and the register reads they need. MAI-012 adds the checks on writing, posting and
cancelling («Перевірки при записі і проведенні», «Скасування проведення»). MAI-013 adds the movements of
«Рухи по регістрах» (Asset Balance, Income Expense, Management Entry, Tax Book Entry) and the accounting rule НА-1;
the cancellation and the repost of the base class remove and rewrite all of them in one transaction.
"""

import math
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_last_day, getdate, nowdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "НА"
TABLE = "assets"
CENT = Decimal("0.01")
ZERO = Decimal("0")
# methods that depend on the useful life
TERM_METHODS = ("straight_line", "reducing_balance", "accelerated_reducing", "cumulative")
HEADER_REQUIRED = (("organization", "Організація"), ("period_month", "Місяць нарахування"))
PERIOD_MESSAGE = "Дата документа в закритому періоді"
DOCTYPE = "Depreciation"
ASSET_BALANCE = "Asset Balance"
INCOME_EXPENSE = "Income Expense"
MANAGEMENT_ENTRY = "Management Entry"
TAX_BOOK = "Tax Book Entry"
REGISTERS = (ASSET_BALANCE, INCOME_EXPENSE, MANAGEMENT_ENTRY, TAX_BOOK)
MANAGEMENT_DEBIT = "70"
MANAGEMENT_CREDIT = "41"
# accumulated depreciation account by the group of the asset (docs: 131 fixed assets, 132 low-value, 133 intangible)
DEPRECIATION_ACCOUNTS = {"low_value": "132", "intangible": "133"}
DEFAULT_DEPRECIATION_ACCOUNT = "131"


def ensure_movement_registers():
    """MAI-013: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = list(REGISTERS) + [name for name in current if name not in REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


class Depreciation(BeeOneDocument):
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
        self._check_no_later_disposal()

    def before_update_after_submit(self):
        """Editing a posted document in place (П17) is a repost of the same checks."""
        self._check_period_open()
        self._check_month_unique()
        self._check_rows_on_post()

    def repost(self):
        self._check_period_open()
        self._check_rows_on_post()
        super().repost()

    # ------------------------------------------------------------ movements (MAI-013)

    def make_movements(self):
        """«Рухи по регістрах»: rows with amount > 0 only; every register is rebuilt from the table on each posting."""
        rows = [row for row in self.get(TABLE) or [] if money(row.amount) > ZERO]
        return {
            ASSET_BALANCE: self._asset_rows(rows),
            INCOME_EXPENSE: self._expense_rows(rows),
            MANAGEMENT_ENTRY: self._management_rows(rows),
            TAX_BOOK: self._tax_book_rows(rows),
        }

    def check_balances(self):
        """Control of «Майно»: depreciation ≤ cost for every asset of the document, on the date of the accrual (T-2816: a
        later disposal closes the asset, the totals of the whole register would not hold the cost any more)."""
        for asset in sorted({row.asset for row in self.get(TABLE) or [] if money(row.amount) > ZERO}):
            cost, accumulated = register_totals(self.organization, asset, self.posting_date)
            if accumulated > cost:
                frappe.throw(
                    _("Накопичений знос активу „{0}“ перевищує первісну вартість").format(asset),
                    frappe.ValidationError,
                )

    def _asset_rows(self, rows) -> list[dict]:
        result = []
        for row in rows:
            department, responsible = asset_dimensions(self.organization, row.asset, self.posting_date, self.name)
            result.append(
                {
                    "organization": self.organization,
                    "asset": row.asset,
                    "department": department,
                    "responsible": responsible,
                    "cost": 0,
                    "depreciation": float(money(row.amount)),
                    "qty": 0,
                    "direction": "receipt",
                }
            )
        return result

    def _groups(self, rows) -> dict[tuple, Decimal]:
        """The amounts grouped by department, expense item and business line."""
        groups: dict[tuple, Decimal] = {}
        for row in rows:
            key = (row.department or None, row.income_expense_item, row.business_line)
            groups[key] = groups.get(key, ZERO) + money(row.amount)
        return groups

    def _expense_rows(self, rows) -> list[dict]:
        return [
            {
                "organization": self.organization,
                "department": department,
                "business_line": business_line,
                "income_expense_item": item,
                "income": 0,
                "expense": float(amount),
                "direction": "expense",
            }
            for (department, item, business_line), amount in self._groups(rows).items()
        ]

    def _management_rows(self, rows) -> list[dict]:
        """УП-НА-1: Дт 70 (стаття, напрям, підрозділ) — Кт 41; the sums are those of «Доходи і витрати» of this
        document (not calculated twice). A normalization error cancels the posting."""
        from frappe.beeone.accounting_meta import normalize_accounting_entry

        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        result = []
        for (department, item, business_line), amount in self._groups(rows).items():
            debit = {"Income Expense Item": item, "Business Line": business_line}
            if department:
                debit["Business Unit"] = department
            try:
                normalized = normalize_accounting_entry(
                    chart, MANAGEMENT_DEBIT, MANAGEMENT_CREDIT, float(amount), subconto_debit=debit, subconto_credit={}
                )
            except frappe.ValidationError as error:
                frappe.clear_messages()
                reason = str(error.args[0]) if error.args else str(error)
                frappe.throw(
                    _("Не вдалося сформувати управлінську проводку {0} — {1}: {2}").format(
                        MANAGEMENT_DEBIT, MANAGEMENT_CREDIT, reason
                    )
                )
            entry = {
                "organization": self.organization,
                "debit_account": normalized["debit"]["account"],
                "credit_account": normalized["credit"]["account"],
                "amount": normalized["amount"],
                "content": "Нараховано амортизацію",
            }
            for side in ("debit", "credit"):
                for number, sub in enumerate(normalized[side]["subconto"], 1):
                    entry[f"subconto_{side}_type_{number}"] = sub["doctype"] or None
                    entry[f"subconto_{side}_{number}"] = str(sub["value"]) if sub["value"] != "" else None
            result.append(entry)
        return result

    def _tax_book_rows(self, rows) -> list[dict]:
        """Book of income and expenses: an individual entrepreneur on the general system only, the date of the
        accrual (ПКУ ст. 177.4). When the regime of an entrepreneur cannot be determined nothing is guessed: error."""
        kind = frappe.db.get_value("Organization", self.organization, "legal_entity_kind")
        if kind != "individual_entrepreneur":
            return []
        system = frappe.db.get_value(
            "Accounting Policy",
            {"organization": self.organization, "valid_from": ("<=", getdate(self.posting_date))},
            "tax_system",
            order_by="valid_from desc, creation desc",
        )
        if not system:
            frappe.throw(
                _("Не визначено систему оподаткування ФОП „{0}“: задайте облікову політику на дату {1}").format(
                    self.organization, getdate(self.posting_date).strftime("%d.%m.%Y")
                ),
                frappe.ValidationError,
            )
        if system != "general":
            return []
        total = sum((money(row.amount) for row in rows), ZERO)
        if total <= ZERO:
            return []
        return [
            {
                "organization": self.organization,
                "entry_kind": "expense",
                "source_document": self.name,
                "item": item,
                "amount": float(amount),
                "vat_amount": 0,
                "entry_date": getdate(self.posting_date),
                "description": "Амортизація",
                "is_manual": 0,
                "direction": "receipt",
            }
            for item, amount in self._item_totals(rows).items()
        ]

    def _item_totals(self, rows) -> dict:
        totals: dict = {}
        for row in rows:
            totals[row.income_expense_item] = totals.get(row.income_expense_item, ZERO) + money(row.amount)
        return totals

    # ------------------------------------------------------------ checks on writing

    def _check_header_required(self):
        for fieldname, label in HEADER_REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.ValidationError)

    def _check_period_month(self):
        if self.period_month > month_start(nowdate()):
            frappe.throw(_("Місяць нарахування не може бути пізнішим за поточний"), frappe.ValidationError)
        start = frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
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
        # the depreciation of 1С is taken as it was (migration/utp/assets_depreciation.py): the 100 % of a low-value asset
        # falls in the month of its commissioning, before the register has its cost at the beginning of the month
        if frappe.flags.in_migration_utp:
            return
        for row in self.get(TABLE) or []:
            self._check_row_on_post(row)

    def _check_row_on_post(self, row):
        n = row.idx
        disposal = disposal_in_month(self.organization, row.asset, self.period_month, self.posting_date, self.get("posting_time"))
        if disposal:
            frappe.throw(
                _("Актив „{0}“ списано документом {1}: амортизацію за місяць вибуття нараховує списання").format(row.asset, disposal),
                frappe.ValidationError,
            )
        method = row.depreciation_method
        cost, accumulated = first_use_balance(self.organization, row.asset, self.period_month, method)
        if money(row.cost) != cost or money(row.accumulated_before) != accumulated:
            frappe.throw(_("Дані активу „{0}“ змінилися, оновіть рядок").format(row.asset), frappe.ValidationError)
        params = parameters(self.organization, row.asset, self.period_month)
        if money(row.amount) > ZERO and is_suspended(self.organization, row.asset, self.period_month):
            frappe.throw(_("Амортизацію активу „{0}“ призупинено").format(row.asset), frappe.ValidationError)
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

    def _check_no_later_disposal(self):
        """T-2816: the disposal took the accumulated depreciation of the register with this accrual in it."""
        assets = sorted({row.asset for row in self.get(TABLE) or [] if row.asset})
        if not assets:
            return
        found = frappe.db.sql(
            """select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %s and i.asset in %s
                and (d.posting_date, d.posting_time) >= (%s, %s)
            order by d.posting_date limit 1""",
            (self.organization, tuple(assets), getdate(self.posting_date), self.get("posting_time") or "00:00:00"),
        )
        if found:
            frappe.throw(_("Спочатку скасуйте списання майна {0}").format(found[0][0]), frappe.ValidationError)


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
    start_residual=None,
    production_before=None,
    rebased=False,
) -> Decimal:
    """А2: the amount of one month.

    `elapsed_months` — whole months between the first depreciation month (the month after the commissioning; for
    «50 % + 50 %» the month of the commissioning) or the month the current term started (a change of the term, T-2827)
    and the month being calculated (0 for the first one). `start_residual` — the residual value at the beginning of
    that term when it was restarted by a later record of the parameters: the straight line then spreads it over `T`
    (НП(С)БО 7 п. 27). `year_start_accumulated` — the accumulated depreciation at the beginning of the calendar year of
    the month (defaults to `accumulated`). `production_volume_total` — the whole planned volume: the rate per unit of
    production is constant, (C − L) / total. The result is rounded to 2 places and capped: 0 ≤ amount ≤ R − L; the
    last month of the term takes the whole rest R − L.

    T-3042 (НП(С)БО 7 п. 27): after a change of the value (modernization, revaluation, impairment) the straight line gets
    `start_residual` and the REST of the term from the caller (`term_basis`). The production method gets
    `production_before` — the volume already taken; with `rebased` the rest of the base R − L is spread over the rest of
    the planned volume (total − taken), and the period that takes the last of the volume takes the whole rest R − L.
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
        base = C - L if start_residual is None else money(start_residual) - L
        raw = base / T if T else ZERO
    elif method == "reducing_balance":
        # the rate 1 − (L / C)^(12 / T) is 1 for L = 0: the method needs a liquidation value above zero
        if T and C > 0 and L > 0:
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
        volume = Decimal(str(production_volume or 0))
        if total > 0 and rebased and production_before is not None:
            left = total - Decimal(str(production_before))
            raw = room * min(volume, left) / left if left > 0 else room
        elif total > 0:
            raw = (C - L) * volume / total
    elif method == "once_100":
        raw = room
    elif method == "once_50_50":
        # the first half falls in the month of the commissioning; the second half is written by the disposal document
        raw = (C - L) / 2 if elapsed_months == 0 else ZERO

    amount = money(raw)
    if method in TERM_METHODS and T and elapsed_months >= T - 1:
        amount = room
    if method == "production" and production_before is not None and Decimal(str(production_volume_total or 0)) > 0:
        # the last period of the planned volume takes the rest of the base (rounding, a changed value)
        if Decimal(str(production_before)) + Decimal(str(production_volume or 0)) >= Decimal(str(production_volume_total)):
            amount = room
    return max(min(amount, room), ZERO)


# ---------------------------------------------------------------- register and parameters at the beginning of the month


def register_totals(organization, asset, on_date=None) -> tuple[Decimal, Decimal]:
    """(cost, accumulated depreciation) of the register «Майно» for the asset up to the end of `on_date` (the whole
    register without it)."""
    date_condition = " and posting_date <= %s" if on_date else ""
    row = frappe.db.sql(
        f"""select
            coalesce(sum(cost), 0),
            coalesce(sum(depreciation), 0)
        from "tabAsset Balance" where organization = %s and asset = %s{date_condition}""",
        (organization, asset, *((getdate(on_date),) if on_date else ())),
    )[0]
    return money(row[0]), money(row[1])


def asset_dimensions(organization, asset, posting_date, registrar):
    """(department, responsible) of the asset in the register «Майно» at the moment of the document: the latest
    record of other documents up to the date."""
    found = frappe.db.sql(
        """select department, responsible from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date <= %s
            and not (registrar_type = %s and registrar = %s)
        order by posting_date desc, posting_time desc limit 1""",
        (organization, asset, getdate(posting_date), DOCTYPE, registrar),
    )
    return (found[0][0], found[0][1]) if found else (None, None)


def asset_balance(organization, asset, before) -> tuple[Decimal, Decimal]:
    """(cost, accumulated depreciation) of the register «Майно» before the date `before`."""
    row = frappe.db.sql(
        """select
            coalesce(sum(cost), 0),
            coalesce(sum(depreciation), 0)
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
        """select coalesce(sum(depreciation), 0)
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


def disposed_before(organization, asset, before, exclude=None) -> bool:
    return bool(
        frappe.db.sql(
            """select 1 from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
            where d.docstatus = 1 and d.organization = %s and i.asset = %s and d.posting_date < %s and d.name <> %s
            limit 1""",
            (organization, asset, before, exclude or ""),
        )
    )


def disposal_in_month(organization, asset, period_month, until_date, until_time=None):
    """The posted disposal of the asset in the month `period_month` (or before it) made up to the moment `until_*`: its
    «Дознос при вибутті» holds the depreciation of the month of the disposal (T-2816), the accrual skips the asset."""
    found = frappe.db.sql(
        """select d.name from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
        where d.docstatus = 1 and d.organization = %s and i.asset = %s and d.posting_date < %s
            and (d.posting_date, d.posting_time) <= (%s, %s)
        order by d.posting_date limit 1""",
        (organization, asset, add_months(month_start(period_month), 1), getdate(until_date), until_time or "23:59:59"),
    )
    return found[0][0] if found else None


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


def is_once_100(organization, asset, period_month) -> bool:
    """«100 % при введенні» by the depreciation parameters of the month — the one source of the method for ПОМ-4, НА-1
    and СМ-6 (T-3022; the acceptance writes the method of its row into them)."""
    return parameters(organization, asset, month_start(period_month)).get("depreciation_method") == "once_100"


def is_suspended(organization, asset, period_month) -> bool:
    """The depreciation of the asset is suspended (reconstruction, conservation; НП(С)БО 7 п. 23) by the latest record
    of the parameters of the month. Not a part of `parameters()`: a record written from its slice (modernization,
    transfer) must not carry the suspension over by accident."""
    return bool(
        frappe.db.get_value(
            "Asset Depreciation Params",
            {"organization": organization, "asset": asset, "valid_from": ["<=", period_month]},
            "suspended",
            order_by="valid_from desc",
        )
    )


def term_start(organization, asset, period_month):
    """The first day of the month the current term of the depreciation started (T-2827), or None for the term of the
    acceptance. A later record of the parameters restarts the term when it changes the method, the useful life or the
    liquidation value, ends a suspension, or is marked «Нова тривалість» (`restart_term`, written by the modernization
    with a new term): the straight line spreads the residual value over the term that remained from that month
    (НП(С)БО 7 п. 27, 31). A record that only moves the cost to another department does not restart it."""
    records = frappe.db.get_all(
        "Asset Depreciation Params",
        filters={"organization": organization, "asset": asset, "valid_from": ["<=", period_month]},
        fields=["valid_from", "depreciation_method", "useful_life_months", "liquidation_value", "suspended", "restart_term"],
        order_by="valid_from asc",
        limit_page_length=0,
    )
    start, previous = None, None
    for record in records:
        if previous is not None:
            changed = (
                record.depreciation_method != previous.depreciation_method
                or int(record.useful_life_months or 0) != int(previous.useful_life_months or 0)
                or money(record.liquidation_value) != money(previous.liquidation_value)
            )
            if changed or previous.suspended or record.restart_term:
                start = getdate(record.valid_from)
        previous = record
    return start


CHANGE_REGISTRARS = ("Asset Modernization", "Asset Revaluation", "Asset Impairment")


def value_change_month(organization, asset, period_month, after):
    """The first day of the month the latest change of the value of the asset (modernization, revaluation, impairment)
    applies from — the month after the document — when it is later than `after`; else None (T-3042)."""
    found = frappe.db.sql(
        """select max(posting_date) from "tabAsset Balance"
        where organization = %s and asset = %s and registrar_type in %s and posting_date < %s
            and (cost <> 0 or depreciation <> 0)""",
        (organization, asset, CHANGE_REGISTRARS, period_month),
    )[0][0]
    if not found:
        return None
    month = add_months(month_start(found), 1)
    return month if month > after else None


def term_basis(organization, asset, period_month, method, first_month, life):
    """(term_from, life, start_residual, rebased): the term the month is counted in. A later record of the parameters
    restarts the term (`term_start`). A change of the value without a new term (modernization, revaluation, impairment
    of the straight line) moves the start to the month after it: the residual value at that moment is spread over the
    REST of the term (НП(С)БО 7 п. 27) — `life` is reduced by the months elapsed. `rebased` — the value changed (the
    production method then spreads the rest over the rest of the volume)."""
    term_from, start_residual = first_month, None
    restarted = term_start(organization, asset, period_month)
    if restarted and restarted > first_month:
        term_from = restarted
        before_cost, before_accumulated = asset_balance(organization, asset, restarted)
        start_residual = before_cost - before_accumulated
    changed = None
    if method in ("straight_line", "production"):
        changed = value_change_month(organization, asset, period_month, term_from if method == "straight_line" else first_month)
    if changed and method == "straight_line":
        before_cost, before_accumulated = asset_balance(organization, asset, changed)
        start_residual = before_cost - before_accumulated
        if int(life or 0) > 0:
            life = max(int(life) - max(months_between(term_from, changed), 0), 1)
        term_from = changed
    return term_from, life, start_residual, bool(changed)


def first_use_balance(organization, asset, period_month, method) -> tuple[Decimal, Decimal]:
    """(cost, accumulated depreciation) the accrual of the month starts from: the register before the month; for
    «50 % + 50 %» in the month of the commissioning the half is accrued at once, so the whole month is taken
    (T-2827, НП(С)БО 7 п. 27)."""
    if method == "once_50_50":
        commissioned = commissioning_date(organization, asset, period_month)
        if commissioned and month_start(commissioned) == period_month:
            return asset_balance(organization, asset, add_months(period_month, 1))
    return asset_balance(organization, asset, period_month)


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


def asset_row(organization, asset, period_month, production_volume=0, check=True, exclude_disposal=None) -> dict | None:
    """The values of a row of the table «Майно» for the asset and the month, from the register at the beginning of
    the month. With `check` the asset must pass А1, otherwise None is returned: an asset disposed of in the month or
    before it is not accrued (T-2816: the depreciation of the month of the disposal is in «Дознос при вибутті» of the
    disposal; `exclude_disposal` — the disposal that asks for the amount of its month)."""
    period_month = month_start(period_month)
    commissioned = commissioning_date(organization, asset, period_month)
    params = parameters(organization, asset, period_month)
    method = params.get("depreciation_method")
    liquidation = money(params.get("liquidation_value"))
    suspended = is_suspended(organization, asset, period_month)
    cost, accumulated = first_use_balance(organization, asset, period_month, method)
    # the first month of the depreciation: the one after the commissioning; «50 % + 50 %» — the month of it (T-2827)
    first_month = month_start(commissioned) if commissioned else period_month
    if commissioned and method != "once_50_50":
        first_month = add_months(first_month, 1)

    if check:
        if not commissioned or first_month > period_month or disposed_before(
            organization, asset, add_months(period_month, 1), exclude_disposal
        ):
            return None
        if method in (None, "", "none") or cost <= 0 or cost - accumulated <= liquidation or suspended:
            return None

    term_from, life, start_residual, rebased = term_basis(
        organization, asset, period_month, method, first_month, params.get("useful_life_months")
    )
    elapsed = max(months_between(term_from, period_month), 0)
    volume = Decimal(str(production_volume or 0))
    amount = ZERO if suspended else calculate_amount(
        method,
        cost,
        accumulated,
        liquidation,
        life,
        elapsed,
        year_start_accumulated(organization, asset, period_month, accumulated),
        volume,
        Decimal(str(params.get("production_volume_total") or 0)),
        start_residual,
        produced_before(organization, asset, period_month) if method == "production" else None,
        rebased,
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
    """The assets of the organization that have a balance in the register up to the end of the month (А1 filters them
    later: «50 % + 50 %» of an asset commissioned in the month itself is accrued in it, T-2827)."""
    return [
        r[0]
        for r in frappe.db.sql(
            """select asset from "tabAsset Balance" where organization = %s and posting_date < %s
            group by asset having sum(cost) > 0 order by asset""",
            (organization, add_months(month_start(period_month), 1)),
        )
    ]


# ---------------------------------------------------------------- accounting rule НА-1

def _register_rule():
    from beeone_app.ledger.postings import rule
    from beeone_app.ledger.postings.subconto import build

    def when(ctx):
        # «100 % при введенні» — знос у бухобліку пише документ введення (ПОМ-4, як 1С; T-2722)
        return money(ctx.row.amount) > ZERO and not is_once_100(ctx.doc.organization, ctx.row.asset, ctx.doc.period_month)

    @rule("НА-1", DOCTYPE, source="table:assets", when=when)
    def depreciation_accrued(ctx):
        """Дт витрат (23 / 91 / 92 / 93 за статтею; СДВ, П) — Кт 131 / 132 / 133 (НА), the amount of the row."""
        from beeone_app.ledger.resolver import account_for

        row, doc = ctx.row, ctx.doc
        debit = account_for("income_expense", doc.organization, row.income_expense_item).account
        group = frappe.db.get_value("Fixed Asset", row.asset, "asset_group")
        credit = DEPRECIATION_ACCOUNTS.get(group, DEFAULT_DEPRECIATION_ACCOUNT)
        return [
            {
                "dr": debit,
                "cr": credit,
                "dr_subconto": build(debit, income_expense_item=row.income_expense_item, department=row.department),
                "cr_subconto": build(credit, fixed_asset=row.asset),
                "amount": float(money(row.amount)),
                "content": "Нараховано амортизацію",
            }
        ] + _off_balance(row)

    def _off_balance(row):
        """Як 1С (T-2723): разом з амортизацією — позабалансовий Дт 09 «Амортизаційні відрахування» (якщо рахунок є)."""
        if not frappe.db.exists("Ledger Account", "09"):
            return []
        return [{"dr": "09", "dr_subconto": {}, "amount": float(money(row.amount)), "content": "Амортизаційні відрахування"}]


_register_rule()
