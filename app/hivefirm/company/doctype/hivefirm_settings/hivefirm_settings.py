"""Single DocType with the constants and functional options of HiveFirm (KOM-010, KOM-101)."""

import frappe
from frappe import _
from frappe.model.document import Document

from hivefirm.company.settings import (
    ADMIN_ROLE,
    DEPENDENCIES,
    OPTION_LABELS,
    WAREHOUSE_TYPES,
    clear_settings_cache,
)

CHANGED_EVENT = "hivefirm_settings_changed"


class HiveFirmSettings(Document):
    def validate(self):
        # the change log is mandatory for the constants, also in test mode (where Frappe skips versions by default)
        self.flags.ignore_version = False
        if frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate:
            return
        if not (frappe.session.user == "Administrator" or ADMIN_ROLE in frappe.get_roles()):
            frappe.throw(_("Недостатньо прав для зміни налаштувань обліку"), frappe.ValidationError)
        self._check_dependent_options()
        self._check_default_organization()
        self._check_default_unit("default_department", ("department",), _("Основний підрозділ має бути структурною одиницею типу «Підрозділ»"))
        self._check_default_unit("default_warehouse", WAREHOUSE_TYPES, _("Основний склад має бути складом або роздрібним магазином"))

    def _check_dependent_options(self):
        """KOM-105: a dependent option needs its main option.

        Switching the main option off in the same save as it was on (API, import) switches the dependent
        option off too; a dependent option that is newly switched on without its main option is rejected.
        """
        before = self.get_doc_before_save()
        for option, main in DEPENDENCIES.items():
            if not self.get(option) or self.get(main):
                continue
            if before is not None and before.get(main) and before.get(option):
                self.set(option, 0)
                continue
            if option == "block_expired_batch_sale":
                frappe.throw(_("Опція потребує увімкненого обліку партій"), frappe.ValidationError)
            frappe.throw(
                _("Опція «{0}» потребує увімкненої опції «{1}»").format(_(OPTION_LABELS[option]), _(OPTION_LABELS[main])),
                frappe.ValidationError,
            )

    def _check_default_organization(self):
        """KOM-103: required while the accounting is not kept by several organizations; must exist and not be marked."""
        if not self.default_organization:
            if not self.use_multiple_organizations:
                frappe.throw(_("Вкажіть основну організацію"), frappe.ValidationError)
            return
        mark = frappe.db.get_value("Organization", self.default_organization, "deletion_mark")
        if mark is None:
            frappe.throw(_("Організацію «{0}» не знайдено").format(self.default_organization), frappe.ValidationError)
        if mark:
            frappe.throw(_("Елемент «{0}» позначено на видалення").format(self.default_organization), frappe.ValidationError)

    def _check_default_unit(self, fieldname, unit_types, message):
        value = self.get(fieldname)
        if not value:
            return
        unit = frappe.db.get_value("Business Unit", value, ["unit_type", "deletion_mark"], as_dict=True)
        if not unit or unit.unit_type not in unit_types:
            frappe.throw(message, frappe.ValidationError)
        if unit.deletion_mark:
            frappe.throw(_("Елемент «{0}» позначено на видалення").format(value), frappe.ValidationError)

    def on_update(self):
        clear_settings_cache()
        before = self.get_doc_before_save()
        fields = [
            field.fieldname
            for field in self.meta.fields
            if field.fieldtype not in ("Section Break", "Column Break", "Tab Break")
            and (before is None or self.get(field.fieldname) != before.get(field.fieldname))
        ]
        frappe.publish_realtime(CHANGED_EVENT, {"fields": fields})
