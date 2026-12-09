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
			self.data[key] = (OrderedDict((batch, [qty, amount]) for batch, qty, amount in found), price)
		return self.data[key]

	def _order(self, queue):
		live = [b for b in queue if queue[b][0] > sb.EPS or queue[b][1] != 0]
		return sorted(live, key=lambda b: sb._batch_moment(b, self.moments))

	def credit(self, account, item, qty, amount) -> list[tuple]:
		"""[(партія або None, кількість, вага суми)] Кт рахунку."""
		queue, price = self._get(account, item)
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


def assign(doc, entries: list[dict]) -> list[dict]:
	"""Проводки документа зі субконто «Партії» на рахунках запасів (див. опис модуля)."""
	if not any(_needs(entry, side) for entry in entries for side in SIDES):
		return entries
	queues = _Queues(doc)
	out = []
	for entry in entries:
		need_dr, need_cr = _needs(entry, "dr"), _needs(entry, "cr")
		if not (need_dr or need_cr):
			out.append(entry)
			continue
		account_dr, account_cr = _account(entry, "dr"), _account(entry, "cr")
		item_dr, item_cr = _item(entry, "dr"), _item(entry, "cr")
		amount = d(entry.get("amount"))
		move = has_batch(account_cr)  # Кт рахунку з партіями: Дт бере партію Кт
		if need_cr and item_cr:
			parts = queues.credit(account_cr, item_cr, d(entry.get("qty_cr")), amount)
		else:
			parts = [(_given(entry, "cr") if move else None, d(entry.get("qty_cr")), amount)]
		for piece, (batch, _qty, _weight) in zip(_split(entry, parts), parts):
			if need_cr and batch:
				piece["subconto_cr"] = _with_batch(piece.get("subconto_cr"), batch)
			if need_dr:
				if move:
					dr_batch = batch
					queues.put(account_dr, item_dr, batch, d(piece.get("qty_dr")), d(piece.get("amount")))
				else:
					dr_batch = queues.opening(account_dr, item_dr, d(piece.get("qty_dr")))
				if dr_batch:
					piece["subconto_dr"] = _with_batch(piece.get("subconto_dr"), dr_batch)
			out.append(piece)
	return out
