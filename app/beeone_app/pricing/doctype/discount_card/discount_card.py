"""Discount card catalog: docs/ціноутворення/дисконтні-картки.md."""
import re
from decimal import Decimal
import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog

BARCODE_RE = re.compile(r"^[0-9A-Za-z]{8,50}$")


class DiscountCard(HiveFirmCatalog):
    def before_insert(self):
        # The code always comes from the counter; a copied or caller given value is replaced.
        self.code = getseries("HF-DCARD-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів дисконтних карток"))

    def _set_defaults(self):
        # The «today» default is for new forms only; a record saved without a date is rejected.
        had_date = bool(self.issue_date)
        super()._set_defaults()
        if not had_date:
            self.issue_date = None

    def validate(self):
        super().validate()
        self._check_required()
        card_type = frappe.get_doc("Discount Card Type", self.card_type)
        self._check_card_code(card_type)
        self._check_dates()
        self._calculate(card_type)
        self._check_disabled_right()
        previous = self.get_doc_before_save()
        if previous and self.code != previous.code:
            frappe.throw(_("Код дисконтної картки змінювати не можна"))

    def _check_required(self):
        self.title = (self.title or "").strip()
        self.card_code = (self.card_code or "").strip()
        for fieldname, label in (("card_type", "Вид картки"), ("card_code", "Код картки"), ("title", "Найменування")):
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(label))
        if not self.issue_date:
            frappe.throw(_("Не заповнено поле „Дата видачі“"))

    def _check_card_code(self, card_type):
        clash = frappe.db.exists("Discount Card", {"card_code": self.card_code, "name": ("!=", self.name or "")})
        if clash:
            frappe.throw(_("Картка з кодом „{0}“ уже існує").format(self.card_code))
        if card_type.code_kind == "barcode" and not BARCODE_RE.match(self.card_code):
            frappe.throw(_("Штрихкод картки має невірний формат"))

    def _check_dates(self):
        if self.valid_until and str(self.issue_date)[:10] > str(self.valid_until)[:10]:
            frappe.throw(_("Дата видачі пізніша за дату закінчення дії"))

    def _calculate(self, card_type):
        if card_type.card_kind == "fixed":
            self.current_percent = card_type.fixed_percent or 0
        else:
            rows = sorted(card_type.scale, key=lambda r: Decimal(str(r.threshold_amount or 0)))
            self.current_percent = rows[0].percent if rows else 0
        # purchase_total is accumulated from the «Продажі» register, which does not exist yet.
        self.purchase_total = self.purchase_total or 0

    def _check_disabled_right(self):
        previous = self.get_doc_before_save()
        marking = (previous and self.disabled != previous.disabled) or (not previous and self.disabled)
        if marking and "Адміністратор" not in frappe.get_roles() and frappe.session.user != "Administrator":
            frappe.throw(_("Позначати дисконтну картку на видалення може лише адміністратор"), frappe.PermissionError)
