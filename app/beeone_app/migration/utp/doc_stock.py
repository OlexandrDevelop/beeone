"""Склад і решта продажів/закупівель: переміщення, списання, оприбуткування, інвентаризація, повернення від покупця,
додаткові витрати, рахунки на оплату."""

import frappe

from beeone_app.migration.utp import expense_accounts_1c
from beeone_app.migration.utp.base import date, empty, num, text
from beeone_app.migration.utp.documents import (
	business_line, default_department, header, item_row, mapper, party, uom, vat_fields,
)

LOADERS = []


def predefined(doctype, pid):
	return frappe.db.get_value(doctype, {"predefined_id": pid}, "name")


def qty_row(ctx, row):
	item = ctx.ref(row.get("Номенклатура"), "Item")
	if not item:
		raise ValueError(f"рядок {row.get('НомерСтроки')}: номенклатура не завантажена")
	uom_dt, uom_name, factor = uom(ctx, item, row.get("ЕдиницаИзмерения"))
	return {"item": item, "qty": num(row.get("Количество")) or 1, "uom_doctype": uom_dt, "uom": uom_name, "conversion_factor": factor}


@mapper("Документ.ПеремещениеТоваров")
def stock_transfer(ctx, r):
	vals = header(ctx, r, warehouse_field=None, department=False)
	for k in ("currency", "exchange_rate", "exchange_multiplicity"):
		vals.pop(k, None)
	rows = [qty_row(ctx, row) for row in r.get("Товары") or []]
	if not rows:
		return []
	vals.update({"operation_kind": "between_warehouses",
		"warehouse_from": ctx.ref(r.get("СкладОтправитель"), "Business Unit"),
		"warehouse_to": ctx.ref(r.get("СкладПолучатель"), "Business Unit"), "inventory": rows})
	return [("Stock Transfer", vals)]


@mapper("Документ.СписаниеТоваров")
def stock_write_off(ctx, r):
	vals = header(ctx, r)
	for k in ("currency", "exchange_rate", "exchange_multiplicity"):
		vals.pop(k, None)
	rows = [qty_row(ctx, row) for row in r.get("Товары") or []]
	if not rows:
		return []
	expense = ctx.ref(r.get("СубконтоДт2"), "Income Expense Item") if (r.get("СубконтоДт2") or {}).get("type") == "Справочник.СтатьиЗатрат" else None
	vals["expense_account"] = expense_accounts_1c.row_account(ctx, r, "СчетДт")
	vals.update({"operation_kind": "to_expenses", "expense_item": expense or predefined("Income Expense Item", "other_expenses"),
		"business_line": business_line(ctx), "stock_count": ctx.ref(r.get("ИнвентаризацияТоваровНаСкладе"), "Stock Count"),
		"inventory": rows})
	return [("Stock Write-off", vals)]


@mapper("Документ.ОприходованиеТоваров")
def stock_surplus(ctx, r):
	vals = header(ctx, r)
	for k in ("currency", "exchange_rate", "exchange_multiplicity"):
		vals.pop(k, None)
	rows = []
	for row in r.get("Товары") or []:
		x = qty_row(ctx, row)
		x["amount"] = num(row.get("Сумма"))
		x["price"] = num(row.get("Цена")) or round(x["amount"] / x["qty"], 2)
		rows.append(x)
	if not rows:
		return []
	vals.update({"operation_kind": "surplus" if not empty(r.get("ИнвентаризацияТоваровНаСкладе")) else "other",
		"income_item": predefined("Income Expense Item", "surplus_income"), "business_line": business_line(ctx),
		"stock_count": ctx.ref(r.get("ИнвентаризацияТоваровНаСкладе"), "Stock Count"),
		"document_amount": num(r.get("СуммаДокумента")), "inventory": rows})
	return [("Stock Surplus", vals)]


@mapper("Документ.ВозвратТоваровОтПокупателя")
def customer_return(ctx, r):
	vals = header(ctx, r, warehouse_field="СкладОрдер")
	party(ctx, r, vals, "with_customer")
	vals.update(vat_fields(ctx, r))
	includes = bool(r.get("СуммаВключаетНДС"))
	rows, shipment = [], None
	for row in r.get("Товары") or []:
		x = item_row(ctx, row, includes_vat=includes)
		x["row_order"] = ctx.ref(row.get("ЗаказПокупателя"), "Customer Order")
		rows.append(x)
		shipment = shipment or ctx.ref(row.get("ДокументПартии"), "Sales Shipment")
	if not rows:
		return []
	if shipment and frappe.db.get_value("Sales Shipment", shipment, ["vat_taxation", "amount_includes_vat"]) != \
			(vals["vat_taxation"], vals["amount_includes_vat"]):
		# 1С дозволяла повернення з іншими ознаками ПДВ, ніж у реалізації; HiveFirm бере їх з підстави — повернення
		# переноситься без підстави, з сумами 1С
		shipment = None
	vals.update({"operation_kind": "from_customer", "base_shipment": shipment, "business_line": business_line(ctx),
		"inventory": rows})
	return [("Customer Return", vals)]


def landed_cost_item(ctx):
	name = frappe.db.get_value("Item", {"item_name": "Додаткові витрати (з 1С)", "is_group": 0}, "name")
	if not name:
		doc = frappe.get_doc({"doctype": "Item", "item_name": "Додаткові витрати (з 1С)", "item_type": "service",
			"stock_uom": frappe.db.get_value("UOM", {"code": "796"}, "name") or "штука",
			"vat_rate": frappe.db.get_single_value("BeeOne Settings", "default_vat_rate")})
		doc.insert(ignore_permissions=True)
		name = doc.name
	return name


