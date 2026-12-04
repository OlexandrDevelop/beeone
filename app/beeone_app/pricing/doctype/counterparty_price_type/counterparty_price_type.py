"""Counterparty price type catalog: docs/ціноутворення/види-цін-контрагентів.md."""
import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog


class CounterpartyPriceType(HiveFirmCatalog):
    def __init__(self, *args, **kwargs):
        data = args[0] if args and isinstance(args[0], dict) else kwargs
        # Check fields get 0 as the default, so an explicit value is noticed here.
        self._vat_explicit = data.get("amount_includes_vat") is not None
        super().__init__(*args, **kwargs)

    def before_insert(self):
        if self.code:
            # frappe.copy_doc keeps no_copy values: a copy is never default or disabled.
            self.is_default = 0
            self.disabled = 0
        # A copied row gets its own code; the naming counter is transaction locked.
        self.code = getseries("HF-CPT-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів видів цін контрагентів"))

    def validate(self):
        super().validate()
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        if not self.counterparty:
            frappe.throw(_("Не заповнено поле „Контрагент“"))
        if not self.currency:
            frappe.throw(_("Не заповнено поле „Валюта“"))
        previous = self.get_doc_before_save()
        if previous and self.code != previous.code:
            frappe.throw(_("Код виду цін змінювати не можна"))
        self._check_counterparty()
        self._check_title_unique()
        self._check_disabled_right(previous)
        self._apply_defaults(previous)

    def _check_counterparty(self):
        row = frappe.db.get_value("Counterparty", self.counterparty, ["is_supplier", "itn"], as_dict=True)
        if not row.is_supplier:
            frappe.throw(_("Контрагент „{0}“ не є постачальником").format(self.counterparty))
        self._itn = row.itn

    def _check_title_unique(self):
        clash = frappe.db.sql(
            "select name from `tabCounterparty Price Type` "
            "where counterparty = %s and lower(title) = lower(%s) and name != %s limit 1",
            (self.counterparty, self.title, self.name or ""),
        )
        if clash:
            frappe.throw(_("У контрагента „{0}“ уже є вид цін „{1}“").format(self.counterparty, self.title))

    def _check_disabled_right(self, previous):
        marking = (previous and self.disabled != previous.disabled) or (not previous and self.disabled)
        if marking and not {"Керівник", "Адміністратор"}.intersection(frappe.get_roles()) and frappe.session.user != "Administrator":
            frappe.throw(_("Позначати вид цін на видалення може лише керівник"), frappe.PermissionError)

    def _apply_defaults(self, previous):
        others = {"counterparty": self.counterparty, "name": ("!=", self.name or "")}
        if not previous and not self._vat_explicit:
            self.amount_includes_vat = 1 if (self._itn or "").strip() else 0
        if not previous and not frappe.db.exists("Counterparty Price Type", others):
            self.is_default = 1
        if self.disabled and self.is_default and frappe.db.exists(
            "Counterparty Price Type", {**others, "disabled": 0}
        ):
            frappe.throw(_("Спочатку призначте інший основний вид цін"))

    def on_update(self):
        if self.is_default:
            frappe.db.sql(
                "update `tabCounterparty Price Type` set is_default = 0 "
                "where counterparty = %s and name != %s and is_default = 1",
                (self.counterparty, self.name),
            )
