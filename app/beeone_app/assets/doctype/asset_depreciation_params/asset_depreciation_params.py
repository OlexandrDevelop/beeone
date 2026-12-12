# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Asset Depreciation Params: periodic information register of depreciation parameters (MAI-003).

A record is valid from the first day of its month. The checks that need other objects (asset state, accepted month,
closed period, method vs asset group) and the writes by the acceptance documents are not implemented here."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from beeone_app.assets.doctype.fixed_asset.fixed_asset import REDUCING_BALANCE_MESSAGE, TERMLESS_METHODS, check_method_allowed
from beeone_app.company.settings import is_enabled

REGISTER = "Asset Depreciation Params"
OPTION = "use_fixed_assets"
MAX_LIFE_MONTHS = 1200


def ensure_register():
    """Ensure the platform Register document and the indexes exist and are up to date."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def field(fieldname, role, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": role, "restrict_rows": restrict}

    fields = [
        field("organization", "Dimension", 1),
        field("asset", "Dimension"),
        field("depreciation_method", "Resource"),
        field("useful_life_months", "Resource"),
        field("liquidation_value", "Resource"),
        field("production_volume_total", "Resource"),
        field("department", "Resource"),
        field("income_expense_item", "Resource"),
        field("business_line", "Resource"),
        field("non_production", "Resource"),
        field("suspended", "Resource"),
        field("restart_term", "Resource"),
        field("comment", "Attribute"),
    ]
    values = {
        "register_kind": "Information: Periodic",
        "date_field": "valid_from",
        "registrar_field": None,
        "totals": "None",
    }
    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            db.ensure_columns_index(table, "asset_depreciation_params_asset", ["organization", "asset", "valid_from"])
    except Exception:
        frappe.log_error("Asset Depreciation Params: indexes were not created")
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def on_doctype_update():
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    if not is_enabled(OPTION):
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    if not is_enabled(OPTION):
        return "1=0"
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class AssetDepreciationParams(Document):
    def __init__(self, *args, **kwargs):
        # the platform fills an empty required Select with its first option; remember what the caller really sent
        given = args[0] if args and isinstance(args[0], dict) else kwargs
        self._method_given = bool(given.get("depreciation_method"))
        super().__init__(*args, **kwargs)

    def validate(self):
        if self.is_new() and not self._method_given:
            self.depreciation_method = None
        for fieldname in ("valid_from", "depreciation_method"):
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(self.meta.get_label(fieldname))), frappe.MandatoryError)
        self.valid_from = getdate(self.valid_from).replace(day=1)
        self.check_unique()
        self.check_method()
        check_method_allowed(frappe.db.get_value("Fixed Asset", self.asset, "asset_group"), self.depreciation_method)
        self.check_liquidation_value()
        self.check_department()
        self.check_expense_item()

    def check_unique(self):
        filters = {"organization": self.organization, "asset": self.asset, "valid_from": self.valid_from}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists(REGISTER, filters):
            frappe.throw(_("Параметри на цей місяць вже задано"), frappe.ValidationError)

    def check_method(self):
        method = self.depreciation_method
        if method not in self.meta.get_field("depreciation_method").options.split("\n"):
            frappe.throw(_("Невідомий метод амортизації"), frappe.ValidationError)
        life = self.useful_life_months
        if method not in TERMLESS_METHODS and method != "production" and not life:
            frappe.throw(_("Вкажіть строк корисного використання"), frappe.MandatoryError)
        if life and not 1 <= life <= MAX_LIFE_MONTHS:
            frappe.throw(
                _("Строк корисного використання має бути від 1 до {0} місяців").format(MAX_LIFE_MONTHS),
                frappe.ValidationError,
            )
        if method == "production" and not flt(self.production_volume_total) > 0:
            frappe.throw(_("Вкажіть загальний обсяг продукції"), frappe.ValidationError)
        if flt(self.production_volume_total) < 0:
            frappe.throw(_("Загальний обсяг продукції не може бути від’ємним"), frappe.ValidationError)

    def check_liquidation_value(self):
        if flt(self.liquidation_value) < 0:
            frappe.throw(_("Ліквідаційна вартість не може бути від’ємною"), frappe.ValidationError)
        if self.depreciation_method == "reducing_balance" and not flt(self.liquidation_value) > 0:
            frappe.throw(_(REDUCING_BALANCE_MESSAGE), frappe.ValidationError)

    def check_department(self):
        if not self.department:
            return
        unit_type = frappe.db.get_value("Business Unit", self.department, "unit_type")
        if unit_type != "department":
            frappe.throw(_("Вибрана структурна одиниця не є підрозділом"), frappe.ValidationError)

    def check_expense_item(self):
        if frappe.db.get_value("Income Expense Item", self.income_expense_item, "item_kind") != "expense":
            frappe.throw(_("Стаття не є статтею витрат"), frappe.ValidationError)
