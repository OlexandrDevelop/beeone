"""Гроші й розрахунки: ПКО/РКО → Cash Receipt/Payment, платіжні доручення → Bank Receipt/Payment, переказ між рахунками →
Cash Transfer, коригування боргу, акти звірки, авансові звіти, заявки.

Операції УТП «прочие» (видача з каси, інше списання з рахунку: адмінвитрати, податки, кредити) у BeeOne — вид «Інше»
зі статтею «Інші доходи» / «Інші витрати»: на розрахунки з контрагентами вони в УТП теж не впливали.
"""

import frappe

from beeone_app.migration.utp import expense_accounts_1c
from beeone_app.migration.utp.base import date, empty, enum, num, text
from beeone_app.migration.utp.documents import business_line, header, mapper, service_contract

LOADERS = []

CUSTOMER_TYPES = {"Документ.ЗаказПокупателя": "Customer Order"}
SUPPLIER_TYPES = {"Документ.ЗаказПоставщику": "Supplier Order"}
SETTLEMENT_DOCS = {
	"Документ.РеализацияТоваровУслуг": "Sales Shipment",
	"Документ.ПоступлениеТоваровУслуг": "Purchase Receipt",
}


def predefined(doctype, pid):
	return frappe.db.get_value(doctype, {"predefined_id": pid}, "name")


DIRECTION = {"customer_receipts": "receipt", "other_receipts": "receipt", "advance_holder_return": "receipt",
	"supplier_payments": "payment", "other_payments": "payment", "payroll": "payment", "taxes": "payment",
	"advance_holder_issue": "payment"}


def cash_flow(ctx, v, pid, r=None, direction=None):
	"""Стаття ДДС: з шапки або першого рядка розшифровки 1С, якщо її напрям підходить; інакше предвизначена."""
	direction = direction or DIRECTION.get(pid)
	candidates = [v] + [row.get("СтатьяДвиженияДенежныхСредств") for row in ((r or {}).get("РасшифровкаПлатежа") or [])[:1]]
	for c in candidates:
		name = ctx.ref(c, "Cash Flow Item")
		if name:
			d = frappe.db.get_value("Cash Flow Item", name, "direction")
			if not d or not direction or d == direction:
				return name
	return predefined("Cash Flow Item", pid) or frappe.db.get_value("Cash Flow Item", {"is_group": 0}, "name")


def money_header(ctx, r):
	vals = header(ctx, r, warehouse_field=None, department=False)
	vals["document_amount"] = num(r.get("СуммаДокумента"))
	return vals


def order_fits(doctype, name, counterparty, contract, receipt):
	"""Замовлення 1С, яке BeeOne прийме в розшифровці: проведене, того самого контрагента й договору, а в надходженні
	ще й не завершене (`_check_row_order` надходжень). В УТП оплата могла посилатися на непроведене замовлення, на
	замовлення іншого контрагента або виконане; тоді рядок лишається без замовлення (сальдо контрагента те саме)."""
	v = frappe.db.get_value(doctype, name, ["docstatus", "order_state", "counterparty", "contract"], as_dict=True)
	if not v or v.docstatus != 1 or v.counterparty != counterparty or (v.contract and v.contract != contract):
		return False
	if not receipt:
		return frappe.db.get_value(f"{doctype} State", v.order_state, "state_group") != "canceled" if v.order_state else True
	return bool(v.order_state) and frappe.db.get_value(f"{doctype} State", v.order_state, "state_group") in ("open", "in_progress")


def counterparty_account(ctx, v, counterparty):
	"""Рахунок контрагента з 1С, якщо він належить контрагенту документа й не закритий; в УТП у платежі міг стояти
	рахунок іншого контрагента."""
	name = ctx.ref(v, "Bank Account")
	if not name:
		return None
	a = frappe.db.get_value("Bank Account", name, ["owner", "owner_type", "is_closed"], as_dict=True)
	return name if a and a.owner_type == "counterparty" and a.owner == counterparty and not a.is_closed else None


