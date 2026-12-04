"""Одноразово (T-2716): ПДВ рядків перенесених податкових накладних — як у 1С.

1С бере ПДВ рядка податкової накладної з документа події (його округлення), а збереження перенесеної ПН у HiveFirm
перерахувало ПДВ від бази (база × ставка): у 79 ПН рядок відрізнявся на копійку (1С 1 166,66 — HiveFirm 1 166,67), а
проводка 1С (Дт 6432 Кт 6412) — сума ПДВ рядків 1С. Тепер правило A3 зберігає ПДВ рядка з документа події
(`tax_invoice.calculate_row`); тут — дані: ПДВ і сума рядків, підсумки документа і рухи «VAT Liabilities» / «VAT First
Event» за документом. Проводки 1С (Ledger Entry) не змінюються.

	bench --site <site> execute beeone_app.migration.utp.tax_invoice_vat.run --kwargs "{'dry': 1}"
"""

import json

import frappe

from beeone_app.migration.utp.package import read_jsonl

DOCTYPE = "Tax Invoice"
ONEC = "Документ.НалоговаяНакладная"


def _onec_rows(record):
	return [x for table in ("Товары", "Услуги") for x in (record.get(table) or [])]


def _rewrite_registers(doc):
	"""Рухи облікових регістрів документа за його полями; бухгалтерські проводки (з 1С) не чіпаються."""
	from frappe.beeone.registers import meta as reg_meta
	from frappe.beeone.registers import posting
	from frappe.beeone.registers.record_set import RecordSet, register_write

	movements = doc._collect_movements()
	moment = posting.document_moment(doc)
	with register_write():
		for reg in reg_meta.movement_registers(doc.doctype):
			if reg == "Ledger Entry":
				continue
			RecordSet(reg, doc.doctype, doc.name, moment).replace(movements.get(reg) or [])


def run(path="/home/frappe/utp-dump", dry=True):
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	refs = {r: n for n, r in frappe.db.sql("select docname, onec_ref from utp_map where doctype=%s and onec_type=%s", (DOCTYPE, ONEC))}
	fixed, rows_fixed, skipped = [], 0, []
	for record in read_jsonl(f"{path}/documents/НалоговаяНакладная.jsonl"):
		name = refs.get(record["Ссылка"]["ref"])
		if not name or not frappe.db.exists(DOCTYPE, name):
			continue
		doc = frappe.get_doc(DOCTYPE, name)
		onec = _onec_rows(record)
		if len(onec) != len(doc.items):
			skipped.append(f"{name}: рядків 1С {len(onec)}, HiveFirm {len(doc.items)}")
			continue
		changed = []
		for row, src in zip(doc.items, onec):
			vat = round(float(src.get("СуммаНДС") or 0), 2)
			if round(float(row.vat_amount or 0), 2) != vat:
				if abs(round(float(row.vat_amount or 0), 2) - vat) > 0.011:
					skipped.append(f"{name} рядок {row.idx}: ПДВ HiveFirm {row.vat_amount}, 1С {vat} — більше копійки")
					changed = None
					break
				changed.append((row, vat))
		if not changed:
			continue
		for row, vat in changed:
			row.vat_amount = vat
			row.total = round(float(row.base or 0) + vat, 2)
			row.db_update()
			rows_fixed += 1
		from beeone_app.vat.doctype.tax_invoice.tax_invoice import set_totals

		set_totals(doc)
		frappe.db.set_value(DOCTYPE, name, {"total_vat": doc.total_vat, "total_amount": doc.total_amount}, update_modified=False)
		if doc.docstatus == 1:
			_rewrite_registers(doc)
		fixed.append(name)
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	result = {"documents": len(fixed), "rows": rows_fixed, "skipped": skipped, "dry": dry}
	print(json.dumps(result, ensure_ascii=False, indent=1))
	return {"documents": len(fixed), "rows": rows_fixed, "skipped": len(skipped)}
