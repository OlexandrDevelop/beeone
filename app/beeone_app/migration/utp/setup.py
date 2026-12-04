"""Підготовка сайту HiveFirm до завантаження: предвизначені дані й функціональні опції під дані УТП."""

import frappe

PATCHES = [
	"beeone_app.company.patches.create_uah",
	"beeone_app.finance.patches.create_management_accounts",
	"beeone_app.finance.patches.create_predefined_business_lines",
	"beeone_app.finance.patches.create_predefined_items",
	"beeone_app.money.patches.create_cash_flow_items",
]

CALLS = [
	"beeone_app.products.data_uom.ensure_predefined",
	"beeone_app.counterparties.data.ensure_predefined",
	"beeone_app.sales.setup.customer_order_states.ensure_predefined_states",
	"beeone_app.payroll.setup.earning_kinds.ensure_predefined_kinds",
	"beeone_app.payroll.setup.work_schedules.ensure_predefined_schedule",
]

SUPPLIED_VAT = [
	("vat_20", "20%", "taxable", 20), ("vat_7", "7%", "taxable", 7), ("vat_14", "14%", "taxable", 14),
	("vat_0", "0%", "taxable", 0), ("vat_exempt", "Без ПДВ", "exempt", 0), ("vat_not_object", "Не об'єкт ПДВ", "not_object", 0),
]

# опції, без яких дані УТП не лягають: кілька організацій, договори, ПДВ, зарплата, ОЗ, підзвіт, від'ємні залишки історії
OPTIONS = {
	"use_multiple_organizations": 1, "use_contracts": 1, "use_multiple_uom": 1, "use_vat_accounting": 1,
	"use_payroll": 1, "use_fixed_assets": 1, "use_advance_holders": 1, "use_payment_requests": 1,
	"allow_negative_stock": 1, "accounting_currency": "UAH", "accounting_start_date": "2025-01-01",
}


def prepare(ctx):
	for path in PATCHES:
		_try(ctx, path, lambda: frappe.get_attr(path + ".execute")())
	for path in CALLS:
		_try(ctx, path, lambda: frappe.get_attr(path)())
	for name, title, kind, rate in SUPPLIED_VAT:
		if frappe.db.exists("VAT Rate", name):
			continue
		same = frappe.db.get_value("VAT Rate", {"vat_kind": kind, "rate": rate}, "name") if kind == "taxable" else \
			frappe.db.get_value("VAT Rate", {"vat_kind": kind}, "name")
		if same:
			continue
		_try(ctx, name, lambda: frappe.get_doc({"doctype": "VAT Rate", "vat_name": title, "vat_kind": kind, "rate": rate})
			.insert(ignore_permissions=True, set_name=name))
	if not frappe.db.count("Supplier Order State"):
		for i, (title, group, pid) in enumerate([("Новий", "open", "new"), ("В роботі", "in_progress", "in_progress"),
				("Виконано", "completed", "completed"), ("Скасовано", "canceled", "canceled")], 1):
			_try(ctx, "Supplier Order State " + title, lambda: frappe.get_doc({"doctype": "Supplier Order State", "title": title,
				"state_group": group, "sort_order": i, "predefined_id": pid}).insert(ignore_permissions=True))
	from beeone_app.company import settings

	settings._save_values(OPTIONS)
	links = {
		"default_business_line": frappe.db.get_value("Business Line", {"predefined_id": "main_activity"}, "name"),
		"new_supplier_order_state": frappe.db.get_value("Supplier Order State", {"state_group": "open"}, "name", order_by="sort_order"),
		"new_customer_order_state": frappe.db.get_value("Customer Order State", {"state_group": "open"}, "name", order_by="sort_order"),
		"cash_flow_item_customer_receipts": frappe.db.get_value("Cash Flow Item", {"predefined_id": "customer_receipts"}, "name"),
		"cash_flow_item_supplier_payments": frappe.db.get_value("Cash Flow Item", {"predefined_id": "supplier_payments"}, "name"),
	}
	settings._save_values({k: v for k, v in links.items() if v and not frappe.db.get_single_value("BeeOne Settings", k)})
	settings.ensure_defaults()
	if not frappe.db.get_single_value("BeeOne Settings", "default_vat_rate"):
		settings._save_values({"default_vat_rate": frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 20}, "name")})
	settings.clear_settings_cache()
	frappe.db.commit()


def _try(ctx, what, fn):
	try:
		fn()
		frappe.db.commit()
	except Exception as e:
		frappe.db.rollback()
		ctx.log("setup", what, e)