def details(ctx, r, vals, contract_kind, order_types, receipt=False):
	"""Розшифровка платежу: договір, замовлення, документ розрахунків, суми, ПДВ."""
	from beeone_app.migration.utp.catalogs import vat_rate

	cp = vals["counterparty"]
	rows = []
	for row in r.get("РасшифровкаПлатежа") or []:
		contract = ctx.ref(row.get("ДоговорКонтрагента"), "Counterparty Contract")
		if contract:
			c_cp, c_kind, c_org = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "contract_kind", "organization"])
			if c_cp != cp or c_kind != contract_kind or c_org != vals["organization"]:
				contract = None
		contract = contract or service_contract(ctx, cp, vals["organization"], contract_kind)
		x = {"contract": contract, "settlement_rate": num(row.get("КурсВзаиморасчетов")) or 1,
			"settlement_multiplicity": int(num(row.get("КратностьВзаиморасчетов")) or 1),
			"payment_amount": num(row.get("СуммаПлатежа")),
			"settlement_amount": num(row.get("СуммаВзаиморасчетов")) or num(row.get("СуммаПлатежа")),
			"vat_rate": vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "БезНДС"),
			"vat_amount": min(abs(num(row.get("СуммаНДС"))), num(row.get("СуммаПлатежа")))}
		deal = row.get("Сделка") or {}
		if deal.get("type") in order_types:
			name = ctx.ref(deal, order_types[deal["type"]])
			if name and order_fits(order_types[deal["type"]], name, cp, contract, receipt):
				x["order_type"], x["order"] = order_types[deal["type"]], name
		sdoc = row.get("ДокументРасчетовСКонтрагентом") or {}
		if sdoc.get("type") in SETTLEMENT_DOCS:
			name = ctx.ref(sdoc, SETTLEMENT_DOCS[sdoc["type"]])
			if name:
				x["settlement_document_type"], x["settlement_document"] = SETTLEMENT_DOCS[sdoc["type"]], name
		mode = frappe.db.get_value("Counterparty Contract", contract, "settlement_mode")
		# документ розрахунків не передається: BeeOne перевіряє його залишок боргу, а порядок і суми оплат 1С
		# не завжди з ним сходяться; за договором «за документами» оплата лягає авансом, сальдо контрагента те саме
		x.pop("settlement_document_type", None), x.pop("settlement_document", None)
		x["settlement_type"] = "advance" if mode == "by_documents" else "debt"
		if x["payment_amount"] > 0:
			rows.append(x)
	if not rows:
		contract = service_contract(ctx, cp, vals["organization"], contract_kind)
		rows.append({"contract": contract, "settlement_rate": 1, "settlement_multiplicity": 1,
			"payment_amount": vals["document_amount"], "settlement_amount": vals["document_amount"],
			"vat_rate": vat_rate(ctx, "БезНДС"), "vat_amount": 0, "settlement_type": "debt"})
	# сума документа = сума розшифровки
	diff = round(vals["document_amount"] - sum(x["payment_amount"] for x in rows), 2)
	if diff:
		rows[-1]["payment_amount"] = round(rows[-1]["payment_amount"] + diff, 2)
		rows[-1]["settlement_amount"] = round(rows[-1]["settlement_amount"] + diff, 2)
	return rows


def other(ctx, vals, kind, r):
	# T-2720: «Прочий расход / приход» 1С на рахунок розрахунків (не 8 / 9 класу) — «Інші розрахунки» з цим рахунком
	op = enum(r.get("ВидОперации"))
	# ПеречислениеНалога стає «Сплатою податків» після запису (Sync.payroll_payment / payroll._convert): «Інші розрахунки»
	# з рахунком 64 / 65 не записалися б
	account = None if op == "ПеречислениеНалога" else expense_accounts_1c.settlement_account(r, expense_accounts_1c.ctx_codes(ctx))
	if account:
		person = ctx.ref(r.get("ФизЛицо"), "Individual")
		vals.update({"operation_kind": "other_settlements", "ledger_account": account,
			"counterparty": ctx.ref(r.get("Контрагент"), "Counterparty")
				or (person and frappe.db.get_value("Individual", person, "counterparty"))})
		return vals
	pid = "other_income" if kind == "income" else ("bank_services" if r.get("_bank_services") else "other_expenses")
	vals.update({"operation_kind": "other", "income_expense_item": predefined("Income Expense Item", pid),
		"business_line": business_line(ctx)})
	return vals


