"""Одноразово (T-2717): угода 1С (Сделка = замовлення) у перенесених документах — для першої події з ПДВ як у 1С.

Перша подія 1С рахується за договором і угодою (vat/first_event_1c.py). Перенесення лишало рядок оплати без
замовлення, якщо замовлення «не підходило» HiveFirm (`doc_money.order_fits`), а накладні — з іншим замовленням.
Тут замовлення ставиться як у 1С (якщо воно перенесене): поле документа / рядка, без перепроведення. `totals` —
підсумки прибуткових накладних, додаткових витрат і замовлень постачальникам, перенесених без них (угода не бачила поставок).
`contracts` — «ПДВ першої події за замовленнями» договорів (1С «ВедениеВзаиморасчетов = ПоЗаказам»).

	bench --site <site> execute hivefirm.migration.utp.deals_1c.run --kwargs "{'dry': 1}"
	bench --site <site> execute hivefirm.migration.utp.deals_1c.totals --kwargs "{'dry': 1}"
	bench --site <site> execute hivefirm.migration.utp.deals_1c.contracts --kwargs "{'dry': 1}"
"""

import json

import frappe

from hivefirm.migration.utp.package import read_jsonl

EVENTS = (
	("РеализацияТоваровУслуг", "Sales Shipment", "customer_order"),
	("ПоступлениеТоваровУслуг", "Purchase Receipt", "supplier_order"),
)
PAYMENTS = (
	("ПлатежноеПоручениеВходящее", "Bank Receipt", "Bank Receipt Payment Detail"),
	("ПлатежноеПоручениеИсходящее", "Bank Payment", "Bank Payment Detail"),
	("ПриходныйКассовыйОрдер", "Cash Receipt", "Cash Receipt Payment Detail"),
	("РасходныйКассовыйОрдер", "Cash Payment", "Cash Payment Detail"),
)


def run(path="/home/frappe/utp-dump", dry=True):
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	orders = {(t, r): (dt, dn) for t, r, dt, dn in frappe.db.sql(
		"select onec_type, onec_ref, doctype, docname from utp_map where doctype in ('Customer Order', 'Supplier Order')")}

	def order_of(deal):
		deal = deal or {}
		return orders.get((deal.get("type"), deal.get("ref")))

	changed = {}
	for onec, doctype, field in EVENTS:
		names = dict(frappe.db.sql("select onec_ref, docname from utp_map where doctype=%s", doctype))
		for r in read_jsonl(f"{path}/documents/{onec}.jsonl"):
			name = names.get(r["Ссылка"]["ref"])
			target = order_of(r.get("Сделка"))
			if not name or not target or target[0] != {"customer_order": "Customer Order", "supplier_order": "Supplier Order"}[field]:
				continue
			if frappe.db.get_value(doctype, name, field) != target[1]:
				frappe.db.set_value(doctype, name, field, target[1], update_modified=False)
				changed[doctype] = changed.get(doctype, 0) + 1
	for onec, doctype, table in PAYMENTS:
		names = dict(frappe.db.sql("select onec_ref, docname from utp_map where doctype=%s", doctype))
		for r in read_jsonl(f"{path}/documents/{onec}.jsonl"):
			name = names.get(r["Ссылка"]["ref"])
			if not name:
				continue
			src = [x for x in r.get("РасшифровкаПлатежа") or [] if (x.get("СуммаПлатежа") or 0) > 0]
			rows = frappe.get_all(table, filters={"parent": name, "parenttype": doctype}, fields=["name", "order", "order_type"], order_by="idx")
			if len(src) != len(rows):
				continue
			for x, row in zip(src, rows):
				target = order_of(x.get("Сделка"))
				if target and row.order != target[1]:
					frappe.db.set_value(table, row.name, {"order_type": target[0], "order": target[1]}, update_modified=False)
					changed[table] = changed.get(table, 0) + 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed


def contracts(path="/home/frappe/utp-dump", dry=True):
	"""«ПДВ першої події за замовленнями» договорів — з «ВедениеВзаиморасчетов» 1С (ПоЗаказам)."""
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	names = dict(frappe.db.sql("select onec_ref, docname from utp_map where doctype='Counterparty Contract'"))
	changed = 0
	for r in read_jsonl(f"{path}/catalogs/ДоговорыКонтрагентов.jsonl"):
		name = names.get(r["Ссылка"]["ref"])
		value = int(((r.get("ВедениеВзаиморасчетов") or {}).get("value")) == "ПоЗаказам")
		if name and frappe.db.exists("Counterparty Contract", name) and \
				int(frappe.db.get_value("Counterparty Contract", name, "vat_by_orders") or 0) != value:
			frappe.db.set_value("Counterparty Contract", name, "vat_by_orders", value, update_modified=False)
			changed += 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed


def totals(dry=True):
	"""Підсумки (`document_amount`, `vat_amount`) проведених документів, перенесених без них, — як їх рахує збереження."""
	from hivefirm.purchases import pricing
	from hivefirm.purchases.doctype.landed_cost import landed_cost_form

	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	recount = {
		"Purchase Receipt": lambda doc: pricing.recalc_totals(doc, ("inventory", "expenses", "assets")),
		"Supplier Order": lambda doc: pricing.recalc_totals(doc),
		"Landed Cost": landed_cost_form.recalc_totals,
	}
	changed = {}
	for doctype, fn in recount.items():
		for name in frappe.get_all(doctype, filters={"docstatus": 1, "document_amount": 0}, pluck="name"):
			doc = frappe.get_doc(doctype, name)
			fn(doc)
			if doc.document_amount:
				frappe.db.set_value(doctype, name, {"document_amount": doc.document_amount, "vat_amount": doc.vat_amount},
					update_modified=False)
				changed[doctype] = changed.get(doctype, 0) + 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed
