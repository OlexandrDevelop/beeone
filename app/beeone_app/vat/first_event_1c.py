# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перша подія з ПДВ як у 1С УТП (T-2717, docs/пдв/перша-подія-1С.md): що з ПДВ документа — перша подія.

1С веде «ОжидаемыйИПодтвержденныйНДСПродаж / …Приобретений» за договором і угодою: угода — замовлення, якщо договір
ведеться «за замовленнями» (`vat_by_orders`), інакше договір у цілому. Залишок угоди на момент документа = відвантажено −
оплачено (з ПДВ):
- оплата — перша подія на суму, що перевищує неоплачене відвантаження угоди (залишок > 0 покриває оплату);
- відвантаження — перша подія на суму, не покриту попередніми оплатами угоди (залишок < 0 — передоплата).
Оплата й відвантаження в ту саму мить — спершу оплата. У залишок ідуть лише документи, що відображаються в бухобліку:
відвантаження з ПДВ («Оподатковується»), оплати від покупця / постачальнику, а повернення від покупця / постачальнику
(з ПДВ, угода — за документом-підставою) зменшують відвантажене (T-2821): оплата після повернення не гасить уже повернений борг. Звірка з регістрами 1С перенесених
документів: продажі 598 / 598, закупівлі 1 517 / 1 552.

Проводки (ledger/postings): відвантаження — Кт 6432 (Дт 6442) на ПДВ першої події, Кт 6431 (Дт 6441) на решту; оплата —
Дт 6431 Кт 6432 (Дт 6442 Кт 6441) на ПДВ першої події.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

CENT = Decimal("0.01")

SIDES = {
	"sale": {
		"events": (("Sales Shipment", "customer_order"), ("Service Act", "customer_order")),
		"payments": (("Bank Receipt", "Bank Receipt Payment Detail"), ("Cash Receipt", "Cash Receipt Payment Detail"),
			("Card Payment", "Card Payment Detail")),
		"payment_kind": "customer_payment",
		# повернення від покупця зменшує відвантажене угоди (T-2821): (документ, вид операції, підстава, її угода)
		"returns": (("Customer Return", "from_customer", "base_shipment", "Sales Shipment", "customer_order"),),
	},
	"purchase": {
		"events": (("Purchase Receipt", "supplier_order"), ("Landed Cost", None)),
		"payments": (("Bank Payment", "Bank Payment Detail"), ("Cash Payment", "Cash Payment Detail")),
		"payment_kind": "supplier_payment",
		"returns": (("Supplier Return", "to_supplier", "base_receipt", "Purchase Receipt", "supplier_order"),),
	},
}
SIDE_OF = {dt: side for side, s in SIDES.items() for dt, _ in (*s["events"], *s["payments"])}


def d(value):
	return Decimal(str(value or 0))


def _amount_sql(doctype):
	"""Сума документа з ПДВ: у додаткових витрат `document_amount` — без ПДВ, якщо ціни без ПДВ."""
	if doctype == "Landed Cost":
		return "document_amount + case when amount_includes_vat = 1 then 0 else coalesce(vat_amount, 0) end"
	return "document_amount"


def event_amount(doc):
	amount = d(doc.get("document_amount"))
	if doc.doctype == "Landed Cost" and not doc.get("amount_includes_vat"):
		amount += d(doc.get("vat_amount"))
	return amount


def deal(contract, order):
	"""Угода першої події: у договорі «за замовленнями» — замовлення ("" — без замовлення), інакше None — договір у цілому."""
	if contract and frappe.db.get_value("Counterparty Contract", contract, "vat_by_orders"):
		return order or ""
	return None


def _moment(doc):
	return str(doc.get("posting_date"))[:10], str(doc.get("posting_time") or "00:00:00")[:8]


def _order_condition(field, order, values):
	"""`order`: None — договір у цілому, "" — без замовлення, інакше замовлення."""
	if order is None:
		return "1 = 1"
	if not field:
		return "1 = 1" if not order else "1 = 0"
	if order:
		values["order"] = order
		return f"`{field}` = %(order)s"
	return f"(`{field}` is null or `{field}` = '')"


