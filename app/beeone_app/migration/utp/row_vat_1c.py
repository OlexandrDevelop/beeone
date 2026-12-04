"""Разово (T-2723): ПДВ рядків перенесених накладних — як у 1С (рядок ПДВ 1С 1 783,34, у HiveFirm перераховано 1 783,33).

Проводка ПДВ (ВН-3, АВР-3) — сума ПДВ рядків, тож копійка рядка давала розбіжність з 1С. Рядки зіставляються за порядком
(«Товары» / «Услуги» 1С ↔ «Запаси» / «Послуги» HiveFirm, та сама кількість рядків); змінюються ПДВ рядка, підсумок ПДВ
документа; проводки 1С і рухи регістрів не змінюються. Розбіжність більше копійки не виправляється (у звіт).

	bench --site <site> execute beeone_app.migration.utp.row_vat_1c.run --kwargs "{'dry': 1}"
"""

import json

import frappe

from beeone_app.migration.utp.package import read_jsonl

DOCS = (
	("РеализацияТоваровУслуг", "Sales Shipment", "Sales Shipment Inventory", ("Товары",)),
	("РеализацияТоваровУслуг", "Service Act", "Service Act Service", ("Услуги",)),
	("ВозвратТоваровОтПокупателя", "Customer Return", "Customer Return Inventory", ("Товары",)),
)


def run(path="/home/frappe/utp-dump", dry=True):
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	result, skipped = {}, []
	for onec, doctype, child, tables in DOCS:
		if not frappe.db.table_exists(child):
			continue
		names = dict(frappe.db.sql("select onec_ref, docname from utp_map where doctype = %s and onec_type = %s",
			(doctype, f"Документ.{onec}")))
		try:
			records = list(read_jsonl(f"{path}/documents/{onec}.jsonl"))
		except FileNotFoundError:
			continue
		for r in records:
			name = names.get(r["Ссылка"]["ref"])
			if not name:
				continue
			src = [x for t in tables for x in (r.get(t) or [])]
			rows = frappe.get_all(child, filters={"parent": name, "parenttype": doctype}, fields=["name", "vat_amount"], order_by="idx")
			if len(src) != len(rows):
				continue
			changed = False
			for row, x in zip(rows, src):
				vat = round(float(x.get("СуммаНДС") or 0), 2)
				diff = round(vat - float(row.vat_amount or 0), 2)
				if not diff:
					continue
				if abs(diff) > 0.011:
					skipped.append(f"{doctype} {name}: ПДВ рядка {row.vat_amount} ≠ 1С {vat}")
					continue
				frappe.db.set_value(child, row.name, "vat_amount", vat, update_modified=False)
				changed = True
			if changed:
				total = frappe.db.sql(f"select coalesce(sum(vat_amount), 0) from `tab{child}` where parent = %s", name)[0][0]
				frappe.db.set_value(doctype, name, "vat_amount", total, update_modified=False)
				result[doctype] = result.get(doctype, 0) + 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": result, "skipped": skipped[:20], "skipped_count": len(skipped), "dry": dry}, ensure_ascii=False))
	return result
