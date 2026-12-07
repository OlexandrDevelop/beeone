# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""Read queries on a register: movements of a document, balance and turnover.

Every query of the movements goes through `frappe.get_list`, so the read permission of the register
DocType and the user permissions apply. The balance and the turnover are read from the totals tables where they can
be (totals_read.py, as 1C reads its totals), with the same rights. Country neutral.
"""

import frappe
from frappe import _
from frappe.beeone.registers import totals, totals_read
from frappe.beeone.registers.meta import get_register
from frappe.utils import cstr, flt, getdate

KIND_BALANCE = "Accumulation: Balance"
KIND_TURNOVER = "Accumulation: Turnover"
KIND_INFORMATION = ("Information: Periodic", "Information: Plain")
MOVEMENT_LIMIT = 5000

STANDARD_LABELS = {"name": "ID"}


def supports_balance(reg) -> bool:
	return reg.register_kind == KIND_BALANCE


def supports_slice(reg) -> bool:
	return reg.register_kind in KIND_INFORMATION


def supports_turnover(reg) -> bool:
	return reg.register_kind in (KIND_BALANCE, KIND_TURNOVER)


def _label(meta, fieldname: str) -> str:
	df = meta.get_field(fieldname)
	return _(df.label if df and df.label else STANDARD_LABELS.get(fieldname) or fieldname.replace("_", " ").title())


def _column(meta, fieldname: str, role: str) -> dict:
	df = meta.get_field(fieldname)
	fieldtype, options = (df.fieldtype, df.options) if df else ("Data", None)
	if fieldname == "registrar" and fieldtype == "Data" and meta.has_field("registrar_type"):
		# T-2739: the registrar is shown as a document («<вид> <номер> від <дата>»), not by its technical name
		fieldtype, options = "Dynamic Link", "registrar_type"
	return {
		"fieldname": fieldname,
		"label": _label(meta, fieldname),
		"fieldtype": fieldtype,
		"options": options,
		"role": role,
	}


def columns(reg, with_system: bool = True) -> list[dict]:
	"""Columns of the register for display: system fields first, then its fields in meta order."""
	meta = frappe.get_meta(reg.register_doctype)
	result, seen = [], set()

	def add(fieldname, role):
		if fieldname and fieldname not in seen and (meta.has_field(fieldname) or fieldname == "name"):
			seen.add(fieldname)
			result.append(_column(meta, fieldname, role))

	if with_system:
		for fieldname in (reg.line_no_field, reg.date_field, reg.time_field, reg.direction_field):
			add(fieldname, "System")
	for row in reg.fields:
		add(row.fieldname, row.role)
	return result


def link_titles(tables) -> dict[str, str]:
	"""Titles of the Link and Dynamic Link values in `tables`, an iterable of `(columns, rows)`.

	Keyed `Doctype::name` like the client cache. Names are collected over all tables first,
	so there is one `get_list` per linked doctype (in batches). Only doctypes that follow the
	standard rule (`title_field` + `show_title_field_in_link`, readable by the user) get titles.
	"""
	from frappe.desk import link_title

	names_by_doctype = {}
	for cols, rows in tables:
		for column in cols:
			fieldname, options = column.get("fieldname"), column.get("options")
			if not fieldname or not options:
				continue
			fieldtype = column.get("fieldtype")
			if fieldtype not in ("Link", "Dynamic Link"):
				continue
			for row in rows:
				value = row.get(fieldname)
				if not value:
					continue
				doctype = options if fieldtype == "Link" else row.get(options)
				if doctype:
					names_by_doctype.setdefault(doctype, set()).add(value)

	titles = {}
	for doctype, names in names_by_doctype.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		title_field = link_title.get_link_title_field(doctype)
		if not title_field:
			continue
		for name, title in link_title.get_link_titles(doctype, title_field, names).items():
			if title and title != name:
				titles[f"{doctype}::{name}"] = title
	return titles


def document_movements(doctype: str, name: str) -> list[dict]:
	"""Rows that the document wrote, one entry for every register that has rows.

	Registers the user cannot read and registers without rows are left out.
	"""
	from frappe.beeone.registers.meta import movement_registers

	frappe.has_permission(doctype, "read", name, throw=True)
	result = []
	for register in movement_registers(doctype):
		reg = get_register(register)
		if not frappe.has_permission(reg.register_doctype, "read"):
			continue
		cols = columns(reg)
		filters = {reg.registrar_field: name}
		if reg.registrar_type_field:
			filters[reg.registrar_type_field] = doctype
		order = f"{reg.line_no_field} asc, creation asc" if reg.line_no_field else "creation asc"
		rows = frappe.get_list(
			reg.register_doctype,
			filters=filters,
			fields=[c["fieldname"] for c in cols],
			order_by=order,
			limit_page_length=MOVEMENT_LIMIT + 1,
		)
		if not rows:
			continue
		entry = {
			"register": reg.name,
			"doctype": reg.register_doctype,
			"kind": reg.register_kind,
			"columns": cols,
			"rows": rows[:MOVEMENT_LIMIT],
			"truncated": len(rows) > MOVEMENT_LIMIT,
		}
		entries = accounting_entries(reg, filters, order)
		if entries is not None:
			entry["entries"] = entries
		result.append(entry)
	return result


def accounting_entries(reg, filters, order) -> list[dict] | None:
	"""Entries of an accounting register as debit / credit pairs for the movement viewer (like 1C):
	the account with its title, the subaccounts with their kind and the title of the value, the quantity,
	the currency and the currency amount of each side, the amount and the content of the entry.
	None when the register has no accounting mapping (beeone_accounting_totals)."""
	from frappe.beeone.accounting_totals import mapping_for
	from frappe.desk import link_title

	mapping = mapping_for(reg)
	if not mapping:
		return None
	meta = frappe.get_meta(reg.register_doctype)
	chart = frappe.get_cached_doc("Chart of Accounts", mapping["chart"])

	def companion(slot: str, what: str) -> str | None:
		# subconto_dr_1 -> subconto_dr_doctype_1 / subconto_dr_kind_1, when the register stores them
		head, _sep, n = slot.rpartition("_")
		fieldname = f"{head}_{what}_{n}"
		return fieldname if meta.has_field(fieldname) else None

	sides = ("debit", "credit")
	fields = {mapping["amount"]}
	for side in sides:
		fields.add(mapping["account"][side])
		for key in ("quantity", "currency", "currency_amount"):
			if mapping.get(key, {}).get(side):
				fields.add(mapping[key][side])
		for slot in mapping["subconto"][side]:
			fields.add(slot)
			fields.update(f for f in (companion(slot, "doctype"), companion(slot, "kind")) if f)
	for extra in ("content", "line_no"):
		if meta.has_field(extra):
			fields.add(extra)
	if reg.line_no_field:
		fields.add(reg.line_no_field)
	rows = frappe.get_all(
		reg.register_doctype,
		filters=filters,
		fields=sorted(fields),
		order_by=order,
		limit_page_length=MOVEMENT_LIMIT,
	)

	accounts, kinds, names_by_doctype = {}, {}, {}

	def title_field_of(doctype):
		# the link title rule, else the DocType's own title field (a code "902" reads as "902 Cost of sales")
		field = link_title.get_link_title_field(doctype)
		if field:
			return field
		title = (frappe.get_meta(doctype).title_field or "").strip()
		return title if title and title != "name" and frappe.has_permission(doctype, "read") else None

	def account(name):
		if name and name not in accounts:
			doc = frappe.db.get_value(chart.account_doctype, name, "*", as_dict=True) or {}
			definitions = frappe.get_all(
				frappe.get_meta(chart.account_doctype).get_field(chart.subconto_table_field).options,
				filters={"parent": name, "parenttype": chart.account_doctype},
				fields=[chart.subconto_type_field],
				order_by="idx asc",
			)
			title_field = title_field_of(chart.account_doctype)
			accounts[name] = {
				"title": doc.get(title_field) if title_field else "",
				"kinds": [d.get(chart.subconto_type_field) for d in definitions],
			}
		return accounts.get(name) or {"title": "", "kinds": []}

	def kind_info(kind):
		if kind and kind not in kinds:
			info = {"label": kind, "doctype": ""}
			if chart.subconto_type_doctype and frappe.db.exists(chart.subconto_type_doctype, kind):
				doc = frappe.get_cached_doc(chart.subconto_type_doctype, kind)
				title_field = frappe.get_meta(chart.subconto_type_doctype).title_field
				info = {
					"label": _(doc.get(title_field) if title_field else kind),
					"doctype": doc.get(chart.subconto_reference_doctype_field) or "",
				}
			kinds[kind] = info
		return kinds.get(kind) or {"label": "", "doctype": ""}

	result = []
	for row in rows:
		item = {
			"line_no": row.get(reg.line_no_field) if reg.line_no_field else None,
			"amount": row.get(mapping["amount"]),
			"content": row.get("content") or "",
		}
		for side in sides:
			name = row.get(mapping["account"][side])
			acc = account(name)
			subconto = []
			for n, slot in enumerate(mapping["subconto"][side]):
				kind = row.get(companion(slot, "kind")) if companion(slot, "kind") else None
				kind = kind or (acc["kinds"][n] if n < len(acc["kinds"]) else None)
				info = kind_info(kind)
				doctype = (row.get(companion(slot, "doctype")) if companion(slot, "doctype") else None) or info["doctype"]
				value = row.get(slot)
				if not value and not kind:
					continue
				if value and doctype:
					names_by_doctype.setdefault(doctype, set()).add(value)
				subconto.append({"kind": info["label"], "doctype": doctype or "", "value": value or ""})
			item[side] = {
				"account": name or "",
				"title": acc["title"] or "",
				"subconto": subconto,
				"quantity": row.get(mapping.get("quantity", {}).get(side)) or 0,
				"currency": row.get(mapping.get("currency", {}).get(side)) or "",
				"currency_amount": row.get(mapping.get("currency_amount", {}).get(side)) or 0,
			}
		result.append(item)

	titles = {}
	for doctype, names in names_by_doctype.items():
		if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
			continue
		title_field = title_field_of(doctype)
		if title_field:
			for name, title in link_title.get_link_titles(doctype, title_field, names).items():
				titles[(doctype, name)] = title
	for item in result:
		for side in sides:
			for sub in item[side]["subconto"]:
				sub["title"] = titles.get((sub["doctype"], sub["value"])) or sub["value"]
	return result


def _check_group_by(reg, group_by) -> list[str]:
	dims = totals.dimensions(reg)
	group_by = list(dims if group_by is None else group_by)
	unknown = [f for f in group_by if f not in dims]
	if unknown:
		frappe.throw(_("{0} is not a dimension of register {1}").format(", ".join(unknown), reg.name))
	return group_by


def _check_filters(reg, filters) -> list:
	"""Filters by dimension values: `{dimension: value | [values] | [operator, value]}`."""
	dims = totals.dimensions(reg)
	result = []
	for fieldname, value in (filters or {}).items():
		if fieldname not in dims:
			frappe.throw(_("{0} is not a dimension of register {1}").format(fieldname, reg.name))
		if isinstance(value, list | tuple):
			if len(value) == 2 and isinstance(value[0], str) and value[0].lower() in _OPERATORS:
				result.append([reg.register_doctype, fieldname, value[0], value[1]])
			else:
				result.append([reg.register_doctype, fieldname, "in", list(value)])
		else:
			result.append([reg.register_doctype, fieldname, "=", value])
	return result


_OPERATORS = ("=", "!=", "<", ">", "<=", ">=", "in", "not in", "like", "not like", "is")


def _resources(reg, resources) -> list[str]:
	available = totals.resources(reg)
	resources = list(available if not resources else resources)
	unknown = [f for f in resources if f not in available]
	if unknown:
		frappe.throw(_("{0} is not a resource of register {1}").format(", ".join(unknown), reg.name))
	return resources


def _aggregate(reg, filters: list, group_by: list[str], resources: list[str]) -> list[dict]:
	fields = [*group_by, *[{"SUM": f, "as": f} for f in resources]]
	rows = frappe.get_list(
		reg.register_doctype,
		filters=filters,
		fields=fields,
		group_by=", ".join(group_by) or None,
		order_by=", ".join(f"{f} asc" for f in group_by) or None,
		limit_page_length=0,
	)
	# a sum without rows is one row of NULLs
	return [row for row in rows if any(row.get(f) is not None for f in resources)]


def balance(register: str, at=None, filters=None, group_by=None, resources=None) -> list[dict]:
	"""Balance of the resources on the end of day `at` (today when empty), grouped by dimensions."""
	reg = get_register(register)
	if not supports_balance(reg):
		frappe.throw(_("Register {0} has no balance").format(reg.name))
	frappe.has_permission(reg.register_doctype, "read", throw=True)
	query = _check_filters(reg, filters)
	group_by, resources = _check_group_by(reg, group_by), _resources(reg, resources)
	# from the totals tables (as 1C): the movements are read only near the date, never from the start of the books
	fast = totals_read.balance(reg, at or getdate(), filters, group_by, resources)
	if fast is not None:
		return fast
	query.append([reg.register_doctype, reg.date_field, "<=", getdate(at)])
	return _aggregate(reg, query, group_by, resources)


def turnover(register: str, start, end, filters=None, group_by=None, resources=None) -> list[dict]:
	"""Net turnover of the resources from `start` to `end`, both days included."""
	reg = get_register(register)
	if not supports_turnover(reg):
		frappe.throw(_("Register {0} has no turnover").format(reg.name))
	frappe.has_permission(reg.register_doctype, "read", throw=True)
	start, end = getdate(start), getdate(end)
	if start > end:
		frappe.throw(_("The start of the period is after its end"))
	query = _check_filters(reg, filters)
	group_by, resources = _check_group_by(reg, group_by), _resources(reg, resources)
	# the whole months from the monthly totals, the cut months from the movements
	fast = totals_read.turnover(reg, start, end, filters, group_by, resources)
	if fast is not None:
		return fast
	query.append([reg.register_doctype, reg.date_field, "between", [start, end]])
	return _aggregate(reg, query, group_by, resources)


def balance_and_turnover(
	register: str,
	start,
	end,
	filters=None,
	group_by=None,
	resources=None,
) -> list[dict]:
	"""Opening balance, inflows, outflows, and closing balance of the resources from `start` to `end`."""
	reg = get_register(register)
	if not supports_balance(reg):
		frappe.throw(_("Register {0} has no balance").format(reg.name))
	frappe.has_permission(reg.register_doctype, "read", throw=True)
	start, end = getdate(start), getdate(end)
	if start > end:
		frappe.throw(_("The start of the period is after its end"))

	from frappe.model.meta import get_field_precision
	from frappe.utils import add_days, flt

	res_list = _resources(reg, resources)
	grp_list = _check_group_by(reg, group_by)
	base_query = _check_filters(reg, filters)

	# Get precision for each resource
	meta = frappe.get_meta(reg.register_doctype)
	precision = {res: get_field_precision(meta.get_field(res)) or 9 for res in res_list}

	# 1. Opening balance on day before start
	prev_day = add_days(start, -1)
	# the opening balance from the totals (as 1C); the inflows and outflows of the period from its movements
	opening_rows = totals_read.balance(reg, prev_day, filters, grp_list, res_list)
	if opening_rows is None:
		opening_query = [*base_query, [reg.register_doctype, reg.date_field, "<=", prev_day]]
		opening_rows = _aggregate(reg, opening_query, grp_list, res_list)

	# 2. Period turnovers: inflows (> 0) and outflows (< 0)
	period_query = [*base_query, [reg.register_doctype, reg.date_field, "between", [start, end]]]

	def row_key(row):
		return tuple(row.get(g) for g in grp_list)

	results = {}
	for r in opening_rows:
		k = row_key(r)
		results[k] = {g: r.get(g) for g in grp_list}
		for res in res_list:
			val = flt(r.get(res) or 0, precision[res])
			results[k][f"opening_{res}"] = val
			results[k][f"inflow_{res}"] = 0.0
			results[k][f"outflow_{res}"] = 0.0
			if len(res_list) == 1:
				results[k]["opening"] = val
				results[k]["inflow"] = 0.0
				results[k]["outflow"] = 0.0

	for res in res_list:
		inflow_query = [*period_query, [reg.register_doctype, res, ">", 0]]
		inflow_rows = _aggregate(reg, inflow_query, grp_list, [res])
		for r in inflow_rows:
			k = row_key(r)
			if k not in results:
				results[k] = {g: r.get(g) for g in grp_list}
				for other_res in res_list:
					results[k][f"opening_{other_res}"] = 0.0
					results[k][f"inflow_{other_res}"] = 0.0
					results[k][f"outflow_{other_res}"] = 0.0
				if len(res_list) == 1:
					results[k]["opening"] = 0.0
					results[k]["inflow"] = 0.0
					results[k]["outflow"] = 0.0
			val = flt(r.get(res) or 0, precision[res])
			results[k][f"inflow_{res}"] = val
			if len(res_list) == 1:
				results[k]["inflow"] = val

		outflow_query = [*period_query, [reg.register_doctype, res, "<", 0]]
		outflow_rows = _aggregate(reg, outflow_query, grp_list, [res])
		for r in outflow_rows:
			k = row_key(r)
			if k not in results:
				results[k] = {g: r.get(g) for g in grp_list}
				for other_res in res_list:
					results[k][f"opening_{other_res}"] = 0.0
					results[k][f"inflow_{other_res}"] = 0.0
					results[k][f"outflow_{other_res}"] = 0.0
				if len(res_list) == 1:
					results[k]["opening"] = 0.0
					results[k]["inflow"] = 0.0
					results[k]["outflow"] = 0.0
			val = flt(abs(flt(r.get(res) or 0)), precision[res])
			results[k][f"outflow_{res}"] = val
			if len(res_list) == 1:
				results[k]["outflow"] = val

	out = []
	for k, data in results.items():
		for res in res_list:
			op = data.get(f"opening_{res}", 0.0)
			inf = data.get(f"inflow_{res}", 0.0)
			outf = data.get(f"outflow_{res}", 0.0)
			data[f"closing_{res}"] = flt(op + inf - outf, precision[res])
		if len(res_list) == 1:
			op = data.get("opening", 0.0)
			inf = data.get("inflow", 0.0)
			outf = data.get("outflow", 0.0)
			data["closing"] = flt(op + inf - outf, precision[res_list[0]])
		out.append(data)
	return out


def current_balance(register: str, filters=None, lock: bool = False, resources=None, ignore_permissions: bool = False) -> list[dict]:
	"""Current balance of the resources from the current totals table.

	When `lock` is True, takes a FOR UPDATE row lock on the matching keys in sorted order.
	Row-level User Permissions (restrict_rows) are enforced on restricting dimensions, unless `ignore_permissions`:
	the balance control of a posting is a check of the system, not a reading of the user (a cashier posts a sale
	without a right to read the stock register).
	"""
	reg = get_register(register)
	if not totals.has_current(reg):
		frappe.throw(_("Register {0} has no current balance totals").format(reg.name))
	if not ignore_permissions:
		frappe.has_permission(reg.register_doctype, "read", throw=True)
	dims = totals.dimensions(reg)
	res = _resources(reg, resources)
	table = totals.current_table(reg.name)

	effective_filters = dict(filters or {})
	for fieldname in effective_filters:
		if fieldname not in dims:
			frappe.throw(_("{0} is not a dimension of register {1}").format(fieldname, reg.name))

	from frappe.beeone.registers import rights

	allowed = {} if ignore_permissions else rights.allowed_values(reg.register_doctype)
	for fieldname, valid in allowed.items():
		if valid is None:
			continue
		if not valid:
			return []
		if fieldname in effective_filters:
			val = effective_filters[fieldname]
			if isinstance(val, list | tuple):
				common = [v for v in val if v in valid]
				if not common:
					return []
				effective_filters[fieldname] = common
			else:
				if val not in valid:
					return []
		else:
			effective_filters[fieldname] = valid

	from frappe.beeone import db

	rows = db.select_current(table, dims, res, filters=effective_filters, lock=lock)
	if not totals.is_deferred(reg):
		return rows
	# totals written at the commit: the own pending deltas of this transaction belong to the current balance
	where, params = [], []
	for fieldname, value in effective_filters.items():
		if isinstance(value, list | tuple):
			if not value:
				return rows
			where.append(f"{db.quote(fieldname)} IN ({', '.join(['%s'] * len(value))})")
			params.extend(cstr(v) for v in value)
		else:
			where.append(f"{db.quote(fieldname)} = %s")
			params.append(cstr(value))
	pending = totals.pending_rows(reg, dims, res, where, params, monthly=False)
	if not pending:
		return rows
	merged = {tuple(cstr(r.get(d)) for d in dims): r for r in rows}
	for p in pending:
		if not any(abs(flt(p.get(r))) > 1e-12 for r in res):
			continue  # a delta that nets out writes no row at the flush either
		key = tuple(cstr(p.get(d)) for d in dims)
		row = merged.setdefault(key, frappe._dict({**{d: p.get(d) for d in dims}, **dict.fromkeys(res, 0)}))
		for r in res:
			row[r] = flt(row.get(r)) + flt(p.get(r))
	return [merged[k] for k in sorted(merged)]


def lowest_balance_from(register: str, moment, filters: dict, resource: str, exclude=None) -> float:
	"""The lowest balance of `resource` of one key from `moment` on: after every movement at or after the moment,
	and at the end. A posting in the past (or an unposting) must not make it negative at any of these points.

	`moment` is (date, time) or a Moment; `filters` give every dimension of the key (an empty value is a blank one).
	`exclude` = (doctype, name): without the rows of this registrar (the balance as if it were not posted).
	No permission check: it is the balance control of a posting.
	"""
	reg = get_register(register)
	dims = totals.dimensions(reg)
	if resource not in totals.resources(reg):
		frappe.throw(_("{0} is not a resource of register {1}").format(resource, reg.name))
	conditions, values = [], {}
	for i, (fieldname, value) in enumerate((filters or {}).items()):
		if fieldname not in dims:
			frappe.throw(_("{0} is not a dimension of register {1}").format(fieldname, reg.name))
		if value in (None, ""):
			conditions.append(f"(`{fieldname}` IS NULL OR `{fieldname}` = '')")
		else:
			conditions.append(f"`{fieldname}` = %(v{i})s")
			values[f"v{i}"] = value
	if exclude:
		registrar = f"`{reg.registrar_field}` != %(own)s"
		if reg.registrar_type_field:
			registrar = f"({registrar} OR `{reg.registrar_type_field}` != %(own_type)s)"
		conditions.append(registrar)
		values.update(own_type=exclude[0], own=exclude[1])
	where = " AND ".join(conditions) or "1 = 1"
	values["day"] = getdate(moment[0])
	date_field, time_field = reg.date_field, reg.time_field
	order = ", ".join(f"`{f}`" for f in (date_field, time_field, "creation", "name") if f)
	if time_field:
		seconds = int(moment[1].total_seconds()) if hasattr(moment[1], "total_seconds") else 0
		values["time"] = f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
		moment_time = f", `{time_field}` AS moment_time"
		after = "(moment_day > %(day)s OR (moment_day = %(day)s AND moment_time >= %(time)s))"
	else:
		moment_time = ""
		after = "moment_day >= %(day)s"
	lowest = frappe.db.sql(
		f"""SELECT MIN(running) FROM (
			SELECT SUM(`{resource}`) OVER (ORDER BY {order} ROWS UNBOUNDED PRECEDING) AS running,
				`{date_field}` AS moment_day{moment_time}
			FROM `tab{reg.register_doctype}` WHERE {where}) AS movements
		WHERE {after}""",
		values,
	)[0][0]
	total = frappe.db.sql(f"SELECT COALESCE(SUM(`{resource}`), 0) FROM `tab{reg.register_doctype}` WHERE {where}", values)[0][0]
	return min(float(total or 0), float(lowest)) if lowest is not None else float(total or 0)


def slice_last(
	register: str,
	at=None,
	filters=None,
	group_by=None,
	fields=None,
	fallback_empty=None,
	first: bool = False,
) -> list[dict]:
	"""The latest value of every key of an information register on the end of day `at` (today when empty).

	`filters` maps a dimension to a value or to a list of values. `group_by` lists the dimensions that make
	the key (all dimensions when empty); the row with the latest period of each key is returned, with its
	period, resources, attributes and the extra `fields`. A row of one key with the same date is chosen by
	its time, then by its creation. `fallback_empty` lists dimensions that fall back to the empty value when
	a key has no row for the filtered value, like a characteristic that has no price of its own.
	With `first` the earliest row on or after `at` is returned instead.
	"""
	reg = get_register(register)
	if not supports_slice(reg):
		frappe.throw(_("Register {0} is not an information register").format(reg.name))
	frappe.has_permission(reg.register_doctype, "read", throw=True)
	if not reg.date_field:
		frappe.throw(_("Register {0} has no date field").format(reg.name))

	dims = totals.dimensions(reg)
	meta = frappe.get_meta(reg.register_doctype)
	permitted = set(meta.get_permitted_fieldnames())

	def readable(fieldname):
		# a dimension of a higher permission level cannot key, filter or fall back a slice: that would tell its values
		if fieldname not in permitted:
			frappe.throw(
				_("You have no permission to read field {0} of register {1}").format(fieldname, reg.name),
				frappe.PermissionError,
			)

	# the default key holds the dimensions the user may read
	group_by = [d for d in dims if d in permitted] if group_by is None else _check_group_by(reg, group_by)
	for fieldname in group_by:
		readable(fieldname)
	for fieldname in filters or {}:
		if fieldname not in dims:
			frappe.throw(_("{0} is not a dimension of register {1}").format(fieldname, reg.name))
		readable(fieldname)
	fallback_empty = list(fallback_empty or [])
	for fieldname in fallback_empty:
		if fieldname not in dims:
			frappe.throw(_("{0} is not a dimension of register {1}").format(fieldname, reg.name))
		readable(fieldname)
	for fieldname in fields or []:
		if not meta.has_field(fieldname):
			frappe.throw(_("{0} is not a field of register {1}").format(fieldname, reg.name))
		readable(fieldname)

	from frappe.beeone.registers import rights

	restrict = rights.restrictions(reg.register_doctype)
	# the query needs the key columns; those of a higher permission level are cut from the rows at the end
	columns = [
		*group_by,
		reg.date_field,
		*([reg.time_field] if reg.time_field else []),
		*[row.fieldname for row in reg.fields if row.role != "Dimension"],
		*(fields or []),
	]
	hidden = {c for c in columns if c not in permitted}
	day = getdate(at)

	from frappe.beeone import db
	from frappe.query_builder.utils import prepare_query

	def run(flt_values: dict) -> list[dict]:
		restrict_now = restrict
		readable = None
		if frappe.session.user != "Administrator":
			query_filters = [[reg.register_doctype, f, "in" if isinstance(v, list | tuple) else "=", v] for f, v in flt_values.items()]
			query_filters.append([reg.register_doctype, reg.date_field, "<=" if not first else ">=", day])
			q = frappe.get_list(
				reg.register_doctype, filters=query_filters, fields=["name"], order_by=None, run=False
			)
			readable = prepare_query(q)
		return db.select_last(
			reg.register_doctype,
			group_by,
			columns,
			reg.date_field,
			day,
			reg.time_field,
			flt_values,
			first,
			restrict_now,
			readable,
		)

	def with_fallback(flt_values: dict, pending: list[str]) -> list[dict]:
		if not pending:
			return run(flt_values)
		field, rest = pending[0], pending[1:]
		value = flt_values.get(field)
		rows = with_fallback(flt_values, rest)
		if value in (None, "") or isinstance(value, list | tuple):
			return rows
		found = {_key(row, group_by, field): row for row in with_fallback({**flt_values, field: ""}, rest)}
		found.update({_key(row, group_by, field): row for row in rows})
		return [found[key] for key in sorted(found, key=lambda key: tuple(cstr(part) for part in key))]

	rows = with_fallback(dict(filters or {}), fallback_empty)
	for row in rows:
		for fieldname in hidden:
			row.pop(fieldname, None)
	return rows


def _key(row: dict, group_by: list[str], skip: str) -> tuple:
	return tuple(row.get(f) for f in group_by if f != skip)


def slice_first(register: str, at=None, filters=None, group_by=None, fields=None, fallback_empty=None) -> list[dict]:
	"""The earliest value of every key on or after the day `at`. See `slice_last`."""
	return slice_last(register, at, filters, group_by, fields, fallback_empty, first=True)
