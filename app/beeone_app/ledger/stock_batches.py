# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Партії запасів бухобліку — як у 1С УТП (T-2719, docs/бухоблік/партії-запасів-бухобліку.md).

1С списує собівартість документом при проведенні за партіями рахунку запасів (281: субконто «Номенклатура», «Партії»),
спосіб оцінки — FIFO. Партія — документ надходження: Дт рахунку запасів прибуткової накладної відкриває партію, «Додаткові
витрати» додають вартість партії своєї прибуткової накладної (рядок розподілу з тим самим товаром), інший Дт без кількості
— до найновішої партії. Кт рахунку запасів з кількістю бере найстаріші партії (за моментом документа партії), без кількості
— зменшує вартість найстарішої. Переміщення (Дт і Кт того самого рахунку) нейтральні. Склад не враховується — у 1С його
немає в субконто 281.

Історія — проводки (Ledger Entry) організації за рахунком і товаром до моменту документа, без проводок самого документа;
надходження в ту саму мить ідуть до документа (у 1С документи однієї миті впорядковані, прихід — раніше).
Документи, перенесені з 1С, несуть проводки 1С, тож партії на момент нового документа — ті самі, що в 1С.

Проводка із заповненим субконто «Партії» (`batch`, пара DocType + документ: проводки BeeOne пише
`beeone_app.ledger.postings.batches`, історію 1С заповнює `beeone_app.patches.ledger_batch_history`) рухає саме свою партію:
Дт — до неї, Кт — з неї; без субконто партія визначається, як описано вище.
"""

from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

import frappe

CENT = Decimal("0.01")
EPS = Decimal("0.0000001")
LANDED = "Landed Cost"
SLOTS = (1, 2, 3)
BATCH = "batch"
_BATCH_COLUMNS = ", ".join(
	f"subconto_{side}_kind_{i}, subconto_{side}_doctype_{i}, subconto_{side}_{i}" for side in ("dr", "cr") for i in SLOTS
)


def d(value) -> Decimal:
	return Decimal(str(value or 0))


def _moment(doc) -> tuple[str, str]:
	return str(doc.get("posting_date"))[:10], str(doc.get("posting_time") or "00:00:00")[:8]


def _item_condition(side):
	return " or ".join(f"(subconto_{side}_kind_{i} = 'item' and subconto_{side}_{i} = %(item)s)" for i in SLOTS)


def _history(organization, account, item, date, time, exclude):
	"""Проводки за рахунком і товаром до моменту, у порядку моменту."""
	return frappe.db.sql(
		f"""select registrar_type, registrar, posting_date, posting_time, account_dr, account_cr, amount, qty_dr, qty_cr,
			{_BATCH_COLUMNS}, ({_item_condition("dr")}) as on_dr, ({_item_condition("cr")}) as on_cr
		from `tabLedger Entry`
		where organization = %(organization)s and (account_dr = %(account)s or account_cr = %(account)s)
		and not (registrar_type = %(ex_type)s and registrar = %(ex_name)s)
		and (posting_date < %(date)s or (posting_date = %(date)s and (posting_time < %(time)s
			or (posting_time = %(time)s and account_dr = %(account)s and account_cr != %(account)s))))
		and (({_item_condition("dr")}) or ({_item_condition("cr")}))
		order by posting_date, posting_time, case when account_dr = %(account)s then 0 else 1 end, registrar, line_no""",
		{"organization": organization, "account": account, "item": item, "date": date, "time": time,
			"ex_type": exclude[0], "ex_name": exclude[1]},
		as_dict=True,
	)


def batch_of(entry, side):
	"""Партія (DocType, документ) зі субконто «Партії» сторони проводки або None."""
	for i in SLOTS:
		if entry.get(f"subconto_{side}_kind_{i}") == BATCH and entry.get(f"subconto_{side}_{i}"):
			return entry.get(f"subconto_{side}_doctype_{i}") or "", entry.get(f"subconto_{side}_{i}")
	return None


def _landed_batch(registrar, item, cache):
	key = (registrar, item)
	if key not in cache:
		cache[key] = frappe.db.get_value(LANDED + " Receipt", {"parent": registrar, "parenttype": LANDED, "item": item}, "receipt")
	return cache[key]


def _batch_moment(batch, cache):
	"""Момент документа партії (для черги FIFO); партія — (doctype, ім'я)."""
	if batch not in cache:
		row = frappe.db.get_value(batch[0], batch[1], ["posting_date", "posting_time"], as_dict=True) if batch[0] else None
		cache[batch] = (str(row.posting_date)[:10], str(row.posting_time or "00:00:00")[:8]) if row else ("", "")
	return cache[batch]


def layers(organization, account, item, date, time, exclude=("", "")) -> list[list]:
	"""Залишки партій [партія, кількість, вартість] на момент, у порядку FIFO."""
	queue: OrderedDict = OrderedDict()
	landed, moments = {}, {}

	def ordered():
		return sorted((b for b in queue if queue[b][0] > EPS or queue[b][1] != 0), key=lambda b: _batch_moment(b, moments))

	for e in _history(organization, account, item, date, time, exclude):
		debit = e.account_dr == account and e.on_dr
		credit = e.account_cr == account and e.on_cr
		known_dr, known_cr = batch_of(e, "dr"), batch_of(e, "cr")
		if debit and credit:
			# переміщення: партії не змінюються, хіба що субконто називає різні партії
			if known_dr and known_cr and known_dr != known_cr:
				_move(queue, known_cr, -1, e)
				_move(queue, known_dr, 1, e)
			continue
		amount = d(e.amount)
		if debit:
			qty = d(e.qty_dr)
			if known_dr:
				_move(queue, known_dr, 1, e)
				continue
			batch, own_batch = (e.registrar_type, e.registrar), False
			if e.registrar_type == LANDED:
				receipt = _landed_batch(e.registrar, item, landed)
				batch, own_batch = (("Purchase Receipt", receipt), True) if receipt else (batch, False)
			if qty == 0 and not own_batch and batch not in queue:
				live = ordered()
				batch = live[-1] if live else batch
			layer = queue.setdefault(batch, [Decimal(0), Decimal(0)])
			layer[0] += qty
			layer[1] += amount
		elif credit:
			qty = d(e.qty_cr)
			if known_cr:
				_move(queue, known_cr, -1, e)
				continue
			if qty <= 0:
				live = ordered()
				if live:
					queue[live[0]][1] -= amount
				continue
			_take(queue, ordered(), qty)
	return [[b, *queue[b]] for b in ordered()]


def _move(queue, batch, sign, e):
	"""Дт (sign 1) або Кт (sign -1) проводки з відомою партією: кількість і сума саме цієї партії."""
	layer = queue.setdefault(batch, [Decimal(0), Decimal(0)])
	layer[0] += sign * d(e.qty_dr if sign > 0 else e.qty_cr)
	layer[1] += sign * d(e.amount)


def take_parts(queue, order, qty) -> tuple[list, Decimal]:
	"""Списати кількість з партій у порядку `order`; повертає ([(партія, кількість, вартість)], нестача)."""
	parts, left = [], qty
	for batch in order:
		if left <= EPS:
			break
		layer_qty, layer_amount = queue[batch]
		if layer_qty <= EPS:
			continue
		if left >= layer_qty - EPS:
			parts.append((batch, layer_qty, layer_amount))
			left -= layer_qty
			queue[batch] = [Decimal(0), Decimal(0)]
		else:
			part = (layer_amount * left / layer_qty).quantize(CENT, rounding=ROUND_HALF_UP)
			parts.append((batch, left, part))
			queue[batch] = [layer_qty - left, layer_amount - part]
			left = Decimal(0)
	return parts, max(left, Decimal(0))


def _take(queue, order, qty) -> tuple[Decimal, Decimal]:
	"""Списати кількість з партій у порядку `order`; повертає (вартість, нестача)."""
	parts, short = take_parts(queue, order, qty)
	return sum((cost for _batch, _qty, cost in parts), Decimal(0)), short


def document_layers(doc, account, item) -> list[list]:
	"""`layers` на момент документа без його проводок; кеш на документ (`doc.flags`), повертає копію."""
	flags = getattr(doc, "flags", None)
	cache = flags.get("ledger_batch_layers") if flags is not None else None
	if cache is None:
		cache = {}
		if flags is not None:
			flags.ledger_batch_layers = cache
	if (account, item) not in cache:
		date, time = _moment(doc)
		cache[(account, item)] = layers(doc.organization, account, item, date, time, (doc.doctype, doc.name))
	return [[batch, qty, amount] for batch, qty, amount in cache[(account, item)]]


def costs(doc, account, rows) -> dict:
	"""{ключ рядка: вартість} — рядки (ключ, товар, кількість в одиницях обліку) документа списуються по черзі з партій
	на момент документа; нестача оцінюється за ціною останньої партії (без партій — 0)."""
	queues, result = {}, {}
	for key, item, qty in rows:
		if item not in queues:
			found = document_layers(doc, account, item)
			queues[item] = (OrderedDict((b, [q, a]) for b, q, a in found), [b for b, _, _ in found], {"price": None})
			if found and found[-1][1] > EPS:
				queues[item][2]["price"] = found[-1][2] / found[-1][1]
		queue, order, last = queues[item]
		cost, short = _take(queue, order, d(qty))
		if short > EPS and last["price"]:
			cost += (short * last["price"]).quantize(CENT, rounding=ROUND_HALF_UP)
		result[key] = cost.quantize(CENT, rounding=ROUND_HALF_UP)
	return result