def extra_kind(doctype, vals):
	"""T-3093: «Інше надходження» зі статтею руху коштів додаткового виду (хук money_operation_kinds) — цим видом."""
	if vals.get("operation_kind") != "other":
		return vals.get("operation_kind")
	from beeone_app.money import operation_kinds

	return operation_kinds.kind_by_cash_flow_item(doctype, "other", vals.get("cash_flow_item"))


def with_party(ctx, r, vals, contract_kind, order_types, receipt=False):
	cp = ctx.ref(r.get("Контрагент"), "Counterparty")
	if not cp:
		return False
	vals["counterparty"] = cp
	vals["payment_details"] = details(ctx, r, vals, contract_kind, order_types, receipt)
	return True


def note(r, *parts):
	return "\n".join(p for p in [text(r.get("Комментарий"))] + [text(x) for x in parts] if p)


# ---------- каса ----------

@mapper("Документ.ПриходныйКассовыйОрдер")
def cash_receipt(ctx, r):
	vals = money_header(ctx, r)
	op = enum(r.get("ВидОперации"))
	vals.update({"cash_box": ctx.ref(r.get("Касса"), "Cash Box"),
		"accepted_from": text(r.get("ПринятоОт"), 140) or text(ctx.get(r.get("Контрагент")) and ctx.get(r.get("Контрагент"))["Наименование"], 140) or "—",
		"basis": text(r.get("Основание"), 140)})
	if op == "ОплатаПокупателя" and with_party(ctx, r, vals, "with_customer", CUSTOMER_TYPES, receipt=True):
		vals.update({"operation_kind": "customer_payment", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "customer_receipts", r)})
	elif op == "ВозвратДенежныхСредствПоставщиком" and with_party(ctx, r, vals, "with_supplier", SUPPLIER_TYPES, receipt=True):
		vals.update({"operation_kind": "supplier_refund", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_receipts", r)})
	else:
		other(ctx, vals, "income", r)
		vals["cash_flow_item"] = cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_receipts", r)
		vals["operation_kind"] = extra_kind("Cash Receipt", vals)
		vals["comment"] = note(r, f"1С: {op}", text(ctx.get(r.get("Контрагент")) and ctx.get(r.get("Контрагент"))["Наименование"]))
	return [("Cash Receipt", vals)]


@mapper("Документ.РасходныйКассовыйОрдер")
def cash_payment(ctx, r):
	vals = money_header(ctx, r)
	op = enum(r.get("ВидОперации"))
	vals.update({"cash_box": ctx.ref(r.get("Касса"), "Cash Box"), "issued_to": text(r.get("Выдать"), 140) or "—",
		"basis": text(r.get("Основание"), 140)})
	if op == "ОплатаПоставщику" and with_party(ctx, r, vals, "with_supplier", SUPPLIER_TYPES):
		vals.update({"operation_kind": "supplier_payment", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "supplier_payments", r)})
	elif op == "ВозвратДенежныхСредствПокупателю" and with_party(ctx, r, vals, "with_customer", CUSTOMER_TYPES):
		vals.update({"operation_kind": "customer_refund", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_payments", r)})
	else:
		other(ctx, vals, "expense", r)
		vals["cash_flow_item"] = cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_payments", r)
		vals["comment"] = note(r, f"1С: {op}")
	return [("Cash Payment", vals)]


# ---------- банк ----------

@mapper("Документ.ПлатежноеПоручениеВходящее")
def bank_receipt(ctx, r):
	vals = money_header(ctx, r)
	op = enum(r.get("ВидОперации"))
	vals.update({"bank_account": ctx.ref(r.get("СчетОрганизации"), "Bank Account") or org_account(vals["organization"]),
		"bank_document_number": text(r.get("НомерВходящегоДокумента"), 20), "bank_document_date": date(r.get("ДатаВходящегоДокумента")),
		"payment_purpose": text(r.get("НазначениеПлатежа"), 140)})
	if op == "ОплатаПокупателя" and with_party(ctx, r, vals, "with_customer", CUSTOMER_TYPES, receipt=True):
		vals.update({"operation_kind": "customer_payment", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "customer_receipts", r),
			"counterparty_bank_account": counterparty_account(ctx, r.get("СчетКонтрагента"), vals["counterparty"])})
	elif op == "ВозвратДенежныхСредствПоставщиком" and with_party(ctx, r, vals, "with_supplier", SUPPLIER_TYPES, receipt=True):
		vals.update({"operation_kind": "supplier_refund", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_receipts", r),
			"counterparty_bank_account": counterparty_account(ctx, r.get("СчетКонтрагента"), vals["counterparty"])})
	else:
		other(ctx, vals, "income", r)
		vals["cash_flow_item"] = cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_receipts", r)
		vals["operation_kind"] = extra_kind("Bank Receipt", vals)
		vals["comment"] = note(r, f"1С: {op}", text(ctx.get(r.get("Контрагент")) and ctx.get(r.get("Контрагент"))["Наименование"]))
	if not vals["bank_account"]:
		raise ValueError("рахунок організації не перенесено")
	return [("Bank Receipt", vals)]


@mapper("Документ.ПлатежноеПоручениеИсходящее")
def bank_payment(ctx, r):
	vals = money_header(ctx, r)
	op = enum(r.get("ВидОперации"))
	account = ctx.ref(r.get("СчетОрганизации"), "Bank Account") or org_account(vals["organization"])
	if not account:
		raise ValueError("рахунок організації не перенесено")
	if op == "ПереводНаДругойСчет":
		target = ctx.ref(r.get("СчетКонтрагента"), "Bank Account")
		if target and frappe.db.get_value("Bank Account", target, "owner_type") == "organization":
			return [("Cash Transfer", transfer(ctx, r, vals, account, target))]
	vals.update({"bank_account": account, "bank_document_number": text(r.get("НомерПоручения") or r.get("Номер"), 20),
		"bank_document_date": min(date(r.get("ДатаОплаты")) or vals["posting_date"], vals["posting_date"]),
		"payment_purpose": text(r.get("НазначениеПлатежа"), 140) or text(r.get("Комментарий"), 140) or "—"})
	if op == "ОплатаПоставщику" and with_party(ctx, r, vals, "with_supplier", SUPPLIER_TYPES):
		vals.update({"operation_kind": "supplier_payment", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "supplier_payments", r),
			"counterparty_bank_account": counterparty_account(ctx, r.get("СчетКонтрагента"), vals["counterparty"])})
	elif op == "ВозвратДенежныхСредствПокупателю" and with_party(ctx, r, vals, "with_customer", CUSTOMER_TYPES):
		vals.update({"operation_kind": "customer_refund", "cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "other_payments", r),
			"counterparty_bank_account": counterparty_account(ctx, r.get("СчетКонтрагента"), vals["counterparty"])})
	else:
		pid = {"ПеречислениеНалога": "taxes", "ПеречислениеЗП": "payroll"}.get(op, "other_payments")
		other(ctx, vals, "expense", r)
		vals["cash_flow_item"] = cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), pid)
		vals["comment"] = note(r, f"1С: {op}", text(ctx.get(r.get("Контрагент")) and ctx.get(r.get("Контрагент"))["Наименование"]))
	return [("Bank Payment", vals)]


