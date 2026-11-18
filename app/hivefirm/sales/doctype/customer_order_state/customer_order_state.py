# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer order state catalog."""

import re

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
ORDER = "Customer Order"
CONSTANT = "new_customer_order_state"


class CustomerOrderState(HiveFirmCatalog):
	def validate(self):
		# before the base check: it would answer a predefined mark with its own text
		self._check_deletion_mark()
		super().validate()
		self._check_title()
		self._check_code()
		self._check_color()
		self._check_sort_order()
		self._check_group_change()
		self._check_for_work_orders()
		self._check_deletion_mark_permission()

	def on_trash(self):
		if frappe.db.exists(ORDER, {"order_state": self.name}):
			frappe.throw(_("Стан використовується в документах"), frappe.LinkExistsError)

	def _old(self, field):
		return None if self.is_new() else frappe.db.get_value(self.doctype, self.name, field)

	def _used_count(self, **filters):
		return frappe.db.count(ORDER, {"order_state": self.name, **filters})

	def _check_title(self):
		title = (self.title or "").strip()
		if not title:
			frappe.throw(_("Не заповнено поле „Найменування“"))
		if self.deletion_mark:
			return
		duplicate = frappe.db.sql(
			"select name from `tabCustomer Order State` "
			"where lower(title) = %s and ifnull(deletion_mark, 0) = 0 and name != %s limit 1",
			(title.lower(), self.name or ""),
		)
		if duplicate:
			frappe.throw(_("Стан „{0}“ уже існує").format(self.title))

	def _check_code(self):
		if self.code and frappe.db.exists(self.doctype, {"code": self.code, "name": ["!=", self.name or ""]}):
			frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

	def _check_color(self):
		if self.color and not HEX_COLOR.match(self.color):
			frappe.throw(_("Некоректний колір"))

	def _check_sort_order(self):
		if (self.sort_order or 0) < 0:
			frappe.throw(_("Порядок не може бути від'ємним"))

	def _check_group_change(self):
		if self.is_new():
			return
		old_group = self._old("state_group")
		if not old_group or old_group == self.state_group:
			return
		if self.predefined_id or self._old("predefined_id"):
			frappe.throw(_("Групу предвизначеного стану змінити неможливо"))
		used = self._used_count()
		if used:
			frappe.throw(
				_("Стан „{0}“ використовується у {1} документах — групу змінити неможливо").format(self.title, used)
			)

	def _check_for_work_orders(self):
		if self.is_new() or self.for_work_orders or not self._old("for_work_orders"):
			return
		if self._used_count(operation_kind="work_order"):
			frappe.throw(_("Стан використовується в замовленнях-нарядах"))

	def _check_deletion_mark(self):
		if not self.deletion_mark or (not self.is_new() and self._old("deletion_mark")):
			return
		if self.get("predefined_id") or self._old("predefined_id"):
			frappe.throw(_("Предвизначений стан не можна позначити на видалення"))
		from hivefirm.company.settings import get_setting

		if not self.is_new() and get_setting(CONSTANT) == self.name:
			frappe.throw(
				_(
					"Стан є значенням константи „Стан нового замовлення покупця“ — "
					"позначити його на видалення неможливо"
				)
			)

	def _check_deletion_mark_permission(self):
		if self.is_new():
			changed = bool(self.deletion_mark)
		else:
			old_value = frappe.db.get_value(self.doctype, self.name, "deletion_mark")
			changed = bool(self.deletion_mark) != bool(old_value)

		if changed and "Адміністратор" not in frappe.get_roles():
			frappe.throw(_("Only Адміністратор can change the deletion mark"), frappe.PermissionError)
