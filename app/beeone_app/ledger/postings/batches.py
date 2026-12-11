# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Субконто «Партії» рахунків запасів у проводках документів, як у 1С УТП (docs/бухоблік/партії-запасів-бухобліку.md).

Правила проводок називають рахунок запасів із субконто «Номенклатура» і «Склади»; партію ставить цей модуль для всіх
документів одразу — після правил, перед записом (`engine.ledger_entries`). Сторона проводки отримує партію, коли її
рахунок має вид субконто «Партії» (`batch`), а правило партії не вказало:

- **Кт** рахунку з кількістю ділиться за партіями FIFO (`stock_batches`: черга рахунку й товару на момент документа, без
  його проводок), по рядку на партію; сума ділиться пропорційно вартості взятих частин партій (з політикою «Собівартість
  у бухобліку — партіями при проведенні» це і є вартість кожної партії), нестача — рядок без партії («<не заповнено>»).
  Кт без кількості (коригування вартості) — найстаріша партія. Рядки документа беруть з черги по черзі.
- **Дт** у парі з Кт рахунку з партіями (переміщення між складами, 281 → 282, 201 → 206) **зберігає партію** Кт.
- **Дт** надходження з кількістю відкриває партію — сам документ; «Додаткові витрати» — партія своєї прибуткової
  накладної; інший Дт без кількості — найновіша партія (так само рахує `stock_batches`).
- **Кт з від'ємною кількістю** (червоне сторно списання — повернення від покупця, ПП-4) відкриває партію — сам документ
  (T-2822).

Нестача Кт (рядок без партії) — від'ємна партія. Надходження (Дт з кількістю на інший рахунок чи товар, повернення) спершу
закриває нестачі по черзі (`stock_batches.cover`), і документ отримує проводки закриття (T-2822):
- **ПАР-1** «Закриття нестачі партії»: Дт рахунку запасів (субконто нестачі, без партії) Кт того самого рахунку (субконто
  нестачі, партія надходження) — кількість закритої нестачі, сума — її оцінка: нестача «<не заповнено>» стає нулем, склад
  не змінюється;
- **ПАР-2** «Коригування собівартості списання в мінус» (з політикою «партіями при проведенні»): Дт рахунку й субконто
  списання (902, 949, …) Кт рахунку запасів (партія надходження) — фактична вартість закритої кількості за ціною
  надходження мінус оцінка нестачі, без кількості.

