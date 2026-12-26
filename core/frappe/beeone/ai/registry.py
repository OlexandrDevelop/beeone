# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The registry of capabilities of the AI commands: one card for every document, catalog, register, report, page and
settings of every installed app, built from the metadata only (DocType, Report, Page).

A card is a dict:
	id: "doc:<DocType>" | "report:<Report>" | "page:<Page>"
	kind: document | catalog | register | report | page | settings
	name, label (in the language of the site), synonyms [], module, submittable,
	fields:  [{name, label, type, target?, options?, required?}]  the header: no layout, hidden or read-only fields
	tables:  [{name, label, row, fields: [...]}]                   the child tables
	filters: [{name, label, type, target?, options?, required?}]   reports only
Child DocTypes have no card of their own: they are the `tables` of their parent.

Apps refine the cards with the hook `beeone_ai_cards` = ["app.module.cards"]: a function returning
{card_id: {"synonyms": [...], "kind": "...", "hidden": True, "opens": "<DocType of a page>", "supersedes": [card ids], "examples": [...]}}. `hidden` removes the card.
`supersedes`: the card is the way the app wants the user to take for the same topic (a page of a simplified mode of the app): when
the phrase finds it, the cards it supersedes are not offered next to it (the app decides by its mode which cards it declares).

The cards are cached in the site cache per language: `frappe.clear_cache()` (it runs at `migrate` too) drops them.
"""

import copy
import json
import os
import re

import frappe
from frappe import _
from frappe.beeone.ai.tools import MODULES_SKIPPED
from frappe.beeone.registers.meta import register_doctypes
from frappe.core.doctype.custom_role.custom_role import get_custom_allowed_roles
from frappe.model import table_fields

CACHE_KEY = "beeone_ai_cards"
KINDS = ("document", "catalog", "register", "report", "page", "settings")
# fields that are not data of the user: layout, buttons, pictures, the table fields go to `tables`
NOT_DATA = (
	"Section Break",
	"Column Break",
	"Tab Break",
	"HTML",
	"Fold",
	"Heading",
	"Button",
	"Image",
	"Attachment Gallery",
)
JS_NAME = re.compile(r"[A-Za-z0-9_$]")


# ---------------------------------------------------------------- cards of DocTypes


def _field(df) -> dict:
	out = {"name": df.fieldname, "label": _(df.label) if df.label else df.fieldname, "type": df.fieldtype}
	options = df.options or ""
	if df.fieldtype == "Link" and options:
		out["target"] = options
	elif df.fieldtype == "Select" and options:
		values = [v for v in options.split("\n") if v.strip()]
		if values:
			out["options"] = values
	if df.reqd:
		out["required"] = True
	return out


def _fields(meta) -> list[dict]:
	return [
		_field(df)
		for df in meta.fields
		if df.fieldtype not in NOT_DATA
		and df.fieldtype not in table_fields
		and not df.hidden
		and not df.read_only
	]


def _kind(row, registers) -> str:
	if row.issingle:
		return "settings"
	if row.is_submittable:
		return "document"
	if row.name in registers:
		return "register"
	return "catalog"


def _doctype_card(row, registers) -> dict:
	meta = frappe.get_meta(row.name)
	tables = []
	for df in meta.get_table_fields():
		if df.hidden or not df.options or not frappe.db.exists("DocType", df.options):
			continue
		tables.append(
			{
				"name": df.fieldname,
				"label": _(df.label) if df.label else df.fieldname,
				"row": df.options,
				"fields": _fields(frappe.get_meta(df.options)),
			}
		)
	return _card(
		f"doc:{row.name}",
		_kind(row, registers),
		row.name,
		row.module,
		submittable=bool(row.is_submittable),
		fields=_fields(meta),
		tables=tables,
	)


def _card(card_id, kind, name, module, submittable=False, fields=None, tables=None, filters=None) -> dict:
	return {
		"id": card_id,
		"kind": kind,
		"name": name,
		"label": _(name),
		"synonyms": [],
		"module": module,
		"submittable": submittable,
		"fields": fields or [],
		"tables": tables or [],
		"filters": filters or [],
	}


# ---------------------------------------------------------------- filters of reports (the JS of the report)


def _skip_string(src: str, i: int) -> int:
	"""Index after the string literal that starts at `i`."""
	quote = src[i]
	i += 1
	while i < len(src):
		if src[i] == "\\":
			i += 2
			continue
		if src[i] == quote:
			return i + 1
		i += 1
	return i


def _strip_comments(src: str) -> str:
	out, i = [], 0
	while i < len(src):
		c = src[i]
		if c in "\"'`":
			j = _skip_string(src, i)
			out.append(src[i:j])
			i = j
		elif src.startswith("//", i):
			j = src.find("\n", i)
			i = len(src) if j < 0 else j
		elif src.startswith("/*", i):
			j = src.find("*/", i + 2)
			i = len(src) if j < 0 else j + 2
		else:
			out.append(c)
			i += 1
	return "".join(out)


def _split(text: str, sep: str = ",") -> list[str]:
	"""Split at `sep` outside strings and brackets."""
	parts, depth, start, i = [], 0, 0, 0
	while i < len(text):
		c = text[i]
		if c in "\"'`":
			i = _skip_string(text, i)
			continue
		if c in "([{":
			depth += 1
		elif c in ")]}":
			depth -= 1
		elif c == sep and depth == 0:
			parts.append(text[start:i])
			start = i + 1
		i += 1
	parts.append(text[start:])
	return [p.strip() for p in parts if p.strip()]


def _matching(text: str, start: int) -> int:
	"""Index of the bracket that closes the one at `start` (-1 when there is none)."""
	depth, i = 0, start
	while i < len(text):
		c = text[i]
		if c in "\"'`":
			i = _skip_string(text, i)
			continue
		if c in "([{":
			depth += 1
		elif c in ")]}":
			depth -= 1
			if depth == 0:
				return i
		i += 1
	return -1


def _filters_source(src: str) -> str | None:
	"""The text of the array `filters: [...]` of the top level object of the report script."""
	depth, i = 0, 0
	while i < len(src):
		c = src[i]
		if c in "\"'`":
			i = _skip_string(src, i)
			continue
		if c in "([{":
			depth += 1
		elif c in ")]}":
			depth -= 1
		elif depth == 1 and src.startswith("filters", i) and not (i and JS_NAME.match(src[i - 1])):
			m = re.compile(r"filters\s*:\s*\[").match(src, i)
			if m:
				end = _matching(src, m.end() - 1)
				return src[m.end() : end] if end > 0 else None
		i += 1
	return None


def _js_string(text: str) -> str | None:
	text = text.strip()
	if len(text) < 2 or text[0] not in "\"'" or text[-1] != text[0] or _skip_string(text, 0) != len(text):
		return None
	inner = text[1:-1]
	if text[0] == "'":
		inner = inner.replace("\\'", "'").replace('"', '\\"')
	try:
		return json.loads(f'"{inner}"')
	except ValueError:
		return inner


def _js_value(text: str):
	"""A literal of the script: a string, `__("string")` (translated), a number, true/false, an array. Else None."""
	text = text.strip()
	m = re.fullmatch(r"__\(\s*(.*?)\s*(?:,.*)?\)", text, re.S)
	if m and _js_string(m.group(1)) is not None:
		return _(_js_string(m.group(1)))
	if (value := _js_string(text)) is not None:
		return value
	if text in ("true", "false"):
		return text == "true"
	if re.fullmatch(r"-?\d+(\.\d+)?", text):
		return float(text) if "." in text else int(text)
	if text.startswith("[") and text.endswith("]"):
		return [_js_value(item) if not item.startswith("{") else _js_object(item) for item in _split(text[1:-1])]
	return None


def _js_object(text: str) -> dict:
	out = {}
	for part in _split(text.strip()[1:-1]):
		key, sep, value = part.partition(":")
		if not sep:
			continue
		key = key.strip().strip("\"'")
		out[key] = _js_value(value)
	return out


def _filter(raw: dict) -> dict | None:
	name, fieldtype = raw.get("fieldname"), raw.get("fieldtype") or "Data"
	if not isinstance(name, str) or not name or fieldtype in NOT_DATA:
		return None
	out = {"name": name, "label": raw.get("label") or name, "type": fieldtype}
	options = raw.get("options")
	if fieldtype in ("Link", "MultiSelectList", "Table MultiSelect") and isinstance(options, str) and options:
		out["target"] = options
	elif fieldtype in ("Select", "MultiSelect") and options:
		if isinstance(options, str):
			options = options.split("\n")
		values = []
		for o in options:
			v = o.get("value", o.get("label")) if isinstance(o, dict) else o
			if isinstance(v, str) and v.strip():
				values.append(v)
		if values:
			out["options"] = values
	if raw.get("reqd") in (1, True):
		out["required"] = True
	return out


def _report_script(report) -> str:
	module = report.module or frappe.db.get_value("DocType", report.ref_doctype, "module")
	if module and not frappe.get_cached_value("Module Def", module, "custom"):
		try:
			name = frappe.scrub(report.name)
			path = os.path.join(frappe.get_module_path(module), "report", name, name + ".js")
			if os.path.exists(path):
				with open(path, encoding="utf-8") as f:
					return f.read()
		except (frappe.DoesNotExistError, ImportError, KeyError):
			pass
	return report.javascript or ""


def report_filters(report) -> list[dict]:
	"""Filters of a report: the rows of its Filters table and the `filters` of its script."""
	out = {}
	for row in report.get("filters") or []:
		f = _filter(
			{
				"fieldname": row.fieldname,
				"label": _(row.label) if row.label else row.fieldname,
				"fieldtype": row.fieldtype,
				"options": row.options,
				"reqd": row.mandatory,
			}
		)
		if f:
			out[f["name"]] = f
	source = _filters_source(_strip_comments(_report_script(report)))
	for item in _split(source or ""):
		if not item.startswith("{"):
			continue
		f = _filter(_js_object(item))
		if f:
			out.setdefault(f["name"], f)
	return list(out.values())


# ---------------------------------------------------------------- build, cache, hook


def _build() -> list[dict]:
	cards = []
	registers = register_doctypes()
	doctypes = frappe.get_all(
		"DocType",
		filters={"istable": 0, "module": ("not in", list(MODULES_SKIPPED))},
		fields=["name", "module", "issingle", "is_submittable"],
		order_by="name asc",
	)
	for row in doctypes:
		if row.name.startswith("__"):
			continue
		cards.append(_doctype_card(row, registers))

	for row in frappe.get_all(
		"Report",
		filters={"disabled": 0, "module": ("not in", list(MODULES_SKIPPED))},
		fields=["name"],
		order_by="name asc",
	):
		report = frappe.get_doc("Report", row.name)
		cards.append(_card(f"report:{report.name}", "report", report.name, report.module, filters=report_filters(report)))

	for row in frappe.get_all(
		"Page",
		filters={"module": ("not in", list(MODULES_SKIPPED))},
		fields=["name", "title", "module"],
		order_by="name asc",
	):
		card = _card(f"page:{row.name}", "page", row.name, row.module)
		if row.title:
			card["label"] = _(row.title)
		cards.append(card)
	return cards


def _overlay(cards: list[dict]) -> list[dict]:
	"""Apply the declarations of the apps (hook `beeone_ai_cards`)."""
	declared = {}
	for path in frappe.get_hooks("beeone_ai_cards") or []:
		try:
			for card_id, data in (frappe.get_attr(path)() or {}).items():
				declared.setdefault(card_id, []).append(data or {})
		except Exception:
			frappe.log_error(title=f"AI cards {path}")
	if not declared:
		return cards
	out = []
	for card in cards:
		hidden = False
		for data in declared.get(card["id"], []):
			if data.get("hidden"):
				hidden = True
			if data.get("kind") in KINDS:
				card["kind"] = data["kind"]
			if data.get("opens"):
				card["opens"] = data["opens"]
			for other in data.get("supersedes") or []:
				card.setdefault("supersedes", [])
				if other not in card["supersedes"]:
					card["supersedes"].append(other)
			for word in data.get("synonyms") or []:
				if word not in card["synonyms"]:
					card["synonyms"].append(word)
			for example in data.get("examples") or []:
				card.setdefault("examples", [])
				if example not in card["examples"]:
					card["examples"].append(example)
		if not hidden:
			out.append(card)
	return out


def cards() -> list[dict]:
	"""All cards of the site, in the language of the site."""
	key = f"{CACHE_KEY}:{frappe.local.lang}"
	built = frappe.cache.get_value(key, generator=_build)
	return _overlay(copy.deepcopy(built))


def _roles_allow(allowed: list[str], roles: list[str]) -> bool:
	return not allowed or bool(set(allowed) & set(roles))


def _can_read(card: dict, user: str, roles: list[str]) -> bool:
	kind = card["id"].partition(":")[0]
	if kind == "report":
		allowed = get_custom_allowed_roles("report", card["name"]) or frappe.get_all(
			"Has Role", filters={"parent": card["name"], "parenttype": "Report"}, pluck="role"
		)
		ref = frappe.db.get_value("Report", card["name"], "ref_doctype")
		return _roles_allow(allowed, roles) and (
			not ref or not frappe.db.exists("DocType", ref) or bool(frappe.has_permission(ref, "report", user=user))
		)
	if kind == "page":
		allowed = frappe.get_all("Has Role", filters={"parent": card["name"], "parenttype": "Page"}, pluck="role")
		allowed += get_custom_allowed_roles("page", card["name"])
		return _roles_allow(allowed, roles)
	return bool(frappe.has_permission(card["name"], "read", user=user))


def cards_for_user(user: str | None = None) -> list[dict]:
	"""The cards the user may read: DocTypes by the permission to read, reports and pages by their roles."""
	user = user or frappe.session.user
	roles = frappe.get_roles(user)
	return [c for c in cards() if _can_read(c, user, roles)]


def card(card_id: str) -> dict | None:
	for c in cards():
		if c["id"] == card_id:
			return c
	return None
