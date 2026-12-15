# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Read-only analytical PostgreSQL views and SQL security guard for the BeeOne AI assistant."""

import frappe
from frappe import _
from sqlglot import exp

from beeone_app.sales.sales_register_queries import COST_RIGHT, _can_see_cost

COST_VIEWS = {"v_hf_stock_age", "v_hf_production_variance"}
COST_TABLES = {
	"tabStock",
	"tabProduction",
	"tabProduction Material",
	"tabProduction Product",
	"tabProduction Order",
	"tabStock Cost Adjustment",
	"tabStock Surplus",
	"tabStock Write Off",
}
COST_COLUMNS = {"cost", "amount", "materials_cost", "labour_cost", "total_cost", "planned_cost", "unit_cost"}

VIEW_DEFS = [
	{
		"name": "v_hf_stock_age",
		"doctypes": ["Stock", "Item", "Business Unit", "Sales Register", "Item Price"],
		"org_scoped": True,
		"description": "Current warehouse stock with cost, unit_cost, days_since_sale, days_since_receipt, sale_price, max_break_even_discount_pct",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_stock_age AS
			WITH stock_bal AS (
				SELECT
					organization,
					warehouse,
					item,
					sum(qty) AS qty,
					sum(amount) AS amount,
					max(CASE WHEN qty < 0 THEN posting_date END) AS last_out_date,
					max(CASE WHEN qty > 0 THEN posting_date END) AS last_receipt_date
				FROM "tabStock"
				GROUP BY organization, warehouse, item
				HAVING sum(qty) > 0.0001
			),
			last_sale AS (
				SELECT DISTINCT ON (organization, item)
					organization,
					item,
					posting_date AS last_sale_date,
					CASE WHEN qty > 0 THEN round((amount / NULLIF(qty, 0))::numeric, 2) END AS last_sale_price
				FROM "tabSales Register"
				WHERE qty > 0
				ORDER BY organization, item, posting_date DESC, posting_time DESC
			),
			list_price AS (
				SELECT DISTINCT ON (ip.item)
					ip.item,
					ip.price AS list_price
				FROM "tabItem Price" ip
				JOIN "tabPrice Type" pt ON pt.name = ip.price_type
				WHERE coalesce(pt.for_sale, 0) = 1
				ORDER BY ip.item, ip.period DESC
			)
			SELECT
				sb.organization,
				sb.warehouse,
				coalesce(bu.title, sb.warehouse) AS warehouse_name,
				sb.item,
				coalesce(it.item_name, sb.item) AS item_name,
				round(sb.qty::numeric, 3) AS qty,
				round(sb.amount::numeric, 2) AS amount,
				round((sb.amount / NULLIF(sb.qty, 0))::numeric, 2) AS unit_cost,
				coalesce(ls.last_sale_date, sb.last_out_date) AS last_sale_date,
				sb.last_receipt_date,
				(CURRENT_DATE - coalesce(ls.last_sale_date, sb.last_out_date, sb.last_receipt_date))::integer AS days_since_sale,
				(CURRENT_DATE - sb.last_receipt_date)::integer AS days_since_receipt,
				ls.last_sale_price,
				lp.list_price,
				coalesce(lp.list_price, ls.last_sale_price) AS sale_price,
				CASE
					WHEN coalesce(lp.list_price, ls.last_sale_price) > 0
					THEN round(((coalesce(lp.list_price, ls.last_sale_price) - (sb.amount / NULLIF(sb.qty, 0))) / coalesce(lp.list_price, ls.last_sale_price) * 100)::numeric, 1)
				END AS max_break_even_discount_pct
			FROM stock_bal sb
			LEFT JOIN "tabItem" it ON it.name = sb.item
			LEFT JOIN "tabBusiness Unit" bu ON bu.name = sb.warehouse
			LEFT JOIN last_sale ls ON ls.organization = sb.organization AND ls.item = sb.item
			LEFT JOIN list_price lp ON lp.item = sb.item
		""",
	},
	{
		"name": "v_hf_debt_aging",
		"doctypes": ["Customer Settlements", "Supplier Settlements", "Counterparty"],
		"org_scoped": True,
		"description": "Customer and supplier net_debt with oldest unpaid document date and aging_days",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_debt_aging AS
			WITH raw_settlements AS (
				SELECT 'customer'::text AS kind, organization, counterparty, settlement_document, settlement_type, amount, posting_date
				FROM "tabCustomer Settlements"
				UNION ALL
				SELECT 'supplier'::text AS kind, organization, counterparty, settlement_document, settlement_type, amount, posting_date
				FROM "tabSupplier Settlements"
			),
			by_doc AS (
				SELECT
					kind,
					organization,
					counterparty,
					coalesce(settlement_document, '') AS doc,
					sum(CASE WHEN settlement_type = 'debt' THEN amount ELSE 0 END) AS doc_debt,
					min(posting_date) AS doc_date
				FROM raw_settlements
				GROUP BY kind, organization, counterparty, coalesce(settlement_document, '')
				HAVING sum(CASE WHEN settlement_type = 'debt' THEN amount ELSE 0 END) >= 0.01
			),
			agg AS (
				SELECT
					kind,
					organization,
					counterparty,
					sum(CASE WHEN settlement_type = 'debt' THEN amount ELSE 0 END) AS debt,
					sum(CASE WHEN settlement_type = 'advance' THEN amount ELSE 0 END) AS advance,
					max(posting_date) AS last_movement_date
				FROM raw_settlements
				GROUP BY kind, organization, counterparty
			)
			SELECT
				a.kind,
				a.organization,
				a.counterparty,
				coalesce(c.counterparty_name, a.counterparty) AS counterparty_name,
				round(a.debt::numeric, 2) AS debt,
				round(a.advance::numeric, 2) AS advance,
				round((a.debt - a.advance)::numeric, 2) AS net_debt,
				min(d.doc_date) AS oldest_debt_date,
				a.last_movement_date,
				CASE
					WHEN (a.debt - a.advance) >= 0.01 AND min(d.doc_date) IS NOT NULL
					THEN (CURRENT_DATE - min(d.doc_date))::integer
					ELSE 0
				END AS aging_days
			FROM agg a
			LEFT JOIN "tabCounterparty" c ON c.name = a.counterparty
			LEFT JOIN by_doc d ON d.kind = a.kind AND d.organization = a.organization AND d.counterparty = a.counterparty
			WHERE abs(a.debt) >= 0.01 OR abs(a.advance) >= 0.01
			GROUP BY a.kind, a.organization, a.counterparty, c.counterparty_name, a.debt, a.advance, a.last_movement_date
		""",
	},
	{
		"name": "v_hf_payment_plan",
		"doctypes": ["Payment Calendar", "Payment Request", "Counterparty"],
		"org_scoped": True,
		"description": "Scheduled inflows/outflows from Payment Calendar and open Payment Requests",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_payment_plan AS
			SELECT
				'calendar'::text AS source,
				pc.organization,
				pc.payment_date,
				pc.direction,
				pc.counterparty,
				coalesce(c.counterparty_name, pc.counterparty) AS counterparty_name,
				pc.cash_flow_item,
				pc.planning_document_type AS document_type,
				pc.planning_document AS document,
				round(sum(pc.amount)::numeric, 2) AS amount,
				''::text AS approval_state
			FROM "tabPayment Calendar" pc
			LEFT JOIN "tabCounterparty" c ON c.name = pc.counterparty
			GROUP BY pc.organization, pc.payment_date, pc.direction, pc.counterparty, c.counterparty_name, pc.cash_flow_item, pc.planning_document_type, pc.planning_document
			HAVING abs(sum(pc.amount)) >= 0.01
			UNION ALL
			SELECT
				'request'::text AS source,
				pr.organization,
				pr.payment_date,
				'payment'::text AS direction,
				pr.counterparty,
				coalesce(c.counterparty_name, pr.counterparty) AS counterparty_name,
				pr.cash_flow_item,
				'Payment Request'::text AS document_type,
				pr.name AS document,
				round((coalesce(pr.document_amount, 0) - coalesce(pr.paid_amount, 0))::numeric, 2) AS amount,
				coalesce(pr.approval_state, '') AS approval_state
			FROM "tabPayment Request" pr
			LEFT JOIN "tabCounterparty" c ON c.name = pr.counterparty
			WHERE pr.docstatus = 1
			  AND coalesce(pr.deletion_mark, 0) = 0
			  AND (coalesce(pr.document_amount, 0) - coalesce(pr.paid_amount, 0)) >= 0.01
		""",
	},
	{
		"name": "v_hf_unlinked_payments",
		"doctypes": ["Bank Payment", "Bank Receipt", "Cash Payment", "Cash Receipt", "Counterparty"],
		"org_scoped": True,
		"description": "Posted bank and cash payments/receipts missing settlement/invoice/order links or counterparty",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_unlinked_payments AS
			SELECT
				'Bank Payment'::text AS doctype,
				bp.name,
				bp.posting_date,
				bp.organization,
				bp.operation_kind,
				bp.counterparty,
				coalesce(c.counterparty_name, bp.counterparty) AS counterparty_name,
				round(coalesce(bp.document_amount, 0)::numeric, 2) AS document_amount,
				bp.payment_purpose AS purpose
			FROM "tabBank Payment" bp
			LEFT JOIN "tabCounterparty" c ON c.name = bp.counterparty
			WHERE bp.docstatus = 1 AND coalesce(bp.deletion_mark, 0) = 0
			  AND NOT EXISTS (
				SELECT 1 FROM "tabBank Payment Detail" d
				WHERE d.parent = bp.name
				  AND (coalesce(d.settlement_document, '') <> '' OR coalesce(d.invoice, '') <> '' OR coalesce(d."order", '') <> '')
			  )
			UNION ALL
			SELECT
				'Bank Receipt'::text AS doctype,
				br.name,
				br.posting_date,
				br.organization,
				br.operation_kind,
				br.counterparty,
				coalesce(c.counterparty_name, br.counterparty) AS counterparty_name,
				round(coalesce(br.document_amount, 0)::numeric, 2) AS document_amount,
				br.payment_purpose AS purpose
			FROM "tabBank Receipt" br
			LEFT JOIN "tabCounterparty" c ON c.name = br.counterparty
			WHERE br.docstatus = 1 AND coalesce(br.deletion_mark, 0) = 0
			  AND NOT EXISTS (
				SELECT 1 FROM "tabBank Receipt Payment Detail" d
				WHERE d.parent = br.name
				  AND (coalesce(d.settlement_document, '') <> '' OR coalesce(d.invoice, '') <> '' OR coalesce(d."order", '') <> '')
			  )
			UNION ALL
			SELECT
				'Cash Payment'::text AS doctype,
				cp.name,
				cp.posting_date,
				cp.organization,
				cp.operation_kind,
				cp.counterparty,
				coalesce(c.counterparty_name, cp.counterparty) AS counterparty_name,
				round(coalesce(cp.document_amount, 0)::numeric, 2) AS document_amount,
				cp.basis AS purpose
			FROM "tabCash Payment" cp
			LEFT JOIN "tabCounterparty" c ON c.name = cp.counterparty
			WHERE cp.docstatus = 1 AND coalesce(cp.deletion_mark, 0) = 0
			  AND NOT EXISTS (
				SELECT 1 FROM "tabCash Payment Detail" d
				WHERE d.parent = cp.name
				  AND (coalesce(d.settlement_document, '') <> '' OR coalesce(d.invoice, '') <> '' OR coalesce(d."order", '') <> '')
			  )
			UNION ALL
			SELECT
				'Cash Receipt'::text AS doctype,
				cr.name,
				cr.posting_date,
				cr.organization,
				cr.operation_kind,
				cr.counterparty,
				coalesce(c.counterparty_name, cr.counterparty) AS counterparty_name,
				round(coalesce(cr.document_amount, 0)::numeric, 2) AS document_amount,
				cr.basis AS purpose
			FROM "tabCash Receipt" cr
			LEFT JOIN "tabCounterparty" c ON c.name = cr.counterparty
			WHERE cr.docstatus = 1 AND coalesce(cr.deletion_mark, 0) = 0
			  AND NOT EXISTS (
				SELECT 1 FROM "tabCash Receipt Payment Detail" d
				WHERE d.parent = cr.name
				  AND (coalesce(d.settlement_document, '') <> '' OR coalesce(d.invoice, '') <> '' OR coalesce(d."order", '') <> '')
			  )
		""",
	},
	{
		"name": "v_hf_production_variance",
		"doctypes": ["Production", "Production Order", "Production Product", "Item"],
		"org_scoped": True,
		"description": "Posted Production actual materials/labour/total cost vs Production Order planned_cost",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_production_variance AS
			SELECT
				p.name AS production,
				p.posting_date,
				p.organization,
				p.department,
				p.production_order,
				pp.item,
				coalesce(it.item_name, pp.item) AS item_name,
				round(coalesce(pp.qty, 0)::numeric, 3) AS produced_qty,
				round(coalesce(p.materials_cost, 0)::numeric, 2) AS materials_cost,
				round(coalesce(p.labour_cost, 0)::numeric, 2) AS labour_cost,
				round(coalesce(p.total_cost, 0)::numeric, 2) AS total_cost,
				round(coalesce(po.planned_cost, 0)::numeric, 2) AS planned_cost,
				round((coalesce(p.total_cost, 0) - coalesce(po.planned_cost, 0))::numeric, 2) AS variance_cost
			FROM "tabProduction" p
			LEFT JOIN "tabProduction Order" po ON po.name = p.production_order
			LEFT JOIN "tabProduction Product" pp ON pp.parent = p.name
			LEFT JOIN "tabItem" it ON it.name = pp.item
			WHERE p.docstatus = 1 AND coalesce(p.deletion_mark, 0) = 0
		""",
	},
	{
		"name": "v_hf_payroll_summary",
		"doctypes": ["Payroll Register", "Employee"],
		"org_scoped": True,
		"description": "Monthly payroll accrued, withheld, and employer_contribution by organization, department, and employee",
		"sql": """
			CREATE OR REPLACE VIEW v_hf_payroll_summary AS
			SELECT
				pr.organization,
				pr.pay_period,
				pr.department,
				pr.employee,
				coalesce(e.title, pr.employee) AS employee_name,
				pr.record_kind,
				round(sum(pr.amount)::numeric, 2) AS amount
			FROM "tabPayroll Register" pr
			LEFT JOIN "tabEmployee" e ON e.name = pr.employee
			GROUP BY pr.organization, pr.pay_period, pr.department, pr.employee, e.title, pr.record_kind
		""",
	},
]

_ensured_sites = set()


def views():
	"""Hook `beeone_ai_views`."""
	return [{"name": v["name"], "doctypes": v["doctypes"], "org_scoped": v["org_scoped"], "description": v["description"]} for v in VIEW_DEFS]


def ensure_views():
	"""Create or replace all BeeOne AI PostgreSQL views idempotently."""
	if frappe.db.db_type != "postgres":
		return
	for v in VIEW_DEFS:
		frappe.db.sql(v["sql"])
	try:
		from frappe.beeone.ai.sql import grant_readonly
		grant_readonly([v["name"] for v in VIEW_DEFS])
	except (ImportError, ModuleNotFoundError):
		pass
	_ensured_sites.add(frappe.local.site)


def drop_views():
	"""Hook `before_migrate`: PostgreSQL refuses ALTER of a column used by a view, so the views are dropped
	before the schema sync; `ensure_views` (after_migrate) creates them again."""
	if frappe.db.db_type != "postgres":
		return
	for v in VIEW_DEFS:
		frappe.db.sql(f'DROP VIEW IF EXISTS "{v["name"]}"')
	_ensured_sites.discard(frappe.local.site)


def _ensure_views_once():
	if frappe.local.site in _ensured_sites:
		return
	ensure_views()


def _has_cost_access():
	return _can_see_cost() or "System Manager" in frappe.get_roles()


def _check_cost_access(stmt, tables):
	if _has_cost_access():
		return
	for name, info in tables.items():
		if name in COST_VIEWS:
			raise frappe.PermissionError(_("Немає права «{0}»").format(COST_RIGHT))
		if info.get("kind") == "doctype" and name in COST_TABLES:
			raise frappe.PermissionError(_("Немає права «{0}»").format(COST_RIGHT))
	# Also guard cost columns on Sales Register (permlevel 2)
	if "tabSales Register" in tables:
		for node in stmt.find_all(exp.Star):
			if isinstance(node.parent, exp.Count):
				continue
			raise frappe.PermissionError(_("Немає права «{0}»").format(COST_RIGHT))
		for col in stmt.find_all(exp.Column):
			if (col.name or "").lower() in COST_COLUMNS:
				raise frappe.PermissionError(_("Немає права «{0}»").format(COST_RIGHT))


def sql_guard(stmt, tables, dialect="postgres"):
	"""Hook `beeone_ai_sql_guard`: ensure views exist, enforce cost right and organization isolation."""
	if any(info.get("kind") == "view" for info in tables.values()):
		_ensure_views_once()
	_check_cost_access(stmt, tables)

	from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _allowed_organizations

	allowed = _allowed_organizations()
	if allowed is None:
		return stmt
	if not allowed:
		raise frappe.PermissionError(_("Немає доступу до жодної організації"))

	allowed_literals = [exp.Literal.string(org) for org in allowed]
	filters = {}
	for name, info in tables.items():
		if info.get("kind") == "view" and info["view"].get("org_scoped"):
			filters[name] = exp.column("organization").isin(*allowed_literals)
		elif info.get("kind") == "doctype" and info["meta"].has_field("organization"):
			filters[name] = exp.column("organization").isin(*allowed_literals)
		elif info.get("kind") == "doctype" and info["meta"].istable:
			condition = _child_rows_of_organizations(info["doctype"], allowed_literals)
			if condition is not None:
				filters[name] = condition
	if not filters:
		return stmt

	def wrap_org_tables(node):
		if isinstance(node, exp.Table) and node.name in filters:
			alias = node.alias_or_name or node.name
			raw_table = node.copy()
			raw_table.set("alias", None)
			inner = exp.select("*").from_(raw_table).where(filters[node.name].copy())
			return exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier(alias, quoted=True)))
		return node

	return stmt.transform(wrap_org_tables)


def _child_rows_of_organizations(child_doctype, allowed_literals):
	"""The rows of a table part are of the organization of their document: `parenttype` + `parent` in the
	documents of the allowed organizations. A parent without an organization keeps all its rows."""
	from frappe.beeone.ai.sql import _parent_doctypes

	conditions = []
	unscoped = []
	for parent in sorted(_parent_doctypes(child_doctype)):
		if not frappe.get_meta(parent).has_field("organization"):
			unscoped.append(exp.Literal.string(parent))
			continue
		docs = (
			exp.select("name")
			.from_(exp.Table(this=exp.to_identifier(f"tab{parent}", quoted=True)))
			.where(exp.column("organization").isin(*allowed_literals))
		)
		conditions.append(
			exp.and_(
				exp.column("parenttype").eq(exp.Literal.string(parent)),
				exp.column("parent").isin(query=docs),
			)
		)
	if not conditions:
		return None
	if unscoped:
		conditions.append(exp.column("parenttype").isin(*unscoped))
	return exp.or_(*conditions)
