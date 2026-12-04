# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Box (Каси) catalog (KOM-007)."""

import json

import frappe
from frappe import _
from frappe.utils import getdate
from beeone_app.company.settings import get_setting, is_enabled
from beeone_app.company.utils import cash_balance, has_cash_movements, next_code, used_in
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.core.localization import format_number


REPORT = "Cash Balance Report"
LINK_LIMIT = 20


def can_read_balances(user=None) -> bool:
    """«Залишок» and «Ліміт» are shown only to a user who may read the report «Залишки грошових коштів»."""
    return bool(frappe.has_permission(REPORT, "read", user=user or frappe.session.user))


@frappe.whitelist()
def get_list_extra(names) -> dict:
    """Balance and limit of the cash boxes of one list page: {name: {balance, cash_limit}}; one register query.
    Empty for a user without the right to the report."""
    names = json.loads(names) if isinstance(names, str) else list(names or [])
    if not names or not can_read_balances():
        return {}
    rows = frappe.get_list(
        "Cash Box", filters={"name": ["in", names]}, fields=["name", "cash_limit"], limit_page_length=len(names)
    )
    visible = [r.name for r in rows]
    if not visible:
        return {}
    sums = dict(
        frappe.db.sql(
            """select cash_account, coalesce(sum(amount_currency), 0) from `tabCash Balance`
            where cash_kind = 'cash' and cash_account in %s group by cash_account""",
            (tuple(visible),),
        )
    )
    return {
        r.name: {"balance": float(sums.get(r.name) or 0), "cash_limit": float(r.cash_limit or 0)} for r in rows
    }


