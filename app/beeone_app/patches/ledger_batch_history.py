"""Субконто «Партії» в перенесених з 1С проводках — з дзеркала 1С (docs/бухоблік/партії-запасів-бухобліку.md).

Документи, перенесені з 1С УТП, несуть проводки 1С, але без «Партій»: у плані рахунків BeeOne цього субконто не було, а
рядки 1С, що відрізнялися лише партією, запис проводок склав в один. Тут проводки рахунків із «Партіями» (281, 201, 26, …)
отримують партію з проводок 1С дзеркала (`private/onec-mirror/accounting/Хозрасчетный.jsonl`: «СубконтоДт/КтN» з
«ВидСубконтоДт/КтN» = «Партии»); документ партії 1С → документ BeeOne за `utp_map`.

Проводки реєстратора зіставляються з рядками 1С того самого документа за ключем (Дт, Кт, товар Дт, товар Кт):
- проводки ключа однакові, крім сум (зокрема одна складена), і суми та кількість збігаються з рядками 1С — вони
  замінюються рядками за партіями 1С (сума й кількість кожної партії — з 1С);
- інакше кожна проводка бере партію рядка 1С з тією самою сумою й кількістю; решта — без партії («<не заповнено>»).

Ключ, де вже є партія, не змінюється (повторний запуск нічого не робить). Проводки переписуються набором реєстратора
(`RecordSet.replace`): підсумки (Ledger Totals) змінюються в тій самій транзакції; суми рахунків не змінюються.
Закритий період не перешкоджає: змінюється лише аналітика.

Не в patches.txt — запускається вручну, спочатку `dry_run()`:
    bench --site <site> execute beeone_app.patches.ledger_batch_history.dry_run
    bench --site <site> execute beeone_app.patches.ledger_batch_history.execute
"""

import os
from collections import defaultdict
from decimal import Decimal

import frappe

BATCH = "batch"
ITEM = "item"
ONEC_BATCH = "4333dd1f-c9dd-425d-8cc5-2d0ed0c9d293"  # ПланВидовХарактеристик.ВидыСубконтоХозрасчетные «Партии»
ONEC_ITEM = "Справочник.Номенклатура"
REGISTER = "РегистрБухгалтерии.Хозрасчетный"
CHART = "ПланСчетов.Хозрасчетный"
SIDES = (("dr", "Дт"), ("cr", "Кт"))
SLOTS = (1, 2, 3)
CENT = Decimal("0.01")
QTY = Decimal("0.001")
SYSTEM = ("name", "creation", "modified", "owner", "modified_by", "docstatus", "idx", "_user_tags", "_comments",
	"_assign", "_liked_by")
SAMPLES = 30


def d(value) -> Decimal:
	return Decimal(str(value or 0))


def dry_run(mirror=None):
	return run(mirror, dry=True)


def execute(mirror=None):
	return run(mirror, dry=False)


class _UtpMap:
	"""`utp_map` для читання (як `mapping.Map`, але без створення таблиці й commit)."""

	def __init__(self, table):
		self.data = {(t, r): (dt, dn) for t, r, dt, dn in frappe.db.sql(f"select onec_type, onec_ref, doctype, docname from {table}")}

	def target(self, value):
		if not isinstance(value, dict) or "ref" not in value:
			return None
		return self.data.get((value.get("type"), value["ref"]))


class _Accounts:
	"""Рахунок BeeOne рахунку 1С і слот «Партій» рахунку BeeOne."""

	def __init__(self, pkg):
		self.codes = {r["Ссылка"]["ref"]: str(r.get("Код") or "").strip() for r in pkg.records(CHART)}
		self.slots = {}

	def account(self, value):
		from beeone_app.migration.utp.ledger_import import TO_PARENT

		code = self.codes.get((value or {}).get("ref"))
		if not code:
			return None
		if not frappe.db.exists("Ledger Account", code):
			code = TO_PARENT.get(code, code)
		return code if frappe.db.exists("Ledger Account", code) else None

	def slot(self, account):
		"""Номер слота субконто «Партії» рахунку або None."""
		if not account:
			return None
		if account not in self.slots:
			kinds = frappe.get_all("Ledger Account Subconto", filters={"parent": account, "parenttype": "Ledger Account"},
				pluck="subconto_kind", order_by="idx asc")
			self.slots[account] = kinds.index(BATCH) + 1 if BATCH in kinds else None
		return self.slots[account]