Партія ставиться і без політики «партіями при проведенні»: тоді сума Кт — середня собівартість регістру «Запаси», а
кількість ділиться FIFO тією самою чергою, тож сальдо партій за кількістю збігається з чергою `stock_batches`.
"""

from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger import stock_batches as sb
from beeone_app.ledger.subaccounts import resolve_entry

BATCH = "batch"
ITEM = "item"
SIDES = ("dr", "cr")
QTY = Decimal("0.001")
CENT = Decimal("0.01")
CLOSE_RULE = "ПАР-1"
ADJUST_RULE = "ПАР-2"


def d(value) -> Decimal:
	return Decimal(str(value or 0))


def has_batch(account) -> bool:
	"""Рахунок веде субконто «Партії»."""
	if not account or not frappe.db.exists("Ledger Account", account):
		return False
	doc = frappe.get_cached_doc("Ledger Account", account)
	return any(row.subconto_kind == BATCH for row in doc.get("subconto") or [])


def _given(entry, side):
	return (entry.get(f"subconto_{side}") or {}).get(BATCH)


def _account(entry, side):
	"""The account the entry is written on (22 → 221, as `entry_writer`): the batch is a subconto of that account."""
	return resolve_entry(entry).get(f"account_{side}")


def _needs(entry, side) -> bool:
	return has_batch(_account(entry, side)) and not _given(entry, side)


def _item(entry, side):
	value = (entry.get(f"subconto_{side}") or {}).get(ITEM)
	return value[1] if isinstance(value, (list, tuple)) else value


class _Queues:
	"""Черги партій (рахунок, товар) документа: беруться з `stock_batches` і змінюються рядками документа по черзі."""

	def __init__(self, doc):
		self.doc = doc
		self.data = {}
		self.moments = {}
		self.landed = {}

	def _get(self, account, item):
		key = (account, item)
		if key not in self.data:
			found = sb.document_layers(self.doc, account, item)
			price = found[-1][2] / found[-1][1] if found and found[-1][1] > sb.EPS else None
			queue = OrderedDict((batch, [qty, amount]) for batch, qty, amount in found)
			self.data[key] = (queue, price, sb.document_deficits(self.doc, account, item))
		return self.data[key]

	def _order(self, queue):
		live = [b for b in queue if queue[b][0] > sb.EPS or queue[b][1] != 0]
		return sorted(live, key=lambda b: sb._batch_moment(b, self.moments))

	def credit(self, account, item, qty, amount) -> list[tuple]:
		"""[(партія або None, кількість, вага суми)] Кт рахунку."""
		queue, price, _short = self._get(account, item)
		if qty < 0:
			# червоне сторно списання (повернення від покупця): партія — сам документ
			return [((self.doc.doctype, self.doc.name), qty, amount)]
		if qty > 0:
			parts, short = sb.take_parts(queue, self._order(queue), qty)
			if short > sb.EPS:
				parts.append((None, short, short * price if price else Decimal(0)))
			return parts or [(None, qty, amount)]
		live = self._order(queue)
		if not live:
			return [(None, qty, amount)]
		queue[live[0]][0] -= qty
		queue[live[0]][1] -= amount
		return [(live[0], qty, amount)]

	def put(self, account, item, batch, qty, amount):
		"""Дт переміщення: партія повертається в чергу рахунку (лише вже прочитану — інакше її рахує `stock_batches`)."""
		key = (account, item)
		if batch and key in self.data:
			layer = self.data[key][0].setdefault(batch, [Decimal(0), Decimal(0)])
			layer[0] += qty
			layer[1] += amount

	def short(self, account, item, piece):
		"""Рядок Кт без партії — нестача (від'ємна партія) черги рахунку."""
		self._get(account, item)[2].append(sb.deficit(
			d(piece.get("qty_cr")), d(piece.get("amount")), piece.get("account_dr"),
			_plain(piece.get("subconto_dr")), _plain(piece.get("subconto_cr")),
		))

	def receive(self, account, item, batch, qty, amount) -> list[tuple]:
		"""Надходження в партію черги рахунку: закриває нестачі (`stock_batches.receive`), повертає закриті частини."""
		queue, _price, short = self._get(account, item)
		return sb.receive(queue, short, batch, qty, amount)

	def opening(self, account, item, qty):
		"""Партія Дт надходження."""
		doc = self.doc
		if doc.doctype == sb.LANDED and item:
			receipt = sb._landed_batch(doc.name, item, self.landed)
			if receipt:
				return "Purchase Receipt", receipt
		if qty == 0 and item:
			live = self._order(self._get(account, item)[0])
			if live:
				return live[-1]
		return doc.doctype, doc.name


def _proportional(total: Decimal, weights: list[Decimal], step: Decimal) -> list[Decimal]:
	"""`total` пропорційно `weights` з кроком `step`; залишок округлення — останній ненульовій частині."""
	whole = sum(weights, Decimal(0))
	if not whole or not total:
		return [Decimal(0) for _ in weights]
	out = [(total * w / whole).quantize(step, rounding=ROUND_HALF_UP) for w in weights]
	last = max((i for i, w in enumerate(weights) if w), default=len(weights) - 1)
	out[last] += total - sum(out, Decimal(0))
	return out


def _split(entry: dict, parts: list[tuple]) -> list[dict]:
	"""Рядки проводки за частинами Кт [(партія, кількість, вага)]: кількість Кт — частини, сума — пропорційно вазі."""
	if len(parts) == 1:
		return [dict(entry)]
	qtys = [q for _b, q, _w in parts]
	weights = [w for _b, _q, w in parts]
	if not sum(weights, Decimal(0)):
		weights = qtys
	amounts = _proportional(d(entry.get("amount")), weights, CENT)
	qty_cr = d(entry.get("qty_cr"))
	qty_dr = d(entry.get("qty_dr"))
	dr_parts = qtys if qty_dr == qty_cr else _proportional(qty_dr, qtys, QTY)
	currency = {
		key: _proportional(d(entry.get(key)), weights, CENT) for key in ("currency_amount_dr", "currency_amount_cr")
		if entry.get(key)
	}
	pieces = []
	for i, qty in enumerate(qtys):
		piece = dict(entry)
		piece["amount"] = amounts[i]
		piece["qty_cr"] = float(qty)
		if entry.get("qty_dr"):
			piece["qty_dr"] = float(dr_parts[i])
		for key, values in currency.items():
			piece[key] = values[i]
		pieces.append(piece)
	return pieces


def _with_batch(subconto, batch):
	return {**(subconto or {}), BATCH: batch}


def _plain(subconto) -> dict:
	return {kind: value for kind, value in (subconto or {}).items() if kind != BATCH}


def _closing(doc, account, batch, qty, amount, closed) -> list[dict]:
	"""Проводки ПАР-1 / ПАР-2 надходження (`qty`, `amount`) у партію `batch`, що закрило нестачі `closed`."""
	from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

	adjust = bool(closed) and ledger_cost_on_posting(doc)
	out = []
	for gap, take, estimate in closed:
		where = _plain(gap.cr_subconto)
		out.append({
			"account_dr": account, "subconto_dr": dict(where), "account_cr": account, "subconto_cr": _with_batch(where, batch),
			"amount": estimate, "qty_dr": float(take), "qty_cr": float(take), "content": "Закриття нестачі партії",
			"rule_code": CLOSE_RULE,
		})
		actual = (amount * take / qty).quantize(CENT, rounding=ROUND_HALF_UP) if qty else Decimal(0)
		if adjust and gap.dr and actual != estimate:
			out.append({
				"account_dr": gap.dr, "subconto_dr": dict(gap.dr_subconto), "account_cr": account,
				"subconto_cr": _with_batch(where, batch), "amount": actual - estimate,
				"content": "Коригування собівартості списання в мінус", "rule_code": ADJUST_RULE,
			})
	return out


def assign(doc, entries: list[dict]) -> list[dict]:
	"""Проводки документа зі субконто «Партії» на рахунках запасів (див. опис модуля)."""
	if not any(_needs(entry, side) for entry in entries for side in SIDES):
		return entries
	queues = _Queues(doc)
	out, closing = [], []
	for entry in entries:
		need_dr, need_cr = _needs(entry, "dr"), _needs(entry, "cr")
		if not (need_dr or need_cr):
			out.append(entry)
			continue
		account_dr, account_cr = _account(entry, "dr"), _account(entry, "cr")
		item_dr, item_cr = _item(entry, "dr"), _item(entry, "cr")
		amount = d(entry.get("amount"))
		move = has_batch(account_cr)  # Кт рахунку з партіями: Дт бере партію Кт
		# Дт і Кт того самого рахунку й товару (між складами) партій не змінює — як у `stock_batches`
		same = account_dr == account_cr and item_dr == item_cr
		if need_cr and item_cr:
			parts = queues.credit(account_cr, item_cr, d(entry.get("qty_cr")), amount)
		else:
			parts = [(_given(entry, "cr") if move else None, d(entry.get("qty_cr")), amount)]
		for piece, (batch, _qty, _weight) in zip(_split(entry, parts), parts):
			if need_cr and batch:
				piece["subconto_cr"] = _with_batch(piece.get("subconto_cr"), batch)
			qty_cr, piece_amount = d(piece.get("qty_cr")), d(piece.get("amount"))
			if need_cr and item_cr and not same:
				if qty_cr < 0:
					closed = queues.receive(account_cr, item_cr, batch, -qty_cr, -piece_amount)
					closing += _closing(doc, account_cr, batch, -qty_cr, -piece_amount, closed)
				elif qty_cr > 0 and not batch:
					queues.short(account_cr, item_cr, piece)
			if need_dr:
				qty_dr = d(piece.get("qty_dr"))
				if move and same:
					dr_batch = batch
					queues.put(account_dr, item_dr, batch, qty_dr, piece_amount)
				else:
					dr_batch = batch if move else queues.opening(account_dr, item_dr, qty_dr)
					if dr_batch and item_dr:
						closed = queues.receive(account_dr, item_dr, dr_batch, qty_dr, piece_amount)
						closing += _closing(doc, account_dr, dr_batch, qty_dr, piece_amount, closed)
				if dr_batch:
					piece["subconto_dr"] = _with_batch(piece.get("subconto_dr"), dr_batch)
			out.append(piece)
	return out + closing