def org_account(organization):
	return frappe.db.get_value("Organization", organization, "main_bank_account")


def transfer(ctx, r, vals, source, target):
	amount = vals["document_amount"]
	return {"posting_date": vals["posting_date"], "posting_time": vals["posting_time"], "organization": vals["organization"],
		"source_kind": "bank", "source_bank_account": source, "target_kind": "bank", "target_bank_account": target,
		"source_currency": "UAH", "target_currency": "UAH", "exchange_rate": 1, "exchange_multiplicity": 1,
		"source_amount": amount, "target_amount": amount,
		"cash_flow_item": cash_flow(ctx, r.get("СтатьяДвиженияДенежныхСредств"), "transfer", r),
		"payment_purpose": text(r.get("НазначениеПлатежа"), 140), "comment": vals.get("comment")}


# ---------------------------------------------------------------- коригування боргу

def _settlement_moves(ctx):
	"""Рухи 1С «ВзаиморасчетыСКонтрагентами» документів КорректировкаДолга: {guid документа: [рядки]}."""
	if not hasattr(ctx, "_debt_moves"):
		ctx._debt_moves = {}
		for m in ctx.pkg.records("РегистрНакопления.ВзаиморасчетыСКонтрагентами"):
			if m["Регистратор"]["type"] == "Документ.КорректировкаДолга" and m.get("Активность", True):
				ctx._debt_moves.setdefault(m["Регистратор"]["ref"], []).append(m)
	return ctx._debt_moves


