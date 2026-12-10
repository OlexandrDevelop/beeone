# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE
import frappe
from frappe import _

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/m"
		raise frappe.Redirect
	if frappe.session.data.user_type == "Website User":
		frappe.throw(_("You are not permitted to access this page."), frappe.PermissionError)
	context.no_cache = 1
	context.show_sidebar = False
	context.csrf_token = frappe.sessions.get_csrf_token()
	context.build_version = frappe.utils.get_build_version()
	context.lang = frappe.local.lang
	context.app_name = frappe.get_website_settings("app_name") or frappe.get_system_settings("app_name") or "BeeOne"
	return context
