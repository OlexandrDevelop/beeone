# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Payment Terms catalog (T-2779).

Source of truth: docs/контрагенти/умови-оплати.md. A template of the stages of a payment: the percent of the amount, the
base date and the offset in days, the kind of the stage; the percents add up to 100.
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.core.catalog import BeeOneCatalog

DOCTYPE = "Payment Terms"
HUNDRED = Decimal(100)
MAX_OFFSET = 999


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


class PaymentTerms(BeeOneCatalog):
    def validate(self):
        super().validate()
        if not (self.terms_name or "").strip():
            frappe.throw(_("Не заповнено поле „{0}“").format(_("Найменування")), frappe.MandatoryError)
        stages = self.get("stages") or []
        if not stages:
            frappe.throw(_("Додайте хоча б один етап оплати"))
        total = Decimal(0)
        for no, row in enumerate(stages, start=1):
            percent = _dec(row.payment_percent)
            if not Decimal(0) < percent <= HUNDRED:
                frappe.throw(_("Відсоток етапу {0} має бути більше 0 і не більше 100").format(no))
            if not -MAX_OFFSET <= int(row.offset_days or 0) <= MAX_OFFSET:
                frappe.throw(_("Зсув етапу {0} має бути від −999 до 999 днів").format(no))
            row.stage_kind = row.stage_kind or "credit"
            row.date_base = row.date_base or "document_date"
            total += percent
        if total != HUNDRED:
            frappe.throw(_("Сума відсотків етапів має дорівнювати 100 % (зараз {0} %)").format(_fmt(total)))


def _fmt(value: Decimal) -> str:
    value = value.normalize()
    return format(value.quantize(Decimal(1)) if value == value.to_integral_value() else value, "f")


def days_terms_name(days: int) -> str:
    return f"100 % через {int(days)} дн."


def terms_for_days(days: int) -> str:
    """А1: the unmarked terms «100 % через N дн.» (one credit stage from the document date), created when missing."""
    days = int(days or 0)
    title = days_terms_name(days)
    for name in frappe.get_all(DOCTYPE, filters={"terms_name": title, "deletion_mark": 0}, pluck="name", order_by="creation asc"):
        stages = frappe.get_all(
            "Payment Terms Stage",
            filters={"parent": name, "parenttype": DOCTYPE},
            fields=["payment_percent", "date_base", "offset_days"],
        )
        if len(stages) == 1 and _dec(stages[0].payment_percent) == HUNDRED and stages[0].date_base == "document_date" and int(
            stages[0].offset_days or 0
        ) == days:
            return name
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "terms_name": title,
            "stages": [{"stage_kind": "credit", "payment_percent": 100, "date_base": "document_date", "offset_days": days}],
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def last_offset(terms) -> int:
    """The largest offset of the stages (not below 0): the legacy `payment_term_days` of a contract (А5 of the contract)."""
    if not terms:
        return 0
    offsets = frappe.get_all("Payment Terms Stage", filters={"parent": terms, "parenttype": DOCTYPE}, pluck="offset_days")
    return max([0, *[int(value or 0) for value in offsets]])