@mapper("Документ.КорректировкаДолга")
def debt_correction(ctx, r):
	"""Перенесення й взаємозалік боргів УТП (між пов'язаними контрагентами) → Взаємозалік «Зустрічні вимоги».

	Рядки беруться з рухів 1С: рух «+» по договору з покупцем гасить аванс покупця, «−» — його борг; по договору з
	постачальником «−» гасить наш аванс постачальнику, «+» — наш борг. Так сальдо кожного контрагента збігається з 1С.
	"""
	org = ctx.ref(r.get("Организация"), "Organization")
	per_cp = {}  # контрагент → (рядки покупця, рядки постачальника): у взаємозаліку BeeOne договори одного контрагента
	for m in _settlement_moves(ctx).get(r["Ссылка"]["ref"], []):
		cp = ctx.ref(m.get("Контрагент"), "Counterparty")
		contract = ctx.ref(m.get("ДоговорКонтрагента"), "Counterparty Contract")
		kind = frappe.db.get_value("Counterparty Contract", contract, "contract_kind") if contract else None
		if kind not in ("with_customer", "with_supplier"):
			kind = "with_supplier" if frappe.db.get_value("Counterparty", cp, "is_supplier") and \
				not frappe.db.get_value("Counterparty", cp, "is_customer") else "with_customer"
			contract = None
		if not contract or frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") == "by_documents":
			contract = service_contract(ctx, cp, org, kind)
		amount = num(m.get("СуммаУпр")) * (-1 if enum(m.get("ВидДвижения")) in ("Expense", "Расход") else 1)
		if not amount:
			continue
		customer_rows, supplier_rows = per_cp.setdefault(cp, ([], []))
		if kind == "with_customer":
			customer_rows.append({"contract": contract, "settlement_type": "advance" if amount > 0 else "debt",
				"settlement_amount": abs(amount), "amount": abs(amount)})
		else:
			supplier_rows.append({"contract": contract, "settlement_type": "advance" if amount < 0 else "debt",
				"settlement_amount": abs(amount), "amount": abs(amount)})
	out = []
	for n, (cp, (customer_rows, supplier_rows)) in enumerate(sorted(per_cp.items())):
		# «Зустрічні вимоги» вимагають, щоб контрагент шапки був і покупцем, і постачальником
		frappe.db.set_value("Counterparty", cp, {"is_customer": 1, "is_supplier": 1, "is_other_party": 0})
		vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org,
			"operation_kind": "counter_claims", "counterparty": cp,
			"basis": f"1С: {enum(r.get('ВидОперации'))} {text(r.get('Номер'))} від {date(r['Дата'])}",
			"comment": text(r.get("Комментарий")), "customer_debts": customer_rows, "supplier_debts": supplier_rows}
		if n:
			vals["__suffix"] = f":{n}"
			vals["__name"] = f"{text(r.get('Номер'))}-{r['Дата'][2:4]}-{n + 1}"
		out.append(("Debt Offset", vals))
	if not out and r.get("ОтражатьВУправленческомУчете") is False:
		out = _ledger_only_offset(ctx, r, org)
	return out


def _ledger_only_offset(ctx, r, org):
	"""Взаємозалік 1С лише в бухобліку (без рухів управлінських розрахунків): рядки — з «СуммыДолга»; дебітор і кредитор
	можуть бути різними картками (зустрічні вимоги з другим контрагентом-кредитором); документ без управлінського обліку."""
	customer_rows, supplier_rows = [], []
	for row in r.get("СуммыДолга") or []:
		contract = ctx.ref(row.get("ДоговорКонтрагента"), "Counterparty Contract")
		amount = num(row.get("СуммаВзаиморасчетов")) or num(row.get("Сумма"))
		if not (contract and amount):
			continue
		target = customer_rows if enum(row.get("ТипКонтрагента")) == "Покупатель" else supplier_rows
		target.append({"contract": contract, "settlement_type": "debt", "settlement_amount": amount, "amount": amount})
	if not (customer_rows and supplier_rows):
		return []
	debtor = ctx.ref(r.get("КонтрагентДебитор"), "Counterparty")
	creditor = ctx.ref(r.get("КонтрагентКредитор"), "Counterparty")
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org,
		"operation_kind": "counter_claims", "counterparty": debtor,
		"second_counterparty": creditor if creditor and creditor != debtor else None,
		"reflect_in_management": 0, "reflect_in_ledger": 1,
		"basis": f"1С: {enum(r.get('ВидОперации'))} {text(r.get('Номер'))} від {date(r['Дата'])}",
		"comment": text(r.get("Комментарий")), "customer_debts": customer_rows, "supplier_debts": supplier_rows}
	return [("Debt Offset", vals)]


