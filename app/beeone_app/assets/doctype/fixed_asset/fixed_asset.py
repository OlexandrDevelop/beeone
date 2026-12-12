# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Fixed Asset catalog (MAI-002).

Hierarchical catalog of fixed assets, low-value non-current assets and intangibles
(docs/майно/необоротні-активи.md). The owner, department and responsible person come
from the future register «Майно», so they are not stored here.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from beeone_app.assets import enums
from beeone_app.company.settings import is_enabled
from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.core.choice import choice

DOCTYPE = "Fixed Asset"
OPTION = "use_fixed_assets"
# Methods that do not depend on the useful life.
TERMLESS_METHODS = ("none", "once_100", "once_50_50")
ALLOWED_METHODS = {
    "land": ("none",),
    "low_value": ("once_100", "once_50_50", "straight_line"),
}
# «100 % при введенні» and «50 % + 50 %» are the methods of low-value assets only (НП(С)БО 7 п. 27; T-2827)
LOW_VALUE_ONLY_METHODS = ("once_100", "once_50_50")
FIXED_GROUPS = (
    "buildings", "machinery", "vehicles", "tools_furniture", "other_fixed", "land_improvements", "animals", "perennials",
    "temporary_structures", "natural_resources_tangible", "other_tangible",
)
REDUCING_BALANCE_MESSAGE = "Для методу зменшення залишкової вартості ліквідаційна вартість має бути більшою за нуль"


def check_method_allowed(group, method):
    """«Метод „{м}“ неприпустимий для групи „{г}“»: the one check of the catalog, the parameters register and the acceptance."""
    if not group or not method:
        return
    allowed = ALLOWED_METHODS.get(group)
    if (allowed and method not in allowed) or (group in FIXED_GROUPS and method in LOW_VALUE_ONLY_METHODS):
        frappe.throw(
            _("Метод „{0}“ неприпустимий для групи „{1}“").format(
                enums.label("depreciation_method", method), enums.label("asset_group", group)
            )
        )
ELEMENT_FIELDS = (
    "asset_group", "intangible_tax_group", "tax_group", "full_name", "inventory_number", "serial_number", "manufacture_year", "manufacturer",
    "depreciation_method", "useful_life_months", "passport",
)


def has_permission(doc, ptype=None, user=None, **kwargs):
    return is_enabled(OPTION)


def permission_query_conditions(user=None):
    return "" if is_enabled(OPTION) else "1=0"


def descendants(name):
    """The asset itself and every asset below it in the hierarchy."""
    found, queue = [], [name]
    while queue:
        current = queue.pop()
        if current in found:
            continue
        found.append(current)
        queue.extend(frappe.get_all(DOCTYPE, filters={"parent_asset": current}, pluck="name"))
    return found


@choice(DOCTYPE, "parent_asset", message="Батьківський актив має бути групою", allow_groups=True)
def parent_asset_choices(doc, row=None):
    filters = {"is_group": 1, "deletion_mark": 0}
    name = doc.get("name") if hasattr(doc, "get") else None
    if name and frappe.db.exists(DOCTYPE, name):
        filters["name"] = ["not in", descendants(name)]
    return filters