def _onec_rows(pkg, accounts, umap, counts):
	"""{реєстратор 1С (тип, ref): [рядок]} — рядки 1С з «Партіями» на рахунку BeeOne з «Партіями»."""
	from beeone_app.migration.utp.package import empty

	out = defaultdict(list)
	for r in pkg.records(REGISTER):
		if not r.get("Активность", True):
			continue
		row = {"amount": d(r.get("Сумма")), "qty_dr": d(r.get("КоличествоДт")), "qty_cr": d(r.get("КоличествоКт"))}
		useful = False
		for side, ru in SIDES:
			account = accounts.account(r.get(f"Счет{ru}"))
			row[f"account_{side}"] = account
			row[f"item_{side}"] = row[f"batch_{side}"] = None
			has_onec_batch = False
			for i in (1, 2, 3, 4):
				value = r.get(f"Субконто{ru}{i}")
				if (r.get(f"ВидСубконто{ru}{i}") or {}).get("ref") == ONEC_BATCH:
					has_onec_batch = True
					if not empty(value) and isinstance(value, dict):
						hit = umap.target(value)
						if hit:
							row[f"batch_{side}"] = tuple(hit)
						else:
							counts["batch_not_in_beeone"] += 1
				elif isinstance(value, dict) and value.get("type") == ONEC_ITEM:
					hit = umap.target(value)
					row[f"item_{side}"] = hit[1] if hit and hit[0] == "Item" else None
			if not has_onec_batch:
				continue
			counts["onec_sides"] += 1
			if not accounts.slot(account):
				counts["onec_sides_no_slot"] += 1  # 1521 / 1531: у BeeOne три субконто без «Партій»
				counts["no_slot_accounts"][account or "?"] += 1
				row[f"batch_{side}"] = None
				continue
			useful = True
		if useful:
			registrar = r.get("Регистратор") or {}
			out[(registrar.get("type"), registrar.get("ref"))].append(row)
	return out


def _registrars(umap, key):
	"""Документи BeeOne, на яких лежать проводки документа 1С: сам документ і операція «Проводки з 1С»."""
	found = []
	for onec_type in (key[0], f"{key[0]}:ledger"):
		hit = umap.data.get((onec_type, key[1]))
		if hit and hit not in found:
			found.append(tuple(hit))
	return found


def _value(row, side, kind):
	for i in SLOTS:
		if row.get(f"subconto_{side}_kind_{i}") == kind and row.get(f"subconto_{side}_{i}"):
			return row.get(f"subconto_{side}_{i}")
	return None


def _entry_key(row):
	return (row.account_dr, row.account_cr, _value(row, "dr", ITEM), _value(row, "cr", ITEM))


def _onec_key(row):
	return (row["account_dr"], row["account_cr"], row["item_dr"], row["item_cr"])


def _same_but_sums(rows):
	sums = {"amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr", "line_no", *SYSTEM}
	first = {k: v for k, v in rows[0].items() if k not in sums}
	return all({k: v for k, v in row.items() if k not in sums} == first for row in rows[1:])


def _close(a, b, n=1):
	return abs(d(a) - d(b)) <= CENT * max(n, 1)


def _with_batches(row, batches, accounts):
	"""Копія проводки з партіями {сторона: (DocType, документ)}."""
	new = dict(row)
	for side, batch in batches.items():
		slot = accounts.slot(row.get(f"account_{side}"))
		if not slot or not batch:
			continue
		new[f"subconto_{side}_kind_{slot}"] = BATCH
		new[f"subconto_{side}_doctype_{slot}"] = batch[0]
		new[f"subconto_{side}_{slot}"] = batch[1]
	return new


def _sides(row, accounts):
	return [side for side, _ru in SIDES if accounts.slot(row.get(f"account_{side}"))]


