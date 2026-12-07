# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE

"""Resolve `show_title_field_in_link` titles for sets of link values."""

import frappe
from frappe.model import get_permitted_fields
from frappe.utils import create_batch

TITLE_BATCH_SIZE = 500


def get_link_title_field(doctype: str) -> str | None:
	"""Title field configured for `doctype`, or None when the user may not read it."""
	meta = frappe.get_meta(doctype)
	if not (meta.show_title_field_in_link and meta.title_field):
		return None

	title_field = meta.title_field.strip()
	if title_field == "name" or not frappe.has_permission(doctype):
		return None
	if title_field not in get_permitted_fields(doctype, ignore_virtual=True):
		return None

	return title_field


def number_date_field(doctype: str, title_field: str | None = None) -> str | None:
	"""# beeone (T-2739): the date field of a numbered document whose title is its «Номер», or None."""
	from frappe.beeone.presentation import date_field

	meta = frappe.get_meta(doctype)
	if (title_field or meta.title_field) != "number" or meta.autoname != "numbering":
		return None
	return date_field(doctype)


def number_title(number, day) -> str:
	"""«БМ000000294 від 04.11.2026» — the presentation of a document in a field of its kind, as in 1C."""
	from frappe.utils import formatdate

	if not number:
		return number
	return f"{number} {frappe._('від')} {formatdate(day, 'dd.MM.yyyy')}" if day else number


def get_link_titles(doctype: str, title_field: str, names: set[str]) -> dict[str, str]:
	"""Titles of the readable documents among `names`, keyed by document name; a numbered document gets
	«<номер> від <дата>» (T-2739)."""
	titles = {}
	day_field = number_date_field(doctype, title_field)
	fields = ["name", title_field] + ([day_field] if day_field else [])
	for names_batch in create_batch(list(names), TITLE_BATCH_SIZE):
		rows = frappe.get_list(
			doctype,
			filters={"name": ("in", names_batch)},
			fields=fields,
			limit=len(names_batch),
		)
		titles.update({
			row.name: number_title(row.get(title_field), row.get(day_field)) if day_field else row.get(title_field)
			for row in rows
		})
	return titles


def send_link_titles(link_titles: dict[str, str]):
	"""Append link titles dict in `frappe.local.response`."""
	if "_link_titles" not in frappe.local.response:
		frappe.local.response["_link_titles"] = {}

	frappe.local.response["_link_titles"].update(link_titles)


def get_titles_by_doctype(names_by_doctype: dict[str, set]) -> dict[str, str]:
	"""Titles keyed `doctype::name`: one `get_list` per doctype, readable doctypes only."""
	titles = {}
	for doctype, names in names_by_doctype.items():
		if not names or not frappe.db.exists("DocType", doctype):
			continue
		title_field = get_link_title_field(doctype)
		if not title_field:
			continue
		for name, title in get_link_titles(doctype, title_field, set(names)).items():
			titles[f"{doctype}::{name}"] = title or name
	return titles


def get_report_link_titles(columns, rows) -> dict[str, str]:
	"""Titles for the Link values in `rows`, keyed `doctype::name` for the client cache."""
	return get_titles_by_doctype(get_link_names_by_doctype(columns or [], rows or []))


MAX_TITLE_REQUEST = 2000


@frappe.whitelist()
def get_titles(names: str | dict):
	"""# beeone: titles for `{doctype: [names]}`; also put in the response for the client cache."""
	names = frappe.parse_json(names) if isinstance(names, str) else names
	if not isinstance(names, dict):
		frappe.throw(frappe._("Invalid request"), frappe.ValidationError)

	names_by_doctype = {}
	total = 0
	for doctype, values in names.items():
		if not isinstance(doctype, str) or not isinstance(values, list | tuple):
			continue
		for value in values:
			if isinstance(value, str | int) and value != "":
				if total >= MAX_TITLE_REQUEST:
					break
				names_by_doctype.setdefault(doctype, set()).add(str(value))
				total += 1

	titles = get_titles_by_doctype(names_by_doctype)
	send_link_titles(titles)
	return titles


def get_link_names_by_doctype(columns, rows) -> dict[str, set]:
	"""Distinct non-empty values of every Link column, grouped by the doctype they link to."""
	link_columns = [
		(index, column["fieldname"], column["options"])
		for index, column in enumerate(columns)
		if isinstance(column, dict)
		and column.get("fieldtype") == "Link"
		and column.get("fieldname")
		and column.get("options")
	]

	dynamic_columns = [
		(index, column["fieldname"], column["options"])
		for index, column in enumerate(columns)
		if isinstance(column, dict)
		and column.get("fieldtype") == "Dynamic Link"
		and column.get("fieldname")
		and column.get("options")
	]

	names_by_doctype = {}
	for row in rows:
		for index, fieldname, options in dynamic_columns:
			if not isinstance(row, dict):
				continue
			if (doctype := row.get(options)) and (name := row.get(fieldname)):
				names_by_doctype.setdefault(doctype, set()).add(name)
		for index, fieldname, doctype in link_columns:
			# report rows are dicts, except in the prepared report path where they stay lists
			if isinstance(row, dict):
				name = row.get(fieldname)
			else:
				name = row[index] if index < len(row) else None
			if name:
				names_by_doctype.setdefault(doctype, set()).add(name)
	return names_by_doctype