@mapper("Документ.ПоступлениеДопРасходов")
def landed_cost(ctx, r):
	from beeone_app.migration.utp.catalogs import vat_rate

	vals = header(ctx, r, warehouse_field=None)
	party(ctx, r, vals, "with_supplier")
	vals.update(vat_fields(ctx, r))
	amount = num(r.get("Сумма")) or num(r.get("СуммаДокумента"))
	vat = abs(num(r.get("СуммаНДС"))) if vals["vat_taxation"] == "taxable" else 0
	vat = min(vat, amount)
	item = landed_cost_item(ctx)
	vals["costs"] = [{"item": item, "cost_kind": "delivery", "qty": 1, "uom_doctype": "UOM",
		"uom": frappe.db.get_value("Item", item, "stock_uom"), "conversion_factor": 1, "price": amount, "amount": amount,
		"vat_rate": vat_rate(ctx, r.get("СтавкаНДС") if not empty(r.get("СтавкаНДС")) else "БезНДС"), "vat_amount": vat,
		"total": amount if vals["amount_includes_vat"] else amount + vat}]
	base_total = sum(num(x.get("СуммаТовара")) for x in r.get("Товары") or []) or 1
	net = amount - vat if vals["amount_includes_vat"] else amount
	allocation = []
	for row in r.get("Товары") or []:
		receipt = ctx.ref(row.get("ДокументПартии"), "Purchase Receipt")
		item_name = ctx.ref(row.get("Номенклатура"), "Item")
		if not receipt or not item_name:
			continue
		idx = frappe.db.get_value("Purchase Receipt Item", {"parent": receipt, "item": item_name}, "idx")
		if not idx:
			continue
		allocation.append({"receipt": receipt, "receipt_row": idx, "item": item_name, "qty": num(row.get("Количество")),
			"base_amount": num(row.get("СуммаТовара")), "allocated_amount": round(net * num(row.get("СуммаТовара")) / base_total, 2)})
	if allocation:
		diff = round(net - sum(a["allocated_amount"] for a in allocation), 2)
		allocation[-1]["allocated_amount"] = round(allocation[-1]["allocated_amount"] + diff, 2)
	vals.update({"supplier_number": text(r.get("НомерВходящегоДокумента"), 140) or text(r.get("Номер")),
		"supplier_date": date(r.get("ДатаВходящегоДокумента")) or vals["posting_date"],
		"distribution_method": "by_amount", "allocation": allocation})
	vals.pop("warehouse", None)
	return [("Landed Cost", vals)]


@mapper("Документ.ПередачаМалоценкиВЭксплуатацию")
def low_value_issue(ctx, r):
	"""Передача малоцінки (МШП) в експлуатацію 1С → «Передача спецодягу (МШП) в експлуатацію»: товар списується зі складу,
	вартість — одразу у витрати (1С: Дт 93 Кт 22 при передачі), кількість — на позабалансовий облік у працівника."""
	org = ctx.ref(r.get("Организация"), "Organization")
	person = ctx.ref((r.get("МалоценныеАктивы") or [{}])[0].get("ФизЛицо"), "Individual")
	employee = frappe.db.get_value("Employee", {"individual": person, "organization": org}, "name") if person else None
	rows = []
	for row in r.get("МалоценныеАктивы") or []:
		x = qty_row(ctx, row)
		rows.append({"item": x["item"], "quantity": x["qty"] * (x.get("conversion_factor") or 1),
			"uom": frappe.db.get_value("Item", x["item"], "stock_uom")})
	if not rows:
		return []
	department = ctx.ref(r.get("Подразделение"), "Business Unit") or default_department(ctx)
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org,
		"reflect_in_ledger": 0 if r.get("ОтражатьВБухгалтерскомУчете") is False else 1,
		"reflect_in_management": 0 if r.get("ОтражатьВУправленческомУчете") is False else 1,
		"warehouse": ctx.ref(r.get("Склад"), "Business Unit"),
		"recipient_type": "employee" if employee else "department", "employee": employee, "department": department,
		"writeoff_method": "at_once", "income_expense_item": predefined("Income Expense Item", "other_expenses"),
		"expense_account": expense_accounts_1c.wear_account(ctx, r),
		"business_line": business_line(ctx), "comment": text(r.get("Комментарий")) or f"З 1С: Передача малоцінки № {text(r.get('Номер'))}",
		"items": rows}
	return [("Special Wear Issue", vals)]


@mapper("Документ.КорректировкаСтоимостиТоваров")
def stock_cost_adjustment(ctx, r):
	"""Коригування вартості товарів 1С (вартість партії надходження «Стоимость» → «СтоимостьНовое») → «Коригування
	вартості партій»."""
	rows = []
	for row in r.get("Товары") or []:
		receipt = ctx.ref(row.get("ДокументОприходования"), "Purchase Receipt")
		item = ctx.ref(row.get("Номенклатура"), "Item")
		if not (receipt and item):
			raise ValueError(f"рядок {row.get('НомерСтроки')}: документ надходження або номенклатуру не перенесено")
		rows.append({"receipt_document_type": "Purchase Receipt", "receipt_document": receipt, "item": item,
			"item_variant": ctx.ref(row.get("ХарактеристикаНоменклатуры"), "Item Variant"),
			"warehouse": frappe.db.get_value("Purchase Receipt", receipt, "warehouse"), "qty": num(row.get("Количество")),
			"cost_before": num(row.get("Стоимость")), "cost_after": num(row.get("СтоимостьНовое"))})
	if not rows:
		return []
	return [("Stock Cost Adjustment", {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19],
		"organization": ctx.ref(r.get("Организация"), "Organization"),
		"comment": text(r.get("Комментарий")) or f"З 1С: Корректировка стоимости товаров № {text(r.get('Номер'))}",
		"items": rows})]
