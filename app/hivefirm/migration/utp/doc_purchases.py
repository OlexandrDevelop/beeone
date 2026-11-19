"""Закупівлі: ЗаказПоставщику → Supplier Order, ПоступлениеТоваровУслуг → Purchase Receipt."""

import frappe

from hivefirm.migration.utp.base import date, text
from hivefirm.migration.utp.documents import header, item_row, mapper, party, vat_fields


def supplier_order_state(ctx, posted):
	cache = ctx.__dict__.setdefault("_sup_states", {})
	group = "in_progress" if posted else "open"
	if group not in cache:
		meta = frappe.get_meta("Supplier Order State")
		filters = {"state_group": group} if meta.has_field("state_group") else {}
		cache[group] = frappe.db.get_value("Supplier Order State", filters, "name") or \
			frappe.db.get_single_value("HiveFirm Settings", "new_supplier_order_state")
	return cache[group]


@mapper("Документ.ЗаказПоставщику")
def supplier_order(ctx, r):
	vals = header(ctx, r, warehouse_field=None)
	party(ctx, r, vals, "with_supplier")
	vals.update(vat_fields(ctx, r))
	rows = []
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []) + (r.get("Оборудование") or []):
		x = item_row(ctx, row, includes_vat=bool(r.get("СуммаВключаетНДС")))
		x["row_customer_order"] = ctx.ref(row.get("ЗаказПокупателя"), "Customer Order")
		rows.append(x)
	if not rows:
		return []
	vals.update({
		"order_state": supplier_order_state(ctx, r.get("Проведен")),
		"receipt_warehouse": ctx.ref(r.get("СкладПолучатель") or r.get("Склад"), "Business Unit") or vals.get("warehouse")
			or frappe.db.get_single_value("HiveFirm Settings", "default_warehouse"),
		"receipt_date": date(r.get("ДатаПоступления")),
		"customer_order": ctx.ref(r.get("ЗаказПокупателя"), "Customer Order"),
		"inventory": rows,
	})
	return [("Supplier Order", vals)]


@mapper("Документ.ПоступлениеТоваровУслуг")
def purchase_receipt(ctx, r):
	vals = header(ctx, r, warehouse_field="СкладОрдер")
	party(ctx, r, vals, "with_supplier")
	vals.update(vat_fields(ctx, r))
	order = ctx.ref(r.get("Сделка"), "Supplier Order")
	rows = []
	# обладнання (ТЧ «Оборудование») поки йде товарними рядками: суми боргу постачальнику мають зійтися з 1С
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []) + (r.get("Оборудование") or []):
		x = item_row(ctx, row, includes_vat=bool(r.get("СуммаВключаетНДС")))
		x["content"] = text(row.get("Содержание"))
		x["row_supplier_order"] = ctx.ref(row.get("ЗаказПоставщику"), "Supplier Order")
		x["row_customer_order"] = ctx.ref(row.get("Заказ"), "Customer Order")
		rows.append(x)
	if not rows:
		return []
	vals.update({
		"operation_kind": "from_supplier", "supplier_order": order,
		"supplier_number": text(r.get("НомерВходящегоДокумента"), 140) or text(r.get("Номер")),
		"supplier_date": date(r.get("ДатаВходящегоДокумента")) or date(r["Дата"]),
		"register_supplier_prices": 0, "inventory": rows,
	})
	return [("Purchase Receipt", vals)]
