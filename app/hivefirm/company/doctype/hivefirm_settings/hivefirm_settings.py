"""Single DocType with the constants and functional options of HiveFirm (KOM-010, KOM-101)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate, nowdate

from hivefirm.company.settings import (
    ADMIN_ROLE,
    DEPENDENCIES,
    OPTION_LABELS,
    WAREHOUSE_TYPES,
    clear_settings_cache,
    disable_blockers,
    first_posted_document,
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
        self._check_disable_blockers()
        self._check_default_organization()
        self._check_default_unit("default_department", ("department",), _("Основний підрозділ має бути структурною одиницею типу «Підрозділ»"))
        self._check_default_unit("default_warehouse", WAREHOUSE_TYPES, _("Основний склад має бути складом або роздрібним магазином"))
        self._check_links()
        self._check_accounting_currency()
        self._check_accounting_start_date()
        self._check_limits()

    def _check_disable_blockers(self):
        """KOM-104: switching an option off is forbidden while data depend on it; all reasons are reported together."""
        before = self.get_doc_before_save()
        old = before if before is not None else frappe.get_cached_doc("HiveFirm Settings")
        messages = disable_blockers(old, self)
        if messages:
            frappe.throw("<br>".join(messages), frappe.ValidationError)

    def _check_accounting_currency(self):
        """KOM-102: required; cannot be changed once there are posted documents (a zero opening balance does not count)."""
        if not self.accounting_currency:
            frappe.throw(_("Не вказано валюту обліку"), frappe.ValidationError)
        before = self.get_doc_before_save()
        old = before.accounting_currency if before is not None else frappe.db.get_single_value("HiveFirm Settings", "accounting_currency")
        if old and old != self.accounting_currency and first_posted_document(exclude_zero_opening=True):
            frappe.throw(_("Валюту обліку не можна змінити: у базі є проведені документи"), frappe.ValidationError)

    def _check_accounting_start_date(self):
        """KOM-102: required; not later than the first posted operational document (opening balances are ignored)."""
        if not self.accounting_start_date:
            frappe.throw(_("Вкажіть дату початку ведення обліку"), frappe.MandatoryError)
        first = first_posted_document(skip_opening=True)
        if first and first[2] and getdate(self.accounting_start_date) > getdate(first[2]):
            frappe.throw(
                _("Дата початку обліку не може бути пізнішою за {0} — є проведений документ {1}").format(
                    getdate(first[2]).strftime("%d.%m.%Y"), first[1]
                ),
                frappe.ValidationError,
            )

    def _check_limits(self):
        """KOM-108: bounds of the section «Контролі та межі значень»; existing records are not rechecked."""
        self._check_rate_min_date()
        if self.rate_max_days_ahead is None or not 0 <= cint(self.rate_max_days_ahead) <= 7:
            frappe.throw(_("Кількість днів наперед має бути від 0 до 7"), frappe.ValidationError)
        if flt(self.rate_deviation_percent) <= 0:
            frappe.throw(_("Поріг відхилення курсу має бути більшим за нуль"), frappe.ValidationError)
        if flt(self.cash_settlement_limit) <= 0:
            frappe.throw(_("Ліміт готівкових розрахунків має бути більшим за нуль"), frappe.ValidationError)
        if self.dashboard_cache_minutes is None or not 0 <= cint(self.dashboard_cache_minutes) <= 60:
            frappe.throw(_("Час кешу має бути від 0 до 60 хвилин"), frappe.ValidationError)
        if not self.credit_limit_control:
            frappe.throw(_("Вкажіть режим контролю ліміту заборгованості"), frappe.ValidationError)
        if not 5 <= cint(self.default_slot_minutes) <= 480:
            frappe.throw(_("Тривалість запису має бути від 5 до 480 хвилин"), frappe.ValidationError)
        if not 1 <= cint(self.production_default_days) <= 365:
            frappe.throw(_("Строк має бути від 1 до 365 днів"), frappe.ValidationError)

    def _check_rate_min_date(self):
        if not self.rate_min_date:
            frappe.throw(_("Вкажіть найранішу дату курсу"), frappe.MandatoryError)
        if getdate(self.rate_min_date) > getdate(nowdate()):
            frappe.throw(_("Найраніша дата курсу не може бути пізнішою за сьогодні"), frappe.ValidationError)
        earliest = frappe.db.get_value("Currency Rate", {}, "rate_date", order_by="rate_date asc") if frappe.db.table_exists("Currency Rate") else None
        if earliest and getdate(self.rate_min_date) > getdate(earliest):
            frappe.throw(_("Є курси раніше за {0}").format(getdate(earliest).strftime("%d.%m.%Y")), frappe.ValidationError)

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

    def _check_links(self):
        """KOM-107: constants-links to other subsystems."""
        for fieldname in ("default_sales_price_type", "default_purchase_price_type"):
            value = self.get(fieldname)
            if value and not self._exists_unmarked("Price Type", value):
                frappe.throw(_("Вид цін «{0}» не знайдено або позначений на видалення").format(value), frappe.ValidationError)
        if self.default_vat_rate and not frappe.db.exists("VAT Rate", self.default_vat_rate):
            frappe.throw(_("Ставку ПДВ «{0}» не знайдено").format(self.default_vat_rate), frappe.ValidationError)
        for fieldname, doctype, empty in (
            ("new_customer_order_state", "Customer Order State", _("Вкажіть стан нового замовлення покупця")),
            ("new_supplier_order_state", "Supplier Order State", _("Вкажіть стан нового замовлення постачальнику")),
        ):
            value = self.get(fieldname)
            if not value:
                frappe.throw(empty, frappe.ValidationError)
            group = frappe.db.get_value(doctype, value, "state_group")
            if group is not None and group != "open":
                frappe.throw(_("Початковий стан має належати групі «Відкрите»"), frappe.ValidationError)
        for fieldname, empty in (
            ("cash_flow_item_customer_receipts", _("Вкажіть статтю надходжень від покупців")),
            ("cash_flow_item_supplier_payments", _("Вкажіть статтю виплат постачальникам")),
            ("default_business_line", _("Вкажіть основний напрям діяльності")),
        ):
            if not self.get(fieldname):
                frappe.throw(empty, frappe.ValidationError)

    @staticmethod
    def _exists_unmarked(doctype, name):
        flag = "deletion_mark" if frappe.get_meta(doctype).has_field("deletion_mark") else "disabled"
        mark = frappe.db.get_value(doctype, name, flag)
        return mark is not None and not mark

    def on_update(self):
        clear_settings_cache()
        # the options go to the forms with the boot info (frappe.boot.hivefirm_settings): a cached one would keep the old values
        frappe.cache.delete_key("bootinfo")
        before = self.get_doc_before_save()
        fields = [
            field.fieldname
            for field in self.meta.fields
            if field.fieldtype not in ("Section Break", "Column Break", "Tab Break")
            and (before is None or self.get(field.fieldname) != before.get(field.fieldname))
        ]
        frappe.publish_realtime(CHANGED_EVENT, {"fields": fields})
