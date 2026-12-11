# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Provision Settings (BUH-215): the reserve and provision parameters of an organization.

Single source of truth: docs/бухоблік/налаштування-резервів.md.
One record per organization (name = organization), no code; link presentation «Резерви: {організація}».
Field behaviour: BUH-216; checks and forms: BUH-217 (checks on save below, choices in provision_settings_form.py).
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import nowdate

from beeone_app.core.catalog import BeeOneCatalog

DOCTYPE = "Provision Settings"
TITLE_PREFIX = "Резерви: "

# typical debt classes of a new element (docs «ТЧ Класи боргів»): days_from, days_to, percent
DEFAULT_CLASSES = (
    (0, 30, 0),
    (31, 90, 20),
    (91, 180, 50),
    (181, 365, 80),
    (366, None, 100),
)

# conditionally required fields (docs «Поля», column «Обов'язкове»): the condition and the fields it requires
VACATION_FIELDS = ("planned_vacation_pay_year", "planned_wage_fund_year", "ssc_rate", "vacation_expense_item")
WARRANTY_FIELDS = ("warranty_expense_item",)

WARRANTY_ACCOUNT = "93"
CUSTOMER_REGISTER = "Customer Settlements"


def default_classes():
    """Rows of the typical debt classes for the `classes` table."""
    return [{"days_from": d_from, "days_to": d_to, "percent": percent} for d_from, d_to, percent in DEFAULT_CLASSES]


def bad_debt_reserve_created(organization):
    """Whether the accounting policy of the organization creates the bad debt reserve today."""
    if not organization:
        return False
    from beeone_app.company.policy import bad_debt_reserve_on_date

    return bad_debt_reserve_on_date(organization, nowdate())


def _is_empty(value):
    return value is None or value == ""


class ProvisionSettings(BeeOneCatalog):
    def validate(self):
        super().validate()
        self.title = self._presentation()
        self._check_organization()
        self._check_conditional_required()
        self._check_coefficient()
        self._check_classes()
        self._check_vacation()
        self._check_warranty()
        self._check_debts()

    def _organization_title(self):
        return frappe.db.get_value("Organization", self.organization, "title") or self.organization

    def _check_organization(self):
        if not self.organization:
            return
        if self.is_new() and frappe.db.exists(DOCTYPE, self.organization):
            frappe.throw(f"Налаштування резервів для {self._organization_title()} вже є")
        from beeone_app.ledger.policy import ledger_enabled_on

        if (self.is_new() or self.has_value_changed("organization")) and not ledger_enabled_on(self.organization, nowdate()):
            frappe.throw(f"Організація {self._organization_title()} не веде бухоблік")

    def _check_coefficient(self):
        value = self.doubtful_coefficient
        if not _is_empty(value) and not 0 <= float(value) <= 100:
            frappe.throw("Коефіцієнт сумнівності від 0 до 100 %")

    def _check_classes(self):
        rows = list(self.get("classes") or [])
        if self.doubtful_method == "classification" and not rows:
            frappe.throw("Заповніть класи боргів")
        ranges = []
        for no, row in enumerate(rows, 1):
            start = row.days_from or 0
            end = row.days_to
            if not _is_empty(end) and end < start:
                frappe.throw(f"Рядок {no}: днів прострочення «до» менше за «від»")
            if not 0 <= float(row.percent or 0) <= 100:
                frappe.throw(f"Рядок {no}: відсоток резерву від 0 до 100")
            upper = float("inf") if _is_empty(end) else end
            if any(start <= other_end and other_start <= upper for other_start, other_end in ranges):
                frappe.throw(f"Рядок {no}: класи перекриваються")
            ranges.append((start, upper))

    def _check_vacation(self):
        if not self.vacation_reserve:
            return
        if (self.planned_wage_fund_year or 0) <= 0:
            frappe.throw("Плановий фонд оплати праці має бути більше нуля")
        if (self.planned_vacation_pay_year or 0) < 0:
            frappe.throw("Планова сума відпусткових на рік не може бути від'ємною")
        if not 0 <= float(self.ssc_rate or 0) <= 100:
            frappe.throw("Ставка ЄСВ від 0 до 100 %")

    def _check_warranty(self):
        if not self.warranty_provision:
            return
        item = self.warranty_expense_item
        if item:
            from beeone_app.ledger.resolver import account_for

            account = account_for("income_expense", self.organization, item).account
            if str(account) != WARRANTY_ACCOUNT:
                title = frappe.db.get_value("Income Expense Item", item, "title") or item
                frappe.throw(f"Стаття {title}: рахунок витрат має бути {WARRANTY_ACCOUNT}")
        seen = set()
        for no, row in enumerate(self.get("warranty_norms") or [], 1):
            if not 0 <= float(row.percent or 0) <= 100:
                frappe.throw(f"Рядок {no}: відсоток від 0 до 100")
            if not 1 <= int(row.warranty_months or 0) <= 120:
                frappe.throw(f"Рядок {no}: гарантійний строк від 1 до 120 міс.")
            if row.item_category in seen:
                title = frappe.db.get_value("Item Category", row.item_category, "category_name") or row.item_category
                frappe.throw(f"Рядок {no}: група {title} уже є")
            seen.add(row.item_category)

    def _check_debts(self):
        if self.doubtful_method != "absolute":
            return
        for no, row in enumerate(self.get("doubtful_debts") or [], 1):
            amount = Decimal(str(row.doubtful_amount or 0))
            if amount <= 0:
                frappe.throw(f"Рядок {no}: сума сумнівної заборгованості має бути більше нуля")
            if row.settlement_document and amount > self._document_debt(row):
                frappe.msgprint(
                    f"Рядок {no}: сума більша за борг за документом {row.settlement_document}",
                    indicator="orange",
                    alert=True,
                )

    def _document_debt(self, row):
        """Customer debt of the organization by the settlement document of a row."""
        total = frappe.get_all(
            CUSTOMER_REGISTER,
            filters={
                "organization": self.organization,
                "settlement_type": "debt",
                "counterparty": row.counterparty,
                "settlement_document_type": row.settlement_document_type,
                "settlement_document": row.settlement_document,
            },
            fields=[{"SUM": "amount", "as": "total"}],
            order_by="",
        )
        return Decimal(str(total[0].total or 0)) if total else Decimal("0")

    def _presentation(self):
        if not self.organization:
            return ""
        title = frappe.db.get_value("Organization", self.organization, "title") or self.organization
        return f"{TITLE_PREFIX}{title}"

    def _required_now(self):
        fields = []
        if self.organization and bad_debt_reserve_created(self.organization):
            fields.append("doubtful_method")
        if self.doubtful_method == "coefficient":
            fields.append("doubtful_coefficient")
        if self.vacation_reserve:
            fields.extend(VACATION_FIELDS)
        if self.warranty_provision:
            fields.extend(WARRANTY_FIELDS)
        return fields

    def _check_conditional_required(self):
        missing = [f for f in self._required_now() if _is_empty(self.get(f))]
        if not missing:
            return
        labels = ", ".join(_(self.meta.get_label(f), context=self.doctype) for f in missing)
        frappe.throw(
            _("Error: Value missing for {0}: {1}").format(_(self.doctype), labels),
            frappe.MandatoryError,
            title=_("Missing Fields"),
        )