@mapper("Документ.АвансовыйОтчет")
def expense_report(ctx, r):
	"""Авансовий звіт 1С → «Авансовий звіт»: витрати («Прочее») статтями витрат 1С, товари («Товары») на склад."""
	from beeone_app.migration.utp.catalogs import vat_rate
	from beeone_app.migration.utp.documents import business_line, default_department, item_row

	org = ctx.ref(r.get("Организация"), "Organization")
	person = ctx.ref(r.get("ФизЛицо"), "Individual")
	holder = frappe.db.get_value("Employee", {"individual": person, "organization": org}, "name") if person else None
	if not holder:
		raise ValueError("підзвітну особу (працівника) не перенесено")
	includes = bool(r.get("СуммаВключаетНДС"))
	expenses = []
	for row in r.get("Прочее") or []:
		amount, vat = num(row.get("Сумма")), num(row.get("СуммаНДС"))
		expenses.append({"description": text(row.get("Содержание")) or "—",
			"expense_account": expense_accounts_1c.row_account(ctx, row),
			"income_expense_item": ctx.ref(row.get("СтатьяЗатрат"), "Income Expense Item")
				or frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name"),
			"business_line": business_line(ctx), "amount": amount - vat if includes else amount,
			"vat_rate": vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "БезНДС"),
			"vat_amount": vat, "total": amount if includes else amount + vat,
			"supplier": ctx.ref(row.get("Контрагент"), "Counterparty"),
			"supplier_document": " ".join(filter(None, [text(row.get("ВидДокВходящий")), text(row.get("НомерВходящегоДокумента")),
				date(row.get("ДатаВходящегоДокумента")) or ""]))[:140] or None})
	inventory = [item_row(ctx, row, includes_vat=includes) for row in r.get("Товары") or []]
	for x in inventory:
		x.pop("uom_doctype", None)
		x.pop("conversion_factor", None)
	if not (expenses or inventory):
		return []
	vals = {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org,
		"reflect_in_ledger": 0 if r.get("ОтражатьВБухгалтерскомУчете") is False else 1,
		"advance_holder": holder, "department": default_department(ctx),
		"warehouse": ctx.ref(r.get("СкладОрдер"), "Business Unit") if inventory else None,
		"currency": ctx.ref(r.get("ВалютаДокумента"), "Currency") or "UAH", "exchange_rate": num(r.get("КурсДокумента")) or 1,
		"exchange_multiplicity": int(num(r.get("КратностьДокумента")) or 1), "amount_includes_vat": int(includes),
		"comment": text(r.get("Комментарий")) or f"З 1С: Авансовый отчет № {text(r.get('Номер'))}",
		"expenses": expenses, "inventory": inventory}
	return [("Expense Report", vals)]


