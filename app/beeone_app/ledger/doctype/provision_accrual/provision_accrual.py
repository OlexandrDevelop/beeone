# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Provision Accrual document, «Нарахування резервів» (BUH-218): structure, numbering, rights.

Totals (BUH-219): `required_amount` = Σ `amount`; for the doubtful debts `current_balance` is the credit balance of 38 on the
date without this document and `delta = required_amount − current_balance`.
Vacations (BUH-226): `delta = required_amount`, `current_balance` is the credit balance of 471. Warranty: `current_balance` is
the credit balance of 473 and `delta = required_amount − storno` (A3). Checks (BUH-227): month end, one document per kind and month, settings and kind enabled, rows on posting, cancel
of the doubtful debts. Posting is not implemented here.
Source: docs/бухоблік/нарахування-резервів.md (Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Права;
Підсумки документа).
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_last_day, getdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger import enums as provisions_enums
from beeone_app.ledger import provisions

DEFAULT_PREFIX = "НР"
DOCTYPE = "Provision Accrual"
TABLE = "rows"
DOUBTFUL = "doubtful_debts"
VACATION = "vacation"
WARRANTY = "warranty"


def month_end(date):
    return getdate(get_last_day(getdate(date)))


def recalc_row(row):
    row.amount = provisions.calc_amount(row.get("base_amount"), row.get("percent"))


def recalc_totals(doc):
    rows = doc.get(TABLE) or []
    for row in rows:
        recalc_row(row)
    required = sum((provisions.money(row.get("amount")) for row in rows), Decimal(0))
    doc.required_amount = float(required)
    if doc.get("operation_kind") == DOUBTFUL and doc.get("organization") and doc.get("posting_date"):
        exclude = (DOCTYPE, doc.get("name")) if doc.get("name") else None
        doc.current_balance = provisions.current_balance(doc.organization, doc.posting_date, exclude)
        doc.delta = float(required - provisions.money(doc.current_balance))
    elif doc.get("operation_kind") == VACATION:
        doc.delta = float(required)
        doc.current_balance = _reserve_balance(doc, provisions.VACATION_RESERVE_ACCOUNT)
    elif doc.get("operation_kind") == WARRANTY:
        doc.current_balance = _reserve_balance(doc, provisions.WARRANTY_RESERVE_ACCOUNT)
        storno = sum(provisions.warranty_storno(doc.organization, doc.posting_date, _exclude(doc)).values(), 0) if (
            doc.get("organization") and doc.get("posting_date")
        ) else 0
        doc.delta = float(required - provisions.money(storno))


MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)
KIND_TITLES = {key: title for key, title in provisions_enums.PROVISION_KIND}


def kind_title(kind):
    return KIND_TITLES.get(kind) or kind or ""


def organization_title(organization):
    return frappe.db.get_value("Organization", organization, "title") or organization


def kind_enabled(organization, kind, date):
    """Whether the kind is kept by the organization: settings exist and the kind is on (doubtful debts — by the policy)."""
    settings = provisions.settings_of(organization)
    if not settings:
        return False
    if kind == DOUBTFUL:
        from beeone_app.company.policy import bad_debt_reserve_on_date

        return bool(bad_debt_reserve_on_date(organization, date))
    if kind == VACATION:
        return bool(settings.get("vacation_reserve"))
    if kind == WARRANTY:
        return bool(settings.get("warranty_provision"))
    return False


def enabled_kinds(organization, date):
    """Kinds offered for the organization on the date (choice of `operation_kind`)."""
    return [key for key, _title in provisions_enums.PROVISION_KIND if kind_enabled(organization, key, date)]


def _other_posted(doc, *extra):
    filters = {"docstatus": 1, "organization": doc.organization, "operation_kind": doc.operation_kind}
    if doc.get("name"):
        filters["name"] = ["!=", doc.name]
    for field, operator, value in extra:
        filters[field] = [operator, value]
    return filters


def _exclude(doc):
    return (DOCTYPE, doc.get("name")) if doc.get("name") else None


def _reserve_balance(doc, account):
    if not (doc.get("organization") and doc.get("posting_date")):
        return 0.0
    return provisions.reserve_credit_balance(doc.organization, account, doc.posting_date, _exclude(doc))


class ProvisionAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        if not (self.organization and self.posting_date):
            return
        if getdate(self.posting_date) != month_end(self.posting_date):
            frappe.throw(_("Резерви нараховуються на останній день місяця"))
        if not provisions.settings_of(self.organization):
            frappe.throw(_("Заповніть налаштування резервів організації {0}").format(organization_title(self.organization)))
        if not kind_enabled(self.organization, self.operation_kind, self.posting_date):
            frappe.throw(
                _("Резерв {0} не ведеться в організації {1}").format(
                    kind_title(self.operation_kind), organization_title(self.organization)
                )
            )
        self._check_duplicate()

    def before_submit(self):
        recalc_totals(self)
        if not self.get(TABLE) and not (self.operation_kind == DOUBTFUL and provisions.money(self.delta) != 0):
            frappe.throw(_("Немає рядків розрахунку"))
        self._check_duplicate()

    def before_cancel(self):
        if self.operation_kind != DOUBTFUL:
            return
        later = frappe.get_all(
            DOCTYPE,
            filters=_other_posted(self, ("posting_date", ">", self.posting_date)),
            order_by="posting_date, name",
            pluck="name",
            limit=1,
        )
        if later:
            frappe.throw(_("Є пізніше нарахування {0}: спершу скасуйте його").format(later[0]))

    def _check_duplicate(self):
        date = getdate(self.posting_date)
        found = frappe.get_all(
            DOCTYPE,
            filters=_other_posted(self, ("posting_date", "between", [date.replace(day=1), month_end(date)])),
            pluck="name",
            limit=1,
        )
        if found:
            frappe.throw(
                _("{0} за {1} {2} уже нараховано: {3}").format(
                    kind_title(self.operation_kind), MONTHS[date.month - 1], date.year, found[0]
                )
            )