@frappe.whitelist()
def get_report_filters(cash_box) -> dict:
    """Filters of the command «Залишки і обороти» (report Cash Balance Report)."""
    organization = frappe.db.get_value("Cash Box", cash_box, "organization")
    return {"cash_kind": "cash", "cash_account": cash_box, "organization": organization}


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    """Picker query: by title and code; organization and currency of the document; marked ones hidden;
    User Permission is applied by get_list. Description: «{валюта}, {організація}»."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    txt = (txt or "").strip()
    conditions = {"deletion_mark": 0}
    for field in ("organization", "currency"):
        if filters.get(field):
            conditions[field] = filters[field]
    rows = frappe.get_list(
        "Cash Box",
        filters=conditions,
        # the code (name) is searched too: the validation of a picked link asks the query with the name of the record
        or_filters=[["Cash Box", "title", "like", f"%{txt}%"], ["Cash Box", "name", "like", f"%{txt}%"]] if txt else None,
        fields=["name", "title", "currency", "organization"],
        order_by="title asc",
        limit_start=int(start or 0),
        limit_page_length=int(page_len or LINK_LIMIT),
    )
    titles = {}
    result = []
    for r in rows:
        if r.organization not in titles:
            titles[r.organization] = frappe.db.get_value("Organization", r.organization, "title") or r.organization
        result.append((r.name, r.title, f"{r.currency}, {titles[r.organization]}"))
    return result


class CashBox(HiveFirmCatalog):
    def onload(self):
        self.set_onload("use_multiple_organizations", bool(is_enabled("use_multiple_organizations")))
        self.set_onload("use_multi_currency", bool(is_enabled("use_multi_currency")))
        self.set_onload("use_payroll", bool(is_enabled("use_payroll")))
        self.set_onload("has_movements", bool(self.name) and has_cash_movements("cash", self.name))

    def before_validate(self):
        """Hidden organization / currency are filled with the only organization / the accounting currency."""
        if not self.organization:
            from beeone_app.company.doctype.cash_box.cash_box_form import single_organization

            self.organization = single_organization()
        if not self.currency:
            self.currency = get_setting("accounting_currency") or None

    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate(self):
        # Before the base class, so the specific message wins over its generic one.
        self._check_code()
        self._check_required()
        self._check_title()
        self._check_movements()
        self._check_currency()
        self._check_cashier()
        self._check_cash_limit()
        self._check_deletion_mark()
        super().validate()

    def _check_code(self):
        if self.code and frappe.db.exists(self.doctype, {"code": self.code, "name": ["!=", self.name]}):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_required(self):
        self.title = (self.title or "").strip()
        for field, label in (("title", "Найменування"), ("organization", "Організація"), ("currency", "Валюта")):
            if not self.get(field):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.MandatoryError)

    def _check_title(self):
        if self.deletion_mark:
            return
        filters = {
            "title": self.title,
            "organization": self.organization,
            "deletion_mark": 0,
            "name": ["!=", self.name],
        }
        if frappe.db.exists(self.doctype, filters):
            organization = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            frappe.throw(_("Каса „{0}“ уже існує в організації „{1}“").format(self.title, organization))

    def _check_movements(self):
        if self.is_new() or not has_cash_movements("cash", self.name):
            return
        stored = frappe.db.get_value(self.doctype, self.name, ["organization", "currency"], as_dict=True)
        if not stored:
            return
        if stored.organization != self.organization:
            frappe.throw(_("Організацію каси не можна змінити: за нею є рухи грошей"))
        if stored.currency != self.currency:
            frappe.throw(_("Валюту каси не можна змінити: за нею є рухи грошей"))

    def _check_currency(self):
        if is_enabled("use_multi_currency"):
            return
        accounting = get_setting("accounting_currency")
        if accounting and self.currency != accounting:
            frappe.throw(_("Облік у валютах вимкнено: валюта каси має бути {0}").format(accounting))

    def _check_cashier(self):
        if not self.cashier:
            return
        employee = frappe.db.get_value("Employee", self.cashier, ["organization", "title"], as_dict=True)
        if employee and employee.organization != self.organization:
            organization = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            frappe.throw(
                _("Співробітник „{0}“ не належить організації „{1}“").format(employee.title or self.cashier, organization)
            )

    def _check_cash_limit(self):
        if (self.cash_limit or 0) < 0:
            frappe.throw(_("Ліміт каси не може бути від'ємним"))

    def limit_history(self) -> list[dict]:
        """Changes of cash_limit from Version, newest first: [{date, user, old, new}]."""
        rows = frappe.get_all(
            "Version",
            filters={"ref_doctype": self.doctype, "docname": self.name},
            fields=["data", "owner", "creation"],
            order_by="creation desc, name desc",
        )
        history = []
        for row in rows:
            try:
                changed = json.loads(row.data or "{}").get("changed") or []
            except ValueError:
                continue
            for field, old, new in changed:
                if field == "cash_limit":
                    history.append({"date": getdate(row.creation), "user": row.owner, "old": old, "new": new})
        return history

    def _check_deletion_mark(self):
        """Marking (0 -> 1) is refused for a non-zero balance and for a cash box named as main; unmarking is free."""
        if not self.deletion_mark:
            return
        if not self.is_new() and frappe.db.get_value(self.doctype, self.name, "deletion_mark"):
            return
        title = self.title or self.name
        balance = cash_balance("cash", self.name)["amount_currency"] if self.name else 0
        if balance:
            frappe.throw(_("У касі „{0}“ є залишок {1} {2}").format(title, format_number(balance), self.currency))
        holders = frappe.get_all("Organization", filters={"main_cash_box": self.name}, pluck="title", order_by="title")
        holders += frappe.get_all("User Default", filters={"cash_box": self.name}, pluck="user", order_by="user")
        if holders:
            frappe.throw(_("Каса „{0}“ вказана як основна в: {1}").format(title, ", ".join(holders)))

    def on_trash(self):
        if used_in(self.doctype, self.name) or has_cash_movements("cash", self.name):
            frappe.throw(_("Касу „{0}“ не можна видалити: на неї є посилання").format(self.title or self.name))

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()
