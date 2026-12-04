# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Dividend Accrual document, «Нарахування дивідендів» (BUH-231, BUH-232, BUH-233): structure, numbering, rights, rates, sums, checks, profit control (A2), cancellation.

Movements (BUH-234): the management entry УП-ДВ-1; the accounting entries ДИВ-1…ДИВ-3 are the rules of beeone_app/ledger/postings/dividends.py.
Source: docs/бухоблік/нарахування-дивідендів.md (Рухи по регістрах; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Алгоритми › А1, А2; Перевірки при записі і проведенні; Скасування).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ДВ"
TABLE = "founders"
LEGAL_ENTITY = "legal_entity"
PROFIT_TAX_SYSTEM = "general"
INDIVIDUAL = "individual"
RETAINED_EARNINGS = "441"
DIVIDENDS_ACCOUNT = "443"
FOUNDERS_ACCOUNT = "671"
FAR_DAY = "2999-12-31"
DOCTYPE = "Dividend Accrual"
MANAGEMENT_ENTRY = "Management Entry"
MANAGEMENT_PROFIT, MANAGEMENT_TAXES = "50.2", "34"


def money(value):
    """Decimal rounded to kopecks, half up."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _get(row, field, default=None):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, default)
    return default if value is None else value


def _set(row, field, value):
    if hasattr(row, "set"):
        row.set(field, value)
    else:
        row[field] = value


def is_profit_tax_payer(organization, day):
    """The organization's policy on the date puts it on the general system (a profit tax payer)."""
    from beeone_app.company.policy import policy_or_default

    found = policy_or_default(organization, day)
    return bool(found) and found.get("tax_system") == PROFIT_TAX_SYSTEM


def founder_kind(founder):
    return frappe.db.get_value("Counterparty", founder, "counterparty_kind") if founder else None


def rates_for(organization, day, founder):
    """A1: (pit_rate, military_levy_rate) of a founder on the date; a legal entity gets 0 and 0.

    Non-residents are not told apart in the data: their rate is entered by the accountant by hand
    (PKU art. 141.4.2), the rates of a resident individual are only the default.
    """
    from beeone_app.company.tax_parameters import tax_parameter

    if not founder or founder_kind(founder) == LEGAL_ENTITY:
        return 0.0, 0.0
    parameter = "pit_dividend_rate" if is_profit_tax_payer(organization, day) else "pit_dividend_rate_other"
    pit = tax_parameter(parameter, organization, day)
    levy = tax_parameter("military_levy_rate", organization, day)
    return float(pit or 0), float(levy or 0)


def candidate_rates(organization, day, founder):
    """Every pair A1 can give the founder on the date: with either dividend PIT rate."""
    from beeone_app.company.tax_parameters import tax_parameter

    if not founder or founder_kind(founder) == LEGAL_ENTITY:
        return {(0.0, 0.0)}
    levy = float(tax_parameter("military_levy_rate", organization, day) or 0)
    return {
        (float(tax_parameter(parameter, organization, day) or 0), levy)
        for parameter in ("pit_dividend_rate", "pit_dividend_rate_other")
    }


def recalc_row(row):
    amount = money(_get(row, "amount"))
    pit = money(amount * Decimal(str(_get(row, "pit_rate", 0))) / 100)
    levy = money(amount * Decimal(str(_get(row, "military_levy_rate", 0))) / 100)
    _set(row, "pit", float(pit))
    _set(row, "military_levy", float(levy))
    _set(row, "net", float(amount - pit - levy))


def recalc_totals(doc):
    rows = doc.get(TABLE) or []
    for row in rows:
        recalc_row(row)
    doc.total_amount = float(sum((money(_get(row, "amount")) for row in rows), Decimal(0)))


def totals_of(doc):
    """Σ pit, Σ military_levy, Σ net shown by the form."""
    rows = doc.get(TABLE) or []
    return {
        field: float(sum((money(_get(row, field)) for row in rows), Decimal(0)))
        for field in ("pit", "military_levy", "net")
    }


def fmt(value):
    """40 -> '40,00'; thousands separated by a non-breaking space."""
    return f"{flt(value):,.2f}".replace(",", "\u00a0").replace(".", ",")


def _balance(organization, account, day, levels=()):
    from beeone_app.ledger import queries

    return queries.balance(organization, [account], day, levels=levels)


def retained_profit(organization, day):
    """A2: (credit balance of 441, debit balance of 443) on the date."""
    credit = -sum(flt(row.get("amount")) for row in _balance(organization, RETAINED_EARNINGS, day))
    debit = sum(flt(row.get("amount")) for row in _balance(organization, DIVIDENDS_ACCOUNT, day))
    return credit, debit


