# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Звіт «Звірка з 1С» (docs/інтеграції/звірка-з-1С.md): проводки документів і підсумки регістрів BeeOne проти 1С."""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import cint


def columns():
	return [
		{"fieldname": "section_title", "label": _("Розділ"), "fieldtype": "Data", "width": 170},
		{"fieldname": "organization", "label": _("Організація"), "fieldtype": "Link", "options": "Organization", "width": 150},
		{"fieldname": "month", "label": _("Місяць"), "fieldtype": "Data", "width": 80},
		{"fieldname": "object", "label": _("Об'єкт"), "fieldtype": "Data", "width": 330},
		{"fieldname": "onec", "label": _("1С"), "fieldtype": "Float", "precision": 2, "width": 120},
		{"fieldname": "beeone", "label": _("BeeOne"), "fieldtype": "Float", "precision": 2, "width": 120},
		{"fieldname": "difference", "label": _("Різниця"), "fieldtype": "Float", "precision": 2, "width": 110},
		{"fieldname": "note", "label": _("Пояснення"), "fieldtype": "Data", "width": 420},
		{"fieldname": "check", "label": _("Звірка документа"), "fieldtype": "Link", "options": "OneC Ledger Check", "width": 110},
	]


def execute(filters=None):
	from beeone_app.migration.utp import reconcile
	from beeone_app.migration.utp.sync import _check_role

	_check_role()
	filters = frappe._dict(filters or {})
	sections = [filters.section] if filters.get("section") else None
	only = cint(filters.get("only_differences", 1))
	rows = reconcile.rows(sections, filters.get("organization"), filters.get("month_from"), only_differences=bool(only))
	for r in rows:
		r["section_title"] = _(reconcile.SECTION_TITLES[r["section"]])
	counts = Counter(r["section"] for r in rows if r["different"])
	summary = [{"label": _(reconcile.SECTION_TITLES[s]), "value": counts[s], "indicator": "Red" if counts[s] else "Green",
		"datatype": "Int"} for s in (sections or reconcile.SECTIONS)]
	meta = reconcile.totals_meta()
	message = _("Підсумки 1С отримано {0}").format(meta["received_at"][:16]) if meta.get("received_at") else _(
		"Підсумків 1С ще немає: вони приходять з обміном (оновіть обробку 1С на сторінці «Обмін з 1С»)")
	return columns(), rows, message, None, summary