def balance(side, organization, contract, order, date, time, *, events_inclusive, payments_inclusive, exclude=None,
		returns=True):
	"""Відвантажено − повернено − оплачено (з ПДВ) за договором і угодою до моменту (у мить — за прапорцями), без документа
	`exclude` (doctype, ім'я): номери документів різних видів можуть збігатися. `returns` = False — без повернень, як рахувала
	перша подія документів, перенесених з 1С (їхні проводки — проводки 1С)."""
	ex_doctype, ex_name = exclude or (None, "")
	spec = SIDES[side]
	op = {True: "<=", False: "<"}
	total = Decimal(0)
	for doctype, order_field in spec["events"]:
		if not frappe.db.table_exists(doctype):
			continue
		values = {"organization": organization, "contract": contract, "date": date, "time": time,
			"exclude": ex_name if doctype == ex_doctype else ""}
		rows = frappe.db.sql(
			f"""select coalesce(sum({_amount_sql(doctype)}), 0) from `tab{doctype}`
			where docstatus = 1 and reflect_in_ledger = 1 and coalesce(vat_taxation, 'taxable') = 'taxable'
			and organization = %(organization)s and contract = %(contract)s and name != %(exclude)s
			and {_order_condition(order_field, order, values)}
			and (posting_date < %(date)s or (posting_date = %(date)s and posting_time {op[events_inclusive]} %(time)s))""",
			values,
		)
		total += d(rows[0][0])
	for doctype, kind, base_field, base_doctype, order_field in (spec.get("returns", ()) if returns else ()):
		if not frappe.db.table_exists(doctype):
			continue
		values = {"organization": organization, "contract": contract, "date": date, "time": time, "kind": kind,
			"exclude": ex_name if doctype == ex_doctype else ""}
		order_sql = _order_condition(order_field, order, values).replace(f"`{order_field}`", f"b.`{order_field}`")
		rows = frappe.db.sql(
			f"""select coalesce(sum(r.document_amount), 0) from `tab{doctype}` r
			left join `tab{base_doctype}` b on b.name = r.`{base_field}`
			where r.docstatus = 1 and r.reflect_in_ledger = 1 and coalesce(r.vat_taxation, 'taxable') = 'taxable'
			and coalesce(r.operation_kind, %(kind)s) = %(kind)s
			and r.organization = %(organization)s and r.contract = %(contract)s and r.name != %(exclude)s
			and {order_sql}
			and (r.posting_date < %(date)s or (r.posting_date = %(date)s and r.posting_time {op[events_inclusive]} %(time)s))""",
			values,
		)
		total -= d(rows[0][0])
	for doctype, table in spec["payments"]:
		values = {"organization": organization, "contract": contract, "date": date, "time": time,
			"exclude": ex_name if doctype == ex_doctype else "", "kind": spec["payment_kind"]}
		# Card Payment has no «Відображати в бухобліку»: завжди відображається
		reflect = "and p.reflect_in_ledger = 1" if frappe.get_meta(doctype).has_field("reflect_in_ledger") else ""
		rows = frappe.db.sql(
			f"""select coalesce(sum(r.payment_amount), 0) from `tab{table}` r join `tab{doctype}` p on p.name = r.parent
			where r.parenttype = '{doctype}' and p.docstatus = 1 {reflect} and p.operation_kind = %(kind)s
			and p.organization = %(organization)s and r.contract = %(contract)s and p.name != %(exclude)s
			and {_order_condition("order", order, values).replace("`order`", "r.`order`")}
			and (p.posting_date < %(date)s or (p.posting_date = %(date)s and p.posting_time {op[payments_inclusive]} %(time)s))""",
			values,
		)
		total -= d(rows[0][0])
	return total


def _with_returns(doc) -> bool:
	"""Повернення входять у залишок угоди для документів BeeOne; документ, перенесений з 1С, зберігає свої проводки (T-2821)."""
	from beeone_app.ledger.postings.vat import from_1c

	return not from_1c(doc)


def payment_first_vat(doc) -> Decimal:
	"""ПДВ оплати, що є першою подією: по рядках — частина понад неоплачене відвантаження угоди."""
	side = SIDE_OF.get(doc.doctype)
	if not side or doc.get("operation_kind") != SIDES[side]["payment_kind"]:
		return Decimal(0)
	date, time = _moment(doc)
	used = {}  # (договір, угода) → уже покрито попередніми рядками цього документа
	vat = Decimal(0)
	for row in doc.get("payment_details") or []:
		pay, row_vat = d(row.get("payment_amount")), d(row.get("vat_amount"))
		if pay <= 0 or not row_vat or not row.get("contract"):
			continue
		key = (row.get("contract"), deal(row.get("contract"), row.get("order")))
		if key not in used:
			used[key] = balance(side, doc.organization, key[0], key[1], date, time, events_inclusive=False,
				payments_inclusive=False, exclude=(doc.doctype, doc.name), returns=_with_returns(doc))
		debt = max(used[key], Decimal(0))
		covered = min(pay, debt)
		used[key] -= pay
		first = pay - covered
		if first > 0:
			vat += row_vat * first / pay
	return vat.quantize(CENT, rounding=ROUND_HALF_UP)


def event_first_vat(doc, vat_total=None) -> Decimal:
	"""ПДВ відвантаження, що є першою подією: частина, не покрита попередніми оплатами угоди."""
	side = SIDE_OF.get(doc.doctype)
	if not side:
		return Decimal(0)
	amount = event_amount(doc)
	vat = d(vat_total if vat_total is not None else doc.get("vat_amount"))
	if not vat:
		return Decimal(0)
	if amount <= 0:  # без суми документа покрити нічим — увесь ПДВ є першою подією
		return vat.quantize(CENT, rounding=ROUND_HALF_UP)
	order_field = dict(SIDES[side]["events"]).get(doc.doctype)
	date, time = _moment(doc)
	order = deal(doc.get("contract"), doc.get(order_field) if order_field else None)
	prepaid = -balance(side, doc.organization, doc.get("contract"), order, date, time,
		events_inclusive=False, payments_inclusive=True, exclude=(doc.doctype, doc.name), returns=_with_returns(doc))
	covered = min(amount, max(prepaid, Decimal(0)))
	return (vat * (amount - covered) / amount).quantize(CENT, rounding=ROUND_HALF_UP)


def account(code, fallback):
	"""Субрахунок 1С, якщо він є в плані рахунків, інакше рахунок-група."""
	return code if frappe.db.exists("Ledger Account", code) else fallback


def row_parts(doc, rows, vat_field="vat_amount"):
	"""{idx рядка: (ПДВ першої події, решта ПДВ)}: ПДВ першої події документа розкладається на рядки за порядком."""
	flags = getattr(doc, "flags", None)
	if flags is None:
		flags = frappe._dict()
	cache = flags.get("first_event_1c_rows") or {}
	key = tuple(int(r.get("idx") or 0) for r in rows)
	if key in cache:
		return cache[key]
	total = sum((d(r.get(vat_field)) for r in rows), Decimal(0))
	left = event_first_vat(doc, total)
	parts = {}
	for r in rows:
		vat = d(r.get(vat_field))
		first = min(vat, left) if vat > 0 else Decimal(0)
		left -= first
		parts[int(r.get("idx") or 0)] = (first, vat - first)
	cache[key] = parts
	flags.first_event_1c_rows = cache
	return parts
