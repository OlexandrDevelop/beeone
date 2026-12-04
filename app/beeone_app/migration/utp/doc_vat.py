"""ПДВ: НалоговаяНакладная → Tax Invoice, РегистрацияВходящегоНалоговогоДокумента → Incoming Tax Invoice.

Номер ПН у 1С — внутрішній (`УОФв000000000006`); номер для ДПС — число в кінці. Статус ЄРПН: «зареєстровано», якщо
1С позначила ПН включеною в ЄРПН. Приложение2КНалоговойНакладной (6 шт. на копійки округлення) не переноситься.
"""

import re

import frappe

from beeone_app.migration.utp.base import date, empty, num, text
from beeone_app.migration.utp.documents import mapper, party

LOADERS = []

BASIS = {
	"Документ.РеализацияТоваровУслуг": ("Sales Shipment", "goods_shipment", "shipment"),
	"Документ.ПлатежноеПоручениеВходящее": ("Bank Receipt", "payment", "prepayment"),
	"Документ.ПриходныйКассовыйОрдер": ("Cash Receipt", "payment", "prepayment"),
}


def official_number(number):
	digits = re.sub(r"\D", "", number or "")
	return str(int(digits)) if digits else text(number)


def uktzed(ctx, v):
	rec = ctx.get(v) if not empty(v) else None
	code = re.sub(r"\s+", "", (rec or {}).get("Код") or "")
	if code and "." not in code:
		code = code[:4]  # у ПН для внутрішніх операцій — перші 4 цифри УКТЗЕД
	return code or "—"


def event_by_order(ctx, r):
	"""ПН на підставі замовлення: перша подія — найраніша оплата за замовленням або його відвантаження до дати ПН."""
	order = None
	for field in ("Сделка", "ДокументОснование", "ДокументВводаНаОсновании"):
		order = order or (ctx.ref(r.get(field), "Customer Order") if (r.get(field) or {}).get("type") == "Документ.ЗаказПокупателя" else None)
	if not order:
		return None
	day = date(r["Дата"])
	found = []
	for doctype, child in (("Bank Receipt", "Bank Receipt Payment Detail"), ("Cash Receipt", "Cash Receipt Payment Detail")):
		for name, posting in frappe.db.sql(
			f"""select p.name, p.posting_date from "tab{doctype}" p join "tab{child}" d on d.parent = p.name
			where d."order" = %s and p.docstatus = 1 and p.posting_date <= %s""", (order, day)):
			found.append((posting, (doctype, "payment", "prepayment"), name))
	for name, posting in frappe.db.sql(
		"""select name, posting_date from "tabSales Shipment" where customer_order = %s and docstatus = 1 and posting_date <= %s""",
		(order, day)):
		found.append((posting, ("Sales Shipment", "goods_shipment", "shipment"), name))
	for name, posting in frappe.db.sql(
		"""select name, posting_date from "tabService Act" where customer_order = %s and docstatus = 1 and posting_date <= %s""",
		(order, day)):
		found.append((posting, ("Service Act", "service_document", "shipment"), name))
	if not found:
		# в 1С ПН могли виписати раніше за подію, перенесену в HiveFirm (оплата іншим документом): перша подія
		# замовлення будь-якої дати
		for name, posting in frappe.db.sql(
			"""select name, posting_date from "tabSales Shipment" where customer_order = %s and docstatus = 1""", (order,)):
			found.append((posting, ("Sales Shipment", "goods_shipment", "shipment"), name))
	for name, posting in frappe.db.sql(
		"""select name, posting_date from "tabService Act" where customer_order = %s and docstatus = 1 and posting_date <= %s""",
		(order, day)):
		found.append((posting, ("Service Act", "service_document", "shipment"), name))
	if not found:
		# оплата без прив'язки до замовлення: найближча до дати ПН оплата того самого покупця
		counterparty = frappe.db.get_value("Customer Order", order, "counterparty")
		for doctype in ("Bank Receipt", "Cash Receipt"):
			for name, posting in frappe.db.sql(
				f"""select name, posting_date from "tab{doctype}" where counterparty = %s and docstatus = 1 and posting_date <= %s
				order by posting_date desc limit 1""", (counterparty, day)):
				found.append((posting, (doctype, "payment", "prepayment"), name))
		found.sort(key=lambda x: x[0], reverse=True)
		return (found[0][1], found[0][2]) if found else None
	found.sort(key=lambda x: x[0])
	return found[0][1], found[0][2]


