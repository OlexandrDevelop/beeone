"""Одноразово (T-2717): угода 1С (Сделка = замовлення) у перенесених документах — для першої події з ПДВ як у 1С.

Перша подія 1С рахується за договором і угодою (vat/first_event_1c.py). Перенесення лишало рядок оплати без
замовлення, якщо замовлення «не підходило» HiveFirm (`doc_money.order_fits`), а накладні — з іншим замовленням.
Тут замовлення ставиться як у 1С (якщо воно перенесене): поле документа / рядка, без перепроведення. `totals` —
підсумки прибуткових накладних, додаткових витрат і замовлень постачальникам, перенесених без них (угода не бачила поставок).
`contracts` — «ПДВ першої події за замовленнями» договорів (1С «ВедениеВзаиморасчетов = ПоЗаказам»).

	bench --site <site> execute beeone_app.migration.utp.deals_1c.run --kwargs "{'dry': 1}"
	bench --site <site> execute beeone_app.migration.utp.deals_1c.totals --kwargs "{'dry': 1}"
	bench --site <site> execute beeone_app.migration.utp.deals_1c.contracts --kwargs "{'dry': 1}"
	bench --site <site> execute beeone_app.migration.utp.deals_1c.landed_allocation --kwargs "{'dry': 1}"
"""

import json

import frappe

from beeone_app.migration.utp.package import read_jsonl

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
	"""Підсумки проведених документів, перенесених без них, — як їх рахує збереження (ПН, ДВ, замовлення постачальникам,
	вхідні ПН)."""
	from beeone_app.purchases import pricing
	from beeone_app.purchases.doctype.landed_cost import landed_cost_form

	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	totals_fields = ("document_amount", "vat_amount")
	# doctype → (поле, нуль якого означає «без підсумків», перерахунок, поля підсумків)
	recount = {
		"Purchase Receipt": ("document_amount", lambda doc: pricing.recalc_totals(doc, ("inventory", "expenses", "assets")), totals_fields),
		"Supplier Order": ("document_amount", lambda doc: pricing.recalc_totals(doc), totals_fields),
		"Landed Cost": ("document_amount", landed_cost_form.recalc_totals, totals_fields),
		# T-2718: вхідні ПН — без `total_vat` правило ПДВ-4 (Дт 641 Кт 644) давало нуль
		"Incoming Tax Invoice": ("total_vat", lambda doc: doc.calculate_totals(), ("total_base", "total_vat", "total_amount")),
	}
	changed = {}
	for doctype, (zero, fn, fields) in recount.items():
		for name in frappe.get_all(doctype, filters={"docstatus": 1, zero: 0}, pluck="name"):
			doc = frappe.get_doc(doctype, name)
			fn(doc)
			if doc.get(zero):
				frappe.db.set_value(doctype, name, {f: doc.get(f) for f in fields}, update_modified=False)
				changed[doctype] = changed.get(doctype, 0) + 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed


def landed_allocation(path="/home/frappe/utp-dump", dry=True):
	"""T-2718: розподіл «Додаткових витрат» без рядків розподілу — як у перенесенні (`doc_stock.landed_cost`): рядок пропускався,
	якщо прибуткова накладна партії ще не була перенесена; без розподілу немає ДВ-1 (Дт 281 Кт 631, як у 1С)."""
	from beeone_app.migration.utp.base import num

	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	refs = {(t, r): (dt, dn) for t, r, dt, dn in frappe.db.sql(
		"select onec_type, onec_ref, doctype, docname from utp_map where doctype in ('Landed Cost', 'Purchase Receipt', 'Item')")}

	def ref(value, doctype):
		value = value or {}
		hit = refs.get((value.get("type"), value.get("ref"))) or refs.get(("Справочник.Номенклатура", value.get("ref")))
		return hit[1] if hit and hit[0] == doctype else None

	changed = []
	for r in read_jsonl(f"{path}/documents/ПоступлениеДопРасходов.jsonl"):
		name = (refs.get(("Документ.ПоступлениеДопРасходов", r["Ссылка"]["ref"])) or (None, None))[1]
		if not name or frappe.db.count("Landed Cost Receipt", {"parent": name, "parenttype": "Landed Cost"}):
			continue
		doc = frappe.get_doc("Landed Cost", name)
		net = sum(num(x.amount) - (num(x.vat_amount) if doc.amount_includes_vat else 0) for x in doc.costs)
		base_total = sum(num(x.get("СуммаТовара")) for x in r.get("Товары") or []) or 1
		rows = []
		for x in r.get("Товары") or []:
			receipt, item = ref(x.get("ДокументПартии"), "Purchase Receipt"), ref(x.get("Номенклатура"), "Item")
			idx = receipt and item and frappe.db.get_value("Purchase Receipt Item", {"parent": receipt, "item": item}, "idx")
			if not idx:
				continue
			rows.append({"receipt": receipt, "receipt_row": idx, "item": item, "qty": num(x.get("Количество")),
				"base_amount": num(x.get("СуммаТовара")), "allocated_amount": round(net * num(x.get("СуммаТовара")) / base_total, 2)})
		if not rows:
			continue
		rows[-1]["allocated_amount"] = round(rows[-1]["allocated_amount"] + net - sum(x["allocated_amount"] for x in rows), 2)
		for i, values in enumerate(rows, 1):
			row = frappe.get_doc({"doctype": "Landed Cost Receipt", "parent": name, "parenttype": "Landed Cost",
				"parentfield": "allocation", "idx": i, "docstatus": doc.docstatus, **values})
			row.db_insert()
		changed.append(name)
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": len(changed), "names": changed, "dry": dry}, ensure_ascii=False))
	return len(changed)