@mapper("Документ.АктСверкиВзаиморасчетов")
def reconciliation_act(ctx, r):
	"""Акт звірки взаєморозрахунків 1С → «Акт звірки»: рядки за даними організації й контрагента як у 1С, залишок на
	початок і розбіжність — з 1С (стан «Узгоджено», якщо розбіжності немає, інакше «Є розбіжності»)."""
	org = ctx.ref(r.get("Организация"), "Organization")
	cp = ctx.ref(r.get("Контрагент"), "Counterparty")
	if not cp:
		raise ValueError("контрагента не перенесено")
	ours, unlinked = [], []
	for row in r.get("ПоДаннымОрганизации") or []:
		hit = ctx.map.target(row.get("Документ")) if not empty(row.get("Документ")) else None
		if not hit:
			# a document of 1С that is not in BeeOne (not posted in 1С): the row keeps its text, the act names it
			unlinked.append(text(row.get("Представление")))
			continue
		ours.append({"operation_date": date(row.get("Дата")) or date(r["Дата"]),
			"document_type": hit[0], "document": hit[1],
			"description": (text(row.get("Представление")) or "—")[:140],
			"our_debit": num(row.get("Дебет")), "our_credit": num(row.get("Кредит"))})
	theirs = [{"operation_date": date(row.get("Дата")) or date(r["Дата"]), "description": (text(row.get("Представление")) or "—")[:140],
		"their_debit": num(row.get("Дебет")), "their_credit": num(row.get("Кредит"))} for row in r.get("ПоДаннымКонтрагента") or []]
	opening = num(r.get("ОстатокНаНачало"))
	our_closing = round(opening + sum(x["our_debit"] for x in ours) - sum(x["our_credit"] for x in ours), 2)
	difference = num(r.get("Расхождение"))
	return [("Reconciliation Act", {
		"posting_date": date(r["Дата"]), "organization": org, "counterparty": cp,
		"contract": ctx.ref(r.get("ДоговорКонтрагента"), "Counterparty Contract"),
		"period_from": date(r.get("ДатаНачала")) or date(r["Дата"]), "period_to": date(r.get("ДатаОкончания")) or date(r["Дата"]),
		"currency": ctx.ref(r.get("ВалютаДокумента"), "Currency") or "UAH",
		"state": ("agreed" if abs(difference) < 0.005 else "disputed") if r.get("Проведен") else "draft",
		"our_opening": opening, "their_closing": round(difference - our_closing, 2),
		"comment": "\n".join(filter(None, [text(r.get("Комментарий")) or f"З 1С: Акт сверки № {text(r.get('Номер'))}",
			("Рядки з документами, яких немає в BeeOne: " + "; ".join(unlinked)) if unlinked else ""])),
		"our_records": ours, "their_records": theirs})]


@mapper("Документ.ЗаявкаНаРасходованиеСредств")
def payment_request(ctx, r):
	"""Заявка на витрачання коштів 1С → «Заявка на витрачання коштів» (стан 1С «Подготовлен» → «На погодженні»,
	«Утвержден» → «Погоджено», «Отклонен» → «Відхилено»)."""
	org = ctx.ref(r.get("Организация"), "Organization")
	rows = r.get("РасшифровкаПлатежа") or [{}]
	cash = enum(r.get("ФормаОплаты")) == "Наличные"
	user = ctx.ref(r.get("Ответственный"), "User")
	requester = (frappe.db.get_value("Employee", {"user": user, "organization": org}, "name") if user else None) or \
		frappe.db.get_value("Employee", {"organization": org, "state": "working"}, "name", order_by="creation")
	cp = ctx.ref(r.get("Контрагент"), "Counterparty")
	contract = ctx.ref(rows[0].get("ДоговорКонтрагента"), "Counterparty Contract")
	if not contract and cp:
		contract = service_contract(ctx, cp, org, "with_customer")
	state = {"Подготовлен": "pending", "Утвержден": "approved", "Отклонен": "rejected"}.get(enum(r.get("Состояние")), "pending")
	return [("Payment Request", {
		"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org, "requester": requester,
		"counterparty": cp, "contract": contract, "cash_kind": "cash" if cash else "bank",
		"cash_box": ctx.ref(r.get("БанковскийСчетКасса"), "Cash Box") if cash else None,
		"bank_account": None if cash else ctx.ref(r.get("БанковскийСчетКасса"), "Bank Account"),
		"currency": ctx.ref(r.get("ВалютаДокумента"), "Currency") or "UAH", "exchange_rate": num(r.get("КурсДокумента")) or 1,
		"exchange_multiplicity": int(num(r.get("КратностьДокумента")) or 1),
		"cash_flow_item": ctx.ref(rows[0].get("СтатьяДвиженияДенежныхСредств"), "Cash Flow Item"),
		"document_amount": num(r.get("СуммаДокумента")), "payment_date": date(r.get("ДатаРасхода")) or date(r["Дата"]),
		"payment_purpose": text(r.get("НазначениеПлатежа"))[:140] or None,
		"comment": text(r.get("Комментарий")) or f"З 1С: Заявка на расходование средств № {text(r.get('Номер'))} ({enum(r.get('ВидОперации'))})",
		"__after": {"approval_state": state}})]