def payment_of_counterparty(counterparty, day):
	"""ПН на передоплату, замовлення якої не перенесено: найближча до дати ПН оплата покупця."""
	found = []
	for doctype in ("Bank Receipt", "Cash Receipt"):
		for name, posting in frappe.db.sql(
			f"""select name, posting_date from "tab{doctype}" where counterparty = %s and docstatus = 1 and posting_date <= %s
			order by posting_date desc limit 1""", (counterparty, day)):
			found.append((posting, (doctype, "payment", "prepayment"), name))
	found.sort(key=lambda x: x[0], reverse=True)
	return (found[0][1], found[0][2]) if found else None


@mapper("Документ.НалоговаяНакладная")
def tax_invoice(ctx, r):
	from beeone_app.migration.utp.catalogs import vat_rate

	org = ctx.ref(r.get("Организация"), "Organization")
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org}
	party(ctx, r, vals, "with_customer")
	basis = None
	for field in ("ДокументВводаНаОсновании", "ДокументОснование"):
		v = r.get(field) or {}
		if v.get("type") in BASIS and ctx.ref(v, BASIS[v["type"]][0]):
			basis = (BASIS[v["type"]], ctx.ref(v, BASIS[v["type"]][0]))
			break
		if v.get("type") == "Документ.РеализацияТоваровУслуг" and ctx.ref(v, "Service Act"):
			# реалізація лише послуг перенесена «Актом виконаних робіт»
			basis = (("Service Act", "service_document", "shipment"), ctx.ref(v, "Service Act"))
			break
	if not basis:
		basis = event_by_order(ctx, r)
	if not basis:
		basis = payment_of_counterparty(vals.get("counterparty"), date(r["Дата"]))
	if not basis:
		raise ValueError("документ першої події (реалізацію чи оплату) не перенесено")
	(base_type, event_kind, op), base_name = basis
	cp = frappe.db.get_value("Counterparty", vals["counterparty"], ["edrpou", "itn", "counterparty_name"], as_dict=True) or {}
	includes = bool(r.get("СуммаВключаетНДС"))
	items = []
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []):
		amount, vat = num(row.get("Сумма")), num(row.get("СуммаНДС"))
		base = amount - vat if includes else amount
		qty = num(row.get("Количество"))
		# у ПН ціна без ПДВ: HiveFirm рахує базу рядка як кількість × ціна, а ціна 1С з «СуммаВключаетНДС» — з ПДВ
		price = round(base / qty, 6) if includes and qty else num(row.get("Цена"))
		item = ctx.ref(row.get("Номенклатура"), "Item")
		items.append({"item": item, "item_description": text(row.get("Содержание")) or text(frappe.db.get_value("Item", item, "item_name")) or "—",
			"uktzed_code": uktzed(ctx, row.get("КодУКТВЭД")), "qty": qty, "price": price,
			"vat_rate": vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "НДС20"),
			"base": base, "vat_amount": vat, "total": base + vat,
			"event_document_type": base_type, "event_document": base_name})
	if not items:
		return []
	registered = bool(r.get("ВключенаВЕдиныйРеестрНалоговыхНакладных"))
	vals.update({"operation_kind": op, "tax_invoice_kind": "ordinary", "invoice_number": official_number(r.get("Номер")),
		"invoice_date": date(r["Дата"]), "first_event_kind": event_kind, "base_document_type": base_type, "base_document": base_name,
		"buyer_tin": cp.get("itn") or cp.get("edrpou"), "buyer_name": cp.get("counterparty_name"), "currency": "UAH", "exchange_rate": 1,
		"erpn_status": "not_registered",
		# статус ЄРПН ставиться після проведення (зареєстровану ПН HiveFirm змінювати не дає);
		# реєстраційного номера ЄРПН в УТП немає
		"__after": {"erpn_status": "registered", "erpn_reg_number": "н/д (з 1С)",
			"erpn_reg_date": date(r.get("ДатаВключенияВЕдиныйРеестрНалоговыхНакладных")) or date(r["Дата"])} if registered else None,
		"comment": text(r.get("Комментарий")), "items": items})
	return [("Tax Invoice", vals)]


