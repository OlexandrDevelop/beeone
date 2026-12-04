# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer order state catalog."""

import re

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog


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
			"where lower(title) = %s and coalesce(deletion_mark, 0) = 0 and name != %s limit 1",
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
		from beeone_app.company.settings import get_setting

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


# List, picker and link presentation (PRD-153)
GROUP_ORDER = ("open", "in_progress", "completed", "canceled")
LIST_FIELDS = ["name", "code", "title", "state_group", "color", "sort_order", "for_work_orders", "deletion_mark"]


def _sort_key(row):
	group = row.get("state_group")
	rank = GROUP_ORDER.index(group) if group in GROUP_ORDER else len(GROUP_ORDER)
	return (rank, row.get("sort_order") or 0, row.get("title") or "")


def list_rows(include_marked=False):
	"""Rows of the list form: by group (open, in_progress, completed, canceled), then sort_order."""
	filters = {} if include_marked else {"deletion_mark": 0}
	rows = frappe.get_all("Customer Order State", filters=filters, fields=LIST_FIELDS)
	return sorted(rows, key=_sort_key)


def state_filters(order_kind):
	"""Filters of the state choice: not marked; a plain sale order never gets work-order states."""
	filters = {"deletion_mark": 0}
	if order_kind != "work_order":
		filters["for_work_orders"] = 0
	return filters


def picker_rows(doc_order_kind, search=None):
	"""Picker rows grouped by state group: {group: [rows]}; search is by title."""
	filters = state_filters(doc_order_kind)
	if search:
		filters["title"] = ["like", f"%{search}%"]
	rows = frappe.get_all("Customer Order State", filters=filters, fields=LIST_FIELDS)
	grouped = {}
	for row in sorted(rows, key=_sort_key):
		grouped.setdefault(row["state_group"], []).append(row)
	return grouped


@frappe.whitelist()
def get_picker_rows(doc_order_kind="sale", search=None):
	return picker_rows(doc_order_kind, search)


@frappe.whitelist()
def get_list_rows(include_marked=False):
	return list_rows(frappe.utils.cint(include_marked))


@frappe.whitelist()
def get_link_title(name):
	"""Link presentation: the title and the colour of the state."""
	values = frappe.db.get_value("Customer Order State", name, ["title", "color"], as_dict=True)
	if not values:
		return None
	return {"title": values.title, "color": values.color}