class FixedAsset(BeeOneCatalog):
    def autoname(self):
        self.assign_code()
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def assign_code(self):
        if self.code:
            return
        top = frappe.db.sql(
            """select max(code) from "tabFixed Asset" where code ~ '^[0-9]+$'"""
        )[0][0]
        self.code = f"{int(top or 0) + 1:08d}"

    def validate(self):
        super().validate()
        if not is_enabled(OPTION):
            frappe.throw(_("Облік необоротних активів вимкнено"))
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"), frappe.MandatoryError)
        if not self.full_name:
            self.full_name = self.title
        self.validate_hierarchy()
        self.validate_unique_title()
        self.validate_group_flag()
        self.validate_liquidation_value()
        if self.is_group:
            for fieldname in ELEMENT_FIELDS:
                if fieldname != "full_name":
                    self.set(fieldname, None)
        else:
            self.validate_element()
        self.validate_deletion_mark()

    def validate_hierarchy(self):
        if not self.parent_asset:
            return
        parent = frappe.db.get_value(DOCTYPE, self.parent_asset, ["is_group"], as_dict=True)
        if parent and not parent.is_group:
            frappe.throw(_("Батьківський актив має бути групою"))
        current, seen = self.parent_asset, set()
        while current and current not in seen:
            if current == self.name:
                frappe.throw(_("Група не може бути власним нащадком"))
            seen.add(current)
            current = frappe.db.get_value(DOCTYPE, current, "parent_asset")

    def validate_unique_title(self):
        filters = {"title": self.title, "parent_asset": self.parent_asset or ["is", "not set"]}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists(DOCTYPE, filters):
            frappe.throw(
                _("Актив „{0}“ вже є в групі „{1}“").format(self.title, self.parent_asset or _("Корінь"))
            )

    def validate_group_flag(self):
        previous = self.get_doc_before_save()
        if (
            previous
            and cint(previous.is_group) != cint(self.is_group)
            and frappe.db.exists(DOCTYPE, {"parent_asset": self.name})
        ):
            frappe.throw(_("Неможливо змінити ознаку групи: є пов'язані об'єкти"))

    def validate_liquidation_value(self):
        if flt(self.liquidation_value) < 0:
            frappe.throw(_("Ліквідаційна вартість не може бути відʼємною"))

    def validate_element(self):
        if not self.asset_group:
            frappe.throw(_("Не заповнено поле „Група НА“"), frappe.MandatoryError)
        if self.asset_group not in enums.ids("asset_group"):
            frappe.throw(_("Невідома група НА"))
        previous = self.get_doc_before_save()
        if previous and previous.asset_group != self.asset_group and previous.asset_state != "not_accepted":
            frappe.throw(_("Групу змінити не можна: актив прийнято до обліку"))

        self.validate_intangible_tax_group(previous)
        self.validate_tax_group()

        year = cint(self.manufacture_year)
        if year and not 1900 <= year <= getdate(nowdate()).year:
            frappe.throw(_("Рік виготовлення некоректний"))

        method = self.depreciation_method
        if not method:
            frappe.throw(_("Не заповнено поле „Метод амортизації за замовчуванням“"), frappe.MandatoryError)
        check_method_allowed(self.asset_group, method)
        if method == "reducing_balance" and not flt(self.liquidation_value) > 0:
            frappe.throw(_(REDUCING_BALANCE_MESSAGE))

        if method in TERMLESS_METHODS:
            self.useful_life_months = None
        elif self.useful_life_months is None:
            frappe.throw(_("Не заповнено поле „Строк корисного використання, міс.“"), frappe.MandatoryError)
        elif not 1 <= cint(self.useful_life_months) <= 1200:
            frappe.throw(_("Строк корисного використання має бути від 1 до 1200 міс."))

    def validate_intangible_tax_group(self, previous):
        if self.asset_group != "intangible":
            self.intangible_tax_group = None
            return
        if not self.intangible_tax_group:
            # legacy intangibles without the group stay saveable until the group is touched
            if previous is None or previous.get("intangible_tax_group") or previous.asset_group != "intangible":
                frappe.throw(_("Вкажіть групу НМА за ПКУ"))
            return
        if self.intangible_tax_group not in enums.ids("intangible_tax_group"):
            frappe.throw(_("Невідома група НМА за ПКУ"))
        if (
            previous
            and previous.get("intangible_tax_group") != self.intangible_tax_group
            and previous.asset_state != "not_accepted"
        ):
            frappe.throw(_("Групу НМА за ПКУ змінити не можна: актив прийнято до обліку"))

    def validate_tax_group(self):
        """T-2828: the group of the fixed asset by ПКУ ст. 138.3.3 belongs to the accounting group; empty → the default one
        (the minimum useful life of the tax depreciation is taken from it); an intangible has no such group."""
        if self.asset_group == "intangible":
            self.tax_group = None
            return
        allowed = enums.ASSET_GROUP_TAX_GROUPS.get(self.asset_group, ())
        if not self.tax_group:
            self.tax_group = allowed[0] if allowed else None
        elif self.tax_group not in allowed:
            frappe.throw(_("Група ОЗ за ПКУ „{0}“ не відповідає групі НА „{1}“").format(
                enums.label("tax_fixed_group", self.tax_group), enums.label("asset_group", self.asset_group)))

    def validate_deletion_mark(self):
        if self.deletion_mark and self.asset_state == "in_use":
            frappe.throw(_("Актив в експлуатації, спочатку спишіть"))
