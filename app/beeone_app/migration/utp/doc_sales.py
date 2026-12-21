"""Продажі: ЗаказПокупателя → Customer Order, РеализацияТоваровУслуг → Sales Shipment."""

import frappe

from beeone_app.migration.utp.base import date, empty, text
from beeone_app.migration.utp.documents import (
	business_line, default_department, default_warehouse, header, item_row, mapper, party, places_fields, vat_fields,
)


def order_state(ctx, posted):
	cache = ctx.__dict__.setdefault("_order_states", {})
	group = "in_progress" if posted else "open"
	if group not in cache:
		cache[group] = frappe.db.get_value("Customer Order State", {"state_group": group, "deletion_mark": 0}, "name",
			order_by="sort_order") or frappe.db.get_single_value("BeeOne Settings", "new_customer_order_state")
	return cache[group]


def sale_price_type(ctx, v):
	name = ctx.ref(v, "Price Type")
	return name if name and frappe.db.get_value("Price Type", name, "for_sale") else None


def own_order(ctx, v, vals):
	"""Замовлення покупця з 1С, якщо воно того самого контрагента й організації, що й документ (`_check_order`
	видаткової); в УТП реалізація могла посилатися на замовлення іншого контрагента."""
	name = ctx.ref(v, "Customer Order")
	if not name:
		return None
	order = frappe.db.get_value("Customer Order", name, ["counterparty", "organization"], as_dict=True)
	return name if order and (order.counterparty, order.organization) == (vals["counterparty"], vals["organization"]) else None


@mapper("Документ.ЗаказПокупателя")
def customer_order(ctx, r):
	vals = header(ctx, r, warehouse_field=None)
	party(ctx, r, vals, "with_customer")
	vals.update(vat_fields(ctx, r))
	vals.update({
		"operation_kind": "sale", "order_state": order_state(ctx, r.get("Проведен")),
		"price_type": sale_price_type(ctx, r.get("ТипЦен")),
		"reserve_warehouse": ctx.ref(r.get("СкладГруппа"), "Business Unit"),
		"shipment_date": date(r.get("ДатаОтгрузки")),
		"contact_person": own_contact(ctx, r, vals.get("counterparty")),
		"approved_by_manager": int(bool(r.get("ЗамовленняПогодженоКерівником"))),
		"inventory": [], "services": [],
	})
	# ТЧ «Товары» → «Товари», ТЧ «Услуги» → «Послуги» (T-2755); таблицю рядка визначає вид номенклатури BeeOne, як у
	# формі й у патчі наявних замовлень: послуга лише в «Послугах», товар — у «Товарах»
	includes = bool(r.get("СуммаВключаетНДС"))
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []):
		x = item_row(ctx, row, includes_vat=includes, with_discount=True)
		table = "services" if frappe.db.get_value("Item", x["item"], "item_type") == "service" else "inventory"
		if table == "services" and text(row.get("Содержание")):
			x["content"] = text(row.get("Содержание"))
		vals[table].append(x)
	if not (vals["inventory"] or vals["services"]):
		return []
	return [("Customer Order", vals)]


def own_contact(ctx, r, counterparty):
	"""Контактна особа 1С лише свого контрагента: 1С дозволяла контакт іншої картки (пов'язаної компанії)."""
	contact = ctx.ref(r.get("КонтактноеЛицоКонтрагента"), "Contact Person")
	if contact and frappe.db.get_value("Contact Person", contact, "counterparty") != counterparty:
		return None
	return contact


@mapper("Документ.РеализацияТоваровУслуг")
def sales_shipment(ctx, r):
	vals = header(ctx, r)
	party(ctx, r, vals, "with_customer")
	vals.update(vat_fields(ctx, r))
	order = own_order(ctx, r.get("Сделка"), vals)
	rows = []
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []):
		x = item_row(ctx, row, includes_vat=bool(r.get("СуммаВключаетНДС")), with_discount=True)
		x["stock_owner"] = "own"
		x["content"] = text(row.get("Содержание"))
		x["row_order"] = own_order(ctx, row.get("ЗаказПокупателя"), vals)
		if frappe.db.get_value("Item", x["item"], "item_type") in ("stock", "bundle"):
			places_fields(ctx, row, x)
		rows.append(x)
	if not rows:
		return []
	goods = [x for x in rows if frappe.db.get_value("Item", x["item"], "item_type") in ("stock", "bundle")]
	services = [x for x in rows if x not in goods]
	act = None
	if services:
		# послуги реалізації (1С вела їх у тій самій реалізації) — у BeeOne це «Акт виконаних робіт»
		for x in services:
			for k in ("stock_owner", "batch", "bin"):
				x.pop(k, None)
		act = {k: v for k, v in vals.items() if k != "warehouse"}
		act.update({"customer_order": order, "business_line": business_line(ctx),
			"price_type": sale_price_type(ctx, r.get("ТипЦен")), "services": services})
		if goods:
			# той самий документ 1С дає два документи BeeOne: акт — з окремим ключем відповідності
			act.update({"__suffix": ":services", "__name": f"{text(r.get('Номер'))}-{r['Дата'][2:4]}-П"})
	if not goods:
		return [("Service Act", act)]
	rows = goods
	vals.update({
		"operation_kind": "sale", "customer_order": order, "business_line": business_line(ctx),
		"price_type": sale_price_type(ctx, r.get("ТипЦен")),
		"bank_account": ctx.ref(r.get("БанковскийСчетОрганизации"), "Bank Account"),
		"inventory": rows,
	})
	vals["vehicle"] = ctx.ref(r.get("Автомобиль"), "Vehicle")
	return [("Sales Shipment", vals)] + ([("Service Act", act)] if act else [])