@mapper("Документ.РегистрацияВходящегоНалоговогоДокумента")
def incoming_tax_invoice(ctx, r):
	from beeone_app.migration.utp.catalogs import vat_rate

	org = ctx.ref(r.get("Организация"), "Organization")
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org}
	party(ctx, r, vals, "with_supplier")
	items = []
	for row in r.get("Товары") or []:
		items.append({"item_description": text(row.get("НаименованиеТовара")) or "Товари (послуги) згідно з податковою накладною",
			"vat_rate": vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "НДС20"),
			"base": num(row.get("Сумма")), "vat_amount": num(row.get("СуммаНДС"))})
	if not items:
		return []
	purchase = ctx.ref(r.get("ДокументОснование"), "Purchase Receipt")
	adjustment = bool(text(r.get("НомерКорректируемогоВходящегоДокумента")))
	supplier_date = date(r.get("ДатаВходящегоДокумента")) or date(r["Дата"])
	# податковий кредит — у місяці документа 1С, як у поданих з 1С деклараціях (HiveFirm бере місяць `erpn_reg_date`);
	# дата включення в ЄРПН з 1С — у коментарі
	reg_date = date(r["Дата"])
	erpn_day = r.get("ДатаВключенияВЕдиныйРеестрНалоговыхНакладных")
	vals.update({"operation_kind": "adjustment" if adjustment else "invoice",
		"supplier_invoice_number": text(r.get("НомерВходящегоДокумента"), 140) or text(r.get("Номер")),
		"supplier_invoice_date": supplier_date,
		"erpn_reg_number": text(r.get("НомерВходящегоДокумента"), 140) or text(r.get("Номер")),
		"erpn_reg_date": reg_date,
		"source_invoice_number": text(r.get("НомерКорректируемогоВходящегоДокумента"), 140) or None,
		"purchase_document_type": "Purchase Receipt" if purchase else None, "purchase_document": purchase,
		"credit_kind": "full", "currency": "UAH", "exchange_rate": 1, "items": items,
		"comment": "\n".join(filter(None, [text(r.get("Комментарий")),
			f"Дата включення в ЄРПН за 1С: {erpn_day or '—'}; податковий кредит — у періоді 1С"]))})
	return [("Incoming Tax Invoice", vals)]


@mapper("Документ.Приложение2КНалоговойНакладной")
def tax_invoice_adjustment(ctx, r):
	"""«Додаток 2» (розрахунок коригування) 1С → «Розрахунок коригування ПН». Рядки 1С мають зміни обох знаків в одному
	документі: переносяться як є (перевірки знаків нового РК для історії 1С не діють)."""
	from beeone_app.migration.utp.catalogs import vat_rate

	invoice = ctx.ref(r.get("НалоговаяНакладная"), "Tax Invoice")
	if not invoice:
		raise ValueError("податкову накладну, яку коригують, не перенесено")
	org = ctx.ref(r.get("Организация"), "Organization")
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org}
	party(ctx, r, vals, "with_customer")
	invoice_rows = {row.idx: row for row in frappe.get_doc("Tax Invoice", invoice).items}
	includes = bool(r.get("СуммаВключаетНДС", True))
	items, reasons = [], set()
	for row in (r.get("Товары") or []) + (r.get("Услуги") or []):
		change_qty, change_price = num(row.get("ИзменениеКоличества")), num(row.get("ИзменениеЦены"))
		change, vat = num(row.get("ИзменениеСуммы")), num(row.get("ИзменениеСуммыНДС"))
		if not (change or vat):
			continue
		source = invoice_rows.get(int(num(row.get("НомерСтрокиНН")) or 0))
		qty_before = source.qty if source else num(row.get("Количество"))
		price = num(row.get("Цена"))
		item = ctx.ref(row.get("Номенклатура"), "Item")
		items.append({
			"invoice_row": int(num(row.get("НомерСтрокиНН")) or 1),
			"item_description": (source.item_description if source else None)
				or text(frappe.db.get_value("Item", item, "item_name")) or "—",
			"uktzed_code": uktzed(ctx, row.get("КодУКТВЭД")),
			"qty_before": qty_before, "qty_after": qty_before + change_qty,
			"price_before": price, "price_after": price + change_price,
			"vat_rate": vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "НДС20"),
			"delta_base": change - vat if includes else change, "delta_vat": vat,
		})
		reasons.add("price_change" if change_price else ("return" if text(row.get("Причина")).startswith("Поверн") else "qty_change"))
	if not items:
		return []
	total = sum(x["delta_base"] + x["delta_vat"] for x in items)
	registered = bool(r.get("ВключенаВЕдиныйРеестрНалоговыхНакладных"))
	vals.update({
		"operation_kind": "increase" if total > 0 else "decrease", "tax_invoice": invoice,
		"adjustment_number": official_number(r.get("Номер")), "adjustment_date": date(r["Дата"]),
		"adjustment_reason": reasons.pop() if len(reasons) == 1 else "qty_change",
		"erpn_status": "not_registered", "currency": "UAH", "exchange_rate": 1,
		"__after": {"erpn_status": "registered", "erpn_reg_number": "н/д (з 1С)",
			"erpn_reg_date": date(r.get("ДатаВключенияВЕдиныйРеестрНалоговыхНакладных")) or date(r["Дата"])} if registered else None,
		"comment": text(r.get("Комментарий")) or f"З 1С: Додаток 2 № {text(r.get('Номер'))}", "items": items})
	return [("Tax Invoice Adjustment", vals)]