def check_header(doc):
    if doc.organization and frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") != LEGAL_ENTITY:
        frappe.throw(_("Дивіденди нараховує лише юридична особа"))
    if not (doc.decision or "").strip():
        frappe.throw(_("Вкажіть рішення про виплату дивідендів"))


def check_rows(doc):
    seen = set()
    shares = Decimal(0)
    for row in doc.get(TABLE) or []:
        idx = _get(row, "idx")
        founder = _get(row, "founder")
        if founder in seen:
            frappe.throw(_("Рядок {0}: учасник уже є в таблиці").format(idx))
        seen.add(founder)
        if founder_kind(founder) == INDIVIDUAL and not frappe.db.get_value("Counterparty", founder, "itn"):
            frappe.throw(_("У учасника {0} не заповнено РНОКПП").format(founder))
        shares += Decimal(str(_get(row, "share", 0)))
        if money(_get(row, "amount")) <= 0:
            frappe.throw(_("Рядок {0}: сума має бути більше нуля").format(idx))
        for rate in ("pit_rate", "military_levy_rate"):
            if not 0 <= flt(_get(row, rate, 0)) <= 100:
                frappe.throw(_("Рядок {0}: ставка податку від 0 до 100 %").format(idx))
    if shares > 100:
        frappe.throw(_("Сума часток перевищує 100 %"))


def check_profit(doc):
    """A2: the dividends do not exceed the retained profit; no profit is a warning only."""
    credit, debit = retained_profit(doc.organization, doc.posting_date)
    if credit <= 0:
        frappe.msgprint(_("Нерозподіленого прибутку немає"), indicator="orange", alert=True)
        return
    available = credit - debit
    if money(doc.total_amount) > money(available):
        frappe.throw(
            _("Дивіденди {0} перевищують нерозподілений прибуток {1}").format(fmt(doc.total_amount), fmt(available))
        )


def check_payments(doc):
    """Cancellation: a founder is not paid more than would stay accrued."""
    net = {}
    for row in doc.get(TABLE) or []:
        founder = _get(row, "founder")
        net[founder] = net.get(founder, Decimal(0)) + money(_get(row, "net"))
    credit = {}
    for row in _balance(doc.organization, FOUNDERS_ACCOUNT, FAR_DAY, levels=(1,)):
        credit[row["levels"][0]] = credit.get(row["levels"][0], 0) - flt(row.get("amount"))
    for founder, accrued in net.items():
        remaining = money(credit.get(founder, 0))
        if remaining < accrued:
            frappe.throw(
                _("Учаснику {0} виплачено {1}, спершу скасуйте виплату").format(founder, fmt(accrued - remaining))
            )


def ensure_movement_registers():
    """Declare «Management Entry» among the registers of the document (idempotent; keeps the other registers)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", MANAGEMENT_ENTRY):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    if MANAGEMENT_ENTRY in current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, list(current) + [MANAGEMENT_ENTRY])


def on_doctype_update():
    ensure_movement_registers()


def management_entries(doc):
    """УП-ДВ-1: Дт 50.2 Кт 34 (ПДФО, ВЗ) on Σ pit and Σ military_levy, one entry per tax kind (34 is kept by «Вид податку»)."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    totals = totals_of(doc)
    chart = None
    rows = []
    for field, code, content in (
        ("pit", "pit", "Утримано ПДФО з дивідендів"),
        ("military_levy", "military_levy", "Утримано військовий збір з дивідендів"),
    ):
        amount = float(money(totals[field]))
        if not amount:
            continue
        chart = chart or _chart()
        kind = frappe.db.get_value("Tax Kind", {"code": code})
        rows.append(_entry(doc, chart, MANAGEMENT_PROFIT, MANAGEMENT_TAXES, amount, content, credit_values=(kind,)))
    return rows


class DividendAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        check_header(self)
        for row in self.get(TABLE) or []:
            if founder_kind(row.founder) == LEGAL_ENTITY:
                row.pit_rate = 0
                row.military_levy_rate = 0
        recalc_totals(self)
        check_rows(self)

    def before_submit(self):
        ensure_movement_registers()
        if not self.get(TABLE):
            frappe.throw(_("Заповніть учасників"))
        check_profit(self)

    def make_movements(self):
        return {MANAGEMENT_ENTRY: management_entries(self)}

    def before_cancel(self):
        check_payments(self)