def _plan(entries, onec, accounts, counts, samples, registrar):
	"""{ім'я проводки: [нові рядки]} проводок реєстратора, яким дісталися партії."""
	by_key = defaultdict(list)
	for row in entries:
		if _sides(row, accounts):
			by_key[_entry_key(row)].append(row)
	onec_by_key = defaultdict(list)
	for row in onec:
		onec_by_key[_onec_key(row)].append(row)
	plan = {}
	for key, rows in by_key.items():
		sides = _sides(rows[0], accounts)
		if any(_value(row, side, BATCH) for row in rows for side in sides):
			counts["entries_already_filled"] += len(rows)
			continue
		source = onec_by_key.get(key) or []
		if not source:
			counts["entries_without_onec_rows"] += len(rows)
			continue
		groups = {}
		for r in source:
			batches = tuple(r[f"batch_{side}"] if side in sides else None for side in ("dr", "cr"))
			group = groups.setdefault(batches, {"amount": Decimal(0), "qty_dr": Decimal(0), "qty_cr": Decimal(0)})
			for field in group:
				group[field] += r[field]
		if not any(any(batches) for batches in groups):
			counts["entries_onec_without_batch"] += len(rows)
			continue
		total = {f: sum((d(row.get(f)) for row in rows), Decimal(0)) for f in ("amount", "qty_dr", "qty_cr")}
		onec_total = {f: sum((g[f] for g in groups.values()), Decimal(0)) for f in total}
		if _same_but_sums(rows) and _close(total["amount"], onec_total["amount"], len(source)) and all(
			abs(total[f] - onec_total[f]) <= QTY for f in ("qty_dr", "qty_cr")
		):
			template = rows[0]
			new_rows = []
			for batches, group in groups.items():
				new = _with_batches(template, {"dr": batches[0], "cr": batches[1]}, accounts)
				new["amount"] = group["amount"]
				for f in ("qty_dr", "qty_cr"):
					new[f] = group[f] if template.get(f) else template.get(f)
				new_rows.append(new)
			# the rounding of the collapsed rows stays on the last row: the sum of the account does not change
			new_rows[-1]["amount"] += total["amount"] - onec_total["amount"]
			plan[rows[0].name] = new_rows
			for row in rows[1:]:
				plan[row.name] = []
			counts["entries_filled"] += len(rows)
			counts["rows_written"] += len(new_rows)
			for batches in groups:
				for batch in batches:
					if batch:
						counts["batch_doctypes"][batch[0]] += 1
			continue
		# a row of 1C with the same amount and quantity for each entry
		left = list(groups.items())
		matched = 0
		for row in rows:
			hit = next((i for i, (_b, g) in enumerate(left) if _close(g["amount"], row.amount)
				and abs(g["qty_dr"] - d(row.qty_dr)) <= QTY and abs(g["qty_cr"] - d(row.qty_cr)) <= QTY), None)
			if hit is None:
				continue
			batches, _group = left.pop(hit)
			if any(batches):
				plan[row.name] = [_with_batches(row, {"dr": batches[0], "cr": batches[1]}, accounts)]
				matched += 1
		counts["entries_filled"] += matched
		counts["rows_written"] += matched
		unmatched = len(rows) - matched
		if unmatched:
			counts["entries_unmatched"] += unmatched
			if len(samples) < SAMPLES:
				samples.append(f"{registrar[0]} {registrar[1]}: {key[0]}–{key[1]} {key[2] or key[3] or ''}: "
					f"BeeOne {total['amount']} / 1С {onec_total['amount']}")
	return plan


def _rewrite(registrar, entries, plan):
	from frappe.beeone.registers.record_set import RecordSet, register_write

	rows = []
	for row in entries:
		for new in plan.get(row.name, [row]):
			rows.append({k: v for k, v in new.items() if k not in SYSTEM})
	for number, row in enumerate(rows, 1):
		row["line_no"] = number
	with register_write():
		RecordSet("Ledger Entry", registrar[0], registrar[1]).replace(rows)


def run(mirror=None, dry=True):
	"""Заповнити «Партії» проводок з дзеркала 1С; `dry` — лише порахувати. Повертає лічильники."""
	from beeone_app.migration.utp.mapping import TABLE
	from beeone_app.migration.utp.package import Package
	from beeone_app.migration.utp.sync import mirror_path

	path = mirror or mirror_path()
	pkg = Package(path)
	if not os.path.exists(pkg.file(REGISTER)) or not frappe.db.exists("Subconto Kind", BATCH):
		result = {"skipped": f"no mirror {pkg.file(REGISTER)} or no subconto kind «{BATCH}»", "dry": bool(dry)}
		print(result)
		return result
	if not frappe.db.sql("select 1 from information_schema.tables where table_name = %s", (TABLE,)):
		result = {"skipped": f"no table {TABLE}: nothing was migrated from 1C", "dry": bool(dry)}
		print(result)
		return result
	counts = defaultdict(int)
	counts["batch_doctypes"] = defaultdict(int)
	counts["no_slot_accounts"] = defaultdict(int)
	umap = _UtpMap(TABLE)
	accounts = _Accounts(pkg)
	onec = _onec_rows(pkg, accounts, umap, counts)
	samples = []
	for key, rows in onec.items():
		registrars = _registrars(umap, key)
		if not registrars:
			counts["onec_documents_not_in_beeone"] += 1
			continue
		counts["onec_documents"] += 1
		for registrar in registrars:
			entries = frappe.get_all("Ledger Entry", filters={"registrar_type": registrar[0], "registrar": registrar[1]},
				fields=["*"], order_by="line_no asc, creation asc, name asc")
			if not entries:
				continue
			plan = _plan(entries, rows, accounts, counts, samples, registrar)
			if not plan:
				continue
			counts["registrars_changed"] += 1
			if not dry:
				_rewrite(registrar, entries, plan)
	if not dry:
		frappe.db.commit()
	result = {key: dict(value) if isinstance(value, defaultdict) else value for key, value in counts.items()}
	result.update({"dry": bool(dry), "unmatched_samples": samples})
	print(result)
	return result
