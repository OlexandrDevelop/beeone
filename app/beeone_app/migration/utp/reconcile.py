"""Звірка з 1С (docs/інтеграції/звірка-з-1С.md): проводки кожного документа 1С проти проводок BeeOne і підсумки регістрів
1С (обороти й залишки за місяць) проти тих самих підсумків BeeOne.

Проводки 1С — з дзеркала (`accounting/Хозрасчетный.jsonl`: повний журнал, кожен пакет обміну замінює рухи своїх
документів) або з пакета; підсумки 1С — останні, що прийшли з пакетом (`private/onec-totals/<розділ>.jsonl`).

	bench --site <site> execute beeone_app.migration.utp.reconcile.check_all
"""

import collections
import json
import os
import shutil

import frappe
from frappe.utils import cstr, flt, now_datetime

from beeone_app.ledger import parity
from beeone_app.migration.utp.package import EMPTY_REF, Package, read_jsonl

ACCOUNTING = "РегистрБухгалтерии.Хозрасчетный"
CHECK = "OneC Ledger Check"
SECTIONS = ("documents", "ledger", "stock", "settlements", "money", "payroll")
SECTION_TITLES = {"documents": "Проводки документів", "ledger": "ОСВ", "stock": "Товари", "settlements": "Розрахунки з контрагентами",
	"money": "Гроші", "payroll": "Зарплата"}
EPS, QTY_EPS = 0.01, 0.001


def totals_path():
	return frappe.get_site_path("private", "onec-totals")


def _ref(v):
	return v.get("ref") if isinstance(v, dict) and v.get("ref") and v.get("ref") != EMPTY_REF else None


def _month(v):
	return cstr(v)[:7]


# ------------------------------------------------------------------------------------------- рахунки 1С → план BeeOne


class Accounts:
	"""Код рахунку 1С → рахунок BeeOne так само, як при перенесенні проводок (ledger_import._account): субрахунок, якого
	в плані BeeOne немає, — батьківський."""

	def __init__(self, pkg):
		from beeone_app.migration.utp.ledger_import import TO_PARENT

		self.codes = {r["Ссылка"]["ref"]: cstr(r.get("Код")).strip() for r in pkg.records("ПланСчетов.Хозрасчетный") or []}
		self.existing = set(frappe.get_all("Ledger Account", pluck="name"))
		self.to_parent = TO_PARENT

	def code(self, code):
		code = cstr(code).strip()
		if not code:
			return None
		if code not in self.existing:
			code = self.to_parent.get(code, code)
		return code if code in self.existing else None

	def of(self, v):
		return self.code(self.codes.get(_ref(v)))


def onec_entries(rows, accounts):
	"""Проводки 1С документа як рядки для parity.aggregate (неактивні рухи — без них)."""
	out = []
	for r in rows:
		if r.get("Активность") is False:
			continue
		dr, cr = accounts.of(r.get("СчетДт")), accounts.of(r.get("СчетКт"))
		if dr or cr:
			out.append({"account_dr": dr or "", "account_cr": cr or "", "amount": flt(r.get("Сумма"))})
	return out


# ------------------------------------------------------------------------------------------- документи BeeOne документа 1С


def beeone_targets(onec_type, ref):
	"""[(doctype, ім'я)] документів BeeOne документа 1С (кілька видів операцій, бухоперація «Проводки з 1С»)."""
	rows = frappe.db.sql("select doctype, docname from utp_map where onec_type in (%s, %s) and left(onec_ref, 36) = %s",
		(onec_type, onec_type + ":ledger", ref[:36]))
	return [(dt, dn) for dt, dn in rows if dt and dn and frappe.db.exists(dt, dn)]


def beeone_entries(targets):
	if not targets:
		return []
	where = " or ".join(["(registrar_type = %s and registrar = %s)"] * len(targets))
	return frappe.db.sql(f'select account_dr, account_cr, amount from "tabLedger Entry" where {where}',
		[x for t in targets for x in t], as_dict=True)


def ledger_organizations():
	"""Організації, що ведуть бухоблік у BeeOne (є політика бухобліку з ledger_enabled)."""
	return set(frappe.get_all("Ledger Policy", filters={"ledger_enabled": 1}, pluck="organization"))


def _text(agg):
	return "\n".join(f"Дт {dr or '—'} Кт {cr or '—'}: {amount:,.2f}".replace(",", " ") for (dr, cr), amount in sorted(agg.items()))


def save_check(onec_type, ref, title, organization, day, onec_rows, accounts, packet=None, orgs=None, targets=None):
	"""Звірити проводки одного документа 1С; результат — запис «Звірка проводок з 1С» (один на документ 1С). Документ
	організації без бухобліку в BeeOne і документ без проводок в обох системах — без запису (наявний видаляється).
	`targets` — документи BeeOne, якщо їх визначено разом для кількох документів 1С (закриття місяця)."""
	orgs = ledger_organizations() if orgs is None else orgs
	targets = beeone_targets(onec_type, ref) if targets is None else targets
	onec = parity.aggregate(onec_entries(onec_rows, accounts))
	beeone = parity.aggregate(beeone_entries(targets))
	existing = frappe.db.get_value(CHECK, {"onec_ref": ref})
	if (organization and organization not in orgs) or (not onec and not beeone):
		if existing:
			frappe.delete_doc(CHECK, existing, force=1, ignore_permissions=True)
		return None
	category = parity.classify(beeone, onec)
	values = {
		"category": category, "onec_type": onec_type[:200], "onec_ref": ref[:80], "onec_title": cstr(title)[:255],
		"organization": organization, "posting_date": day,
		"beeone_documents": "\n".join(f"{dt} {dn}" for dt, dn in targets),
		"onec_total": round(sum(onec.values()), 2), "beeone_total": round(sum(beeone.values()), 2),
		"difference": "" if category == parity.EQUAL else "\n".join(
			f"{'більше в BeeOne' if side == 'HF' else 'більше в 1С'}: Дт/Кт {pair} {amount:,.2f}".replace(",", " ")
			for side, pair, amount in parity.differences(beeone, onec)),
		"onec_entries": _text(onec), "beeone_entries": _text(beeone), "packet": packet, "checked_at": now_datetime(),
	}
	if existing:
		frappe.db.set_value(CHECK, existing, values, update_modified=False)
	else:
		frappe.get_doc({"doctype": CHECK, **values}).insert(ignore_permissions=True)
	return category


class _Headers:
	"""Номер і дата документа 1С за посиланням (файл виду документа читається один раз)."""

	def __init__(self, *pkgs):
		self.pkgs = pkgs
		self.cache = {}

	def get(self, onec_type, ref):
		if onec_type not in self.cache:
			found = {}
			for pkg in self.pkgs:
				for r in pkg.records(onec_type) or []:
					found[r["Ссылка"]["ref"]] = (cstr(r.get("Номер")).strip(), cstr(r.get("Дата"))[:10])
			self.cache[onec_type] = found
		return self.cache[onec_type].get(ref) or ("", "")


def _siblings(targets):
	"""Документи 1С [(вид, посилання)], що потрапили в ті самі документи BeeOne (закриття місяця 1С — два документи
	в одному закритті BeeOne)."""
	out = set()
	for dt, dn in targets:
		for onec_type, onec_ref in frappe.db.sql("select onec_type, onec_ref from utp_map where doctype = %s and docname = %s",
				(dt, dn)):
			if onec_type.startswith("Документ."):
				out.add((onec_type.split(":", 1)[0], onec_ref[:36]))
	return out


def _check_rows(by_registrar, accounts, headers, orgs, packet=None, commit_every=0, rows_of=None):
	"""Звірка документів 1С {(вид, посилання): проводки 1С}. Документи 1С зі спільними документами BeeOne звіряються
	разом (запис — на перший з них, решта записів прибирається); проводки документа, якого немає в `by_registrar`, —
	`rows_of(вид, посилання)` (дзеркало)."""
	org_map = {}
	stats = collections.Counter()
	done = set()
	for n, ((onec_type, ref), rows) in enumerate(by_registrar.items(), 1):
		if (onec_type, ref) in done:
			continue
		targets = beeone_targets(onec_type, ref)
		group = sorted(_siblings(targets) | {(onec_type, ref)}) if targets else [(onec_type, ref)]
		if len(group) > 1:
			rows = []
			for key in group:
				rows += by_registrar[key] if key in by_registrar else (rows_of(*key) if rows_of else [])
			done |= set(group)
			for _t, other in group[1:]:
				name = frappe.db.get_value(CHECK, {"onec_ref": other})
				if name:
					frappe.delete_doc(CHECK, name, force=1, ignore_permissions=True)
		first_type, first_ref = group[0]
		number, day = headers.get(first_type, first_ref)
		onec_org = next((_ref(r.get("Организация")) for r in rows if _ref(r.get("Организация"))), None)
		if onec_org not in org_map:
			org_map[onec_org] = (frappe.db.sql("select docname from utp_map where onec_type='Справочник.Организации' "
				"and onec_ref=%s", onec_org) or [[None]])[0][0] if onec_org else None
		organization = org_map[onec_org]
		if not organization and targets:
			organization = frappe.db.get_value(targets[0][0], targets[0][1], "organization")
		day = day or (cstr(rows[0].get("Период"))[:10] if rows else None)
		titles = []
		for t, r in group:
			num, d = headers.get(t, r)
			titles.append(f"{t.split('.', 1)[-1]} {num}".strip())
		title = " + ".join(titles) + (f" від {day}" if day else "")
		category = save_check(first_type, first_ref, title, organization or None, day or None, rows, accounts, packet, orgs,
			targets=targets)
		stats[category or "без звірки"] += 1
		if commit_every and n % commit_every == 0:
			frappe.db.commit()
	return stats


class _MirrorRows:
	"""Проводки 1С документа з дзеркала (дзеркало читається один раз, коли вперше потрібне)."""

	def __init__(self, mirror):
		self.mirror, self.data = mirror, None

	def __call__(self, onec_type, ref):
		if self.data is None:
			self.data = _group(self.mirror.records(ACCOUNTING) or [])
		return self.data.get((onec_type, ref), [])


def _group(rows):
	out = collections.defaultdict(list)
	for r in rows:
		reg = r.get("Регистратор") or {}
		if _ref(reg):
			out[(reg["type"], reg["ref"])].append(r)
	return out


def check_packet(root, packet=None):
	"""Звірка проводок документів пакета (після їх завантаження): проводки 1С — з пакета (якщо обробка їх передала)."""
	path = os.path.join(root, "accounting", "Хозрасчетный.jsonl")
	if not os.path.exists(path):
		return collections.Counter()
	from beeone_app.migration.utp.sync import mirror_path

	by_registrar = _group(read_jsonl(path))
	folder = os.path.join(root, "documents")
	if os.path.isdir(folder):
		for file in os.listdir(folder):
			for r in read_jsonl(os.path.join(folder, file)):
				by_registrar.setdefault((r["_type"], r["Ссылка"]["ref"]), [])
	mirror = Package(mirror_path())
	return _check_rows(by_registrar, Accounts(mirror), _Headers(Package(root), mirror), ledger_organizations(), packet,
		rows_of=_MirrorRows(mirror))


def check_refs(refs):
	"""Звірка документів 1С [(вид, посилання)] (після «Застосувати») — проводки 1С з дзеркала (читається один раз)."""
	from beeone_app.migration.utp.sync import mirror_path

	wanted = {ref for _t, ref in refs}
	mirror = Package(mirror_path())
	found = collections.defaultdict(list)
	for r in mirror.records(ACCOUNTING) or []:
		ref = (r.get("Регистратор") or {}).get("ref")
		if ref in wanted:
			found[ref].append(r)
	return _check_rows({(t, ref): found.get(ref, []) for t, ref in refs}, Accounts(mirror), _Headers(mirror),
		ledger_organizations(), rows_of=_MirrorRows(mirror))


def check_all(date_from=None):
	"""Звірка проводок усіх документів, проводки яких є в дзеркалі (уся історія)."""
	from beeone_app.migration.utp.sync import mirror_path

	mirror = Package(mirror_path())
	rows = mirror.records(ACCOUNTING) or []
	if date_from:
		rows = (r for r in rows if cstr(r.get("Период"))[:10] >= cstr(date_from)[:10])
	grouped = _group(rows)
	stats = _check_rows(grouped, Accounts(mirror), _Headers(mirror), ledger_organizations(), commit_every=200,
		rows_of=lambda t, r: grouped.get((t, r), []))
	frappe.db.commit()
	print(json.dumps(stats, ensure_ascii=False))
	return dict(stats)


# ------------------------------------------------------------------------------------------- підсумки


def save_totals(root):
	"""Підсумки 1С пакета (totals/) — останні підсумки сайту (замінюють попередні)."""
	src = os.path.join(root, "totals")
	if not os.path.isdir(src):
		return False
	dst = totals_path()
	tmp = dst + ".tmp"
	shutil.rmtree(tmp, ignore_errors=True)
	shutil.copytree(src, tmp)
	with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as fh:
		json.dump({"received_at": str(now_datetime())}, fh)
	shutil.rmtree(dst, ignore_errors=True)
	os.replace(tmp, dst)
	return True


def totals_meta():
	try:
		with open(os.path.join(totals_path(), "meta.json"), encoding="utf-8") as fh:
			return json.load(fh)
	except (OSError, ValueError):
		return {}


def _totals(name, path=None):
	return list(read_jsonl(os.path.join(path or totals_path(), name + ".jsonl")) or [])


class Refs:
	"""Посилання 1С → записи BeeOne (utp_map) за видом довідника."""

	def __init__(self):
		self.data = {}

	def get(self, onec_type, v):
		ref = _ref(v)
		if not ref:
			return None
		if onec_type not in self.data:
			self.data[onec_type] = dict(frappe.db.sql("select onec_ref, docname from utp_map where onec_type = %s", onec_type))
		return self.data[onec_type].get(ref)


def _cumulate(turnovers):
	"""{(ключ, місяць): сума обороту} → {(ключ, місяць): залишок на кінець місяця} для всіх місяців від першого руху ключа."""
	months = sorted({m for _, m in turnovers})
	by_key = collections.defaultdict(dict)
	for (key, month), value in turnovers.items():
		by_key[key][month] = value
	out = {}
	for key, series in by_key.items():
		total, started = 0.0, False
		for month in months:
			if month in series:
				started = True
				total += series[month]
			if started:
				out[(key, month)] = round(total, 2)
	return out


def _compare(section, onec, beeone, describe, eps=EPS, note=None):
	"""Рядки звіту: ключі з обох сторін; `describe(key)` → (організація, місяць, об'єкт)."""
	rows = []
	for key in set(onec) | set(beeone):
		a, b = flt(onec.get(key)), flt(beeone.get(key))
		organization, month, obj = describe(key)
		rows.append({"section": section, "organization": organization, "month": month, "object": obj,
			"onec": round(a, 3), "beeone": round(b, 3), "difference": round(b - a, 3), "different": abs(b - a) >= eps,
			"note": note(key) if note else ""})
	return rows


def _label(doctype, name, field="title"):
	return (frappe.db.get_value(doctype, name, field) if name else None) or name or "—"


# документи закриття місяця: BeeOne і 1С закривають місяці в різний час (1С — до березня 2026, BeeOne — і пізніше),
# тож ОСВ звіряється без них
CLOSING_TYPES = ("Документ.ЗакрытиеМесяца", "Документ.ОпределениеФинансовыхРезультатов", "Документ.РасчетыПоНалогуНаПрибыль")
_MIRROR_LEDGER = {}


def _mirror_turnovers(accounts):
	"""Обороти 1С з дзеркала проводок: {(орг. 1С, місяць, рахунок BeeOne, Дт|Кт): сума} — усі і без закриття місяця."""
	from beeone_app.migration.utp.sync import mirror_path

	path = os.path.join(mirror_path(), "accounting", "Хозрасчетный.jsonl")
	stamp = os.path.getmtime(path) if os.path.exists(path) else None
	# not built yet or the mirror changed (no mirror: stamp None, which `.get` of an empty cache also returns)
	if "every" not in _MIRROR_LEDGER or _MIRROR_LEDGER["stamp"] != stamp:
		every, regular = collections.defaultdict(float), collections.defaultdict(float)
		for r in read_jsonl(path) or []:
			if r.get("Активность") is False:
				continue
			org, month = _ref(r.get("Организация")), _month(r.get("Период"))
			closing = (r.get("Регистратор") or {}).get("type") in CLOSING_TYPES
			for side, field in (("Дт", "СчетДт"), ("Кт", "СчетКт")):
				code = accounts.codes.get(_ref(r.get(field)))
				if not code:
					continue
				key = (org, month, code, side)
				every[key] += flt(r.get("Сумма"))
				if not closing:
					regular[key] += flt(r.get("Сумма"))
		_MIRROR_LEDGER.update(stamp=stamp, every=every, regular=regular)
	return _MIRROR_LEDGER["every"], _MIRROR_LEDGER["regular"]


def compare_ledger(path=None):
	"""ОСВ: обороти Дт / Кт по організації, місяцю й рахунку без проводок закриття місяця (1С — з дзеркала проводок).
	Підсумки 1С з обміну перевіряють, що дзеркало повне: їхні обороти (з закриттям) мають збігатися з дзеркалом."""
	from beeone_app.migration.utp.sync import mirror_path

	refs = Refs()
	orgs = ledger_organizations()
	accounts = Accounts(Package(mirror_path()))
	every, regular = _mirror_turnovers(accounts)

	def to_beeone(source):
		out = collections.defaultdict(float)
		for (org, month, code, side), value in source.items():
			org = refs.get("Справочник.Организации", {"ref": org})
			if org in orgs:
				out[(org, month, accounts.code(code) or code, side)] += value
		return out

	onec = {k: round(v, 2) for k, v in to_beeone(regular).items()}
	rows = []
	totals = collections.defaultdict(float)
	for r in _totals("ledger", path):
		org = refs.get("Справочник.Организации", r.get("Организация"))
		if org in orgs:
			code = accounts.code(r.get("Счет")) or cstr(r.get("Счет"))
			totals[(org, _month(r.get("Период")), code, "Дт")] += flt(r.get("Дт"))
			totals[(org, _month(r.get("Период")), code, "Кт")] += flt(r.get("Кт"))
	if totals:
		mirror = to_beeone(every)
		rows += _compare("ledger", totals, {k: v for k, v in mirror.items() if k[1] >= min(m for _, m, _, _ in totals)},
			lambda k: (k[0], k[1], f"дзеркало проводок 1С: рахунок {k[2]}, оборот {k[3]}"),
			note=lambda k: "проводки 1С в дзеркалі не збігаються з підсумком 1С: обмін передав не всі документи")
	if not onec:
		return rows
	closing_ops = {dn for (dn,) in frappe.db.sql("select docname from utp_map where doctype = 'Ledger Operation' and ("
		+ " or ".join(["onec_type = %s"] * len(CLOSING_TYPES)) + ")", [t + ":ledger" for t in CLOSING_TYPES])}
	beeone = collections.defaultdict(float)
	for org, month, dr, cr, rtype, registrar, amount in frappe.db.sql(
		'''select organization, to_char(posting_date, 'YYYY-MM'), account_dr, account_cr, registrar_type, registrar, sum(amount)
		from "tabLedger Entry" where registrar_type != 'Ledger Period Closing' group by 1, 2, 3, 4, 5, 6'''):
		if org not in orgs or (rtype == "Ledger Operation" and registrar in closing_ops):
			continue
		if dr:
			beeone[(org, month, dr, "Дт")] += flt(amount)
		if cr:
			beeone[(org, month, cr, "Кт")] += flt(amount)
	first = min(m for _, m, _, _ in onec)
	beeone = {k: v for k, v in beeone.items() if k[1] >= first}
	return rows + _compare("ledger", onec, beeone, lambda k: (k[0], k[1], f"рахунок {k[2]}, оборот {k[3]}"),
		note=lambda k: "без закриття місяця")


def compare_stock(path=None):
	refs = Refs()
	rows = []
	# залишок по складу на кінець місяця: кількість і вартість (1С — обороти, сума всіх організацій BeeOne)
	for name, field, unit in (("stock_months", "qty", "кількість"), ("stock_cost_months", "amount", "вартість")):
		turn = collections.defaultdict(float)
		for r in _totals(name, path):
			wh = refs.get("Справочник.Склады", r.get("Склад")) or f"1С {_ref(r.get('Склад'))}"
			turn[(wh, _month(r.get("Период")))] += flt(r.get("Приход")) - flt(r.get("Расход"))
		if not turn:
			continue
		onec = _cumulate(turn)
		bturn = collections.defaultdict(float)
		for wh, month, value in frappe.db.sql(
			f'''select warehouse, to_char(posting_date, 'YYYY-MM'), sum("{field}") from "tabStock" group by 1, 2'''):
			bturn[(wh, month)] += flt(value)
		beeone = {k: v for k, v in _cumulate(bturn).items() if k[1] >= min(m for _, m in onec)}
		rows += _compare("stock", onec, beeone, lambda k, unit=unit: (None, k[1], f"{_label('Business Unit', k[0])}: {unit}"),
			eps=QTY_EPS if field == "qty" else EPS)
	# поточний залишок по складу й номенклатурі
	qty, cost = {}, {}
	for r in _totals("stock_now", path):
		key = (refs.get("Справочник.Склады", r.get("Склад")), refs.get("Справочник.Номенклатура", r.get("Номенклатура")))
		qty[key] = qty.get(key, 0) + flt(r.get("Количество"))
	for r in _totals("stock_cost_now", path):
		key = (refs.get("Справочник.Склады", r.get("Склад")), refs.get("Справочник.Номенклатура", r.get("Номенклатура")))
		cost[key] = cost.get(key, 0) + flt(r.get("Стоимость"))
	if qty or cost:
		bqty, bcost = {}, {}
		for wh, item, q, a in frappe.db.sql('select warehouse, item, sum(qty), sum(amount) from "tabStock" group by 1, 2'):
			bqty[(wh, item)], bcost[(wh, item)] = flt(q), flt(a)
		describe = lambda unit: (lambda k: (None, "зараз", f"{_label('Business Unit', k[0])} / {_label('Item', k[1], 'item_name')}: {unit}"))
		rows += _compare("stock", qty, bqty, describe("кількість"), eps=QTY_EPS)
		rows += _compare("stock", cost, bcost, describe("вартість"))
	return rows


def _org_month_section(section, name, beeone_sql, path=None, value=("Приход", "Расход")):
	refs = Refs()
	turn = collections.defaultdict(float)
	for r in _totals(name, path):
		org = refs.get("Справочник.Организации", r.get("Организация"))
		turn[(org, _month(r.get("Период")))] += flt(r.get(value[0])) - flt(r.get(value[1]))
	if not turn:
		return []
	onec = _cumulate(turn)
	bturn = collections.defaultdict(float)
	for org, month, amount in frappe.db.sql(beeone_sql):
		bturn[(org, month)] += flt(amount)
	beeone = {k: v for k, v in _cumulate(bturn).items() if k[1] >= min(m for _, m in onec)}
	return _compare(section, onec, beeone, lambda k: (k[0], k[1], "залишок на кінець місяця"))


OWED_BY_CUSTOMER = "case when settlement_type = 'advance' then -amount else amount end"
OWED_BY_SUPPLIER = "case when settlement_type = 'advance' then amount else -amount end"


def compare_settlements(path=None):
	refs = Refs()
	# 1С: плюс — борг контрагента нам. BeeOne веде «борг» і «аванс» окремо, обидва з плюсом: покупець винен борг мінус
	# аванс, постачальник винен аванс мінус борг
	sql = f'''select organization, m, sum(v) from (
		select organization, to_char(posting_date, 'YYYY-MM') m, {OWED_BY_CUSTOMER} v from "tabCustomer Settlements"
		union all select organization, to_char(posting_date, 'YYYY-MM'), {OWED_BY_SUPPLIER} from "tabSupplier Settlements") t
		group by 1, 2'''
	rows = _org_month_section("settlements", "settlements_months", sql, path)
	onec = collections.defaultdict(float)
	for r in _totals("settlements_now", path):
		key = (refs.get("Справочник.Организации", r.get("Организация")), refs.get("Справочник.Контрагенты", r.get("Контрагент"))
			or f"1С {_ref(r.get('Контрагент'))}")
		onec[key] += flt(r.get("Сумма"))
	if onec:
		beeone = collections.defaultdict(float)
		for org, cp, amount in frappe.db.sql(f'''select organization, counterparty, sum(v) from (
			select organization, counterparty, {OWED_BY_CUSTOMER} v from "tabCustomer Settlements"
			union all select organization, counterparty, {OWED_BY_SUPPLIER} from "tabSupplier Settlements") t group by 1, 2'''):
			beeone[(org, cp)] += flt(amount)
		rows += _compare("settlements", onec, beeone,
			lambda k: (k[0], "зараз", _label("Counterparty", k[1], "counterparty_name")))
	return rows


def compare_money(path=None):
	refs = Refs()
	turn = collections.defaultdict(float)
	for r in _totals("money_months", path):
		org = refs.get("Справочник.Организации", r.get("Организация"))
		account = refs.get((r.get("Счет") or {}).get("type") or "", r.get("Счет")) or f"1С {_ref(r.get('Счет'))}"
		turn[((org, account), _month(r.get("Период")))] += flt(r.get("Приход")) - flt(r.get("Расход"))
	if not turn:
		return []
	onec = _cumulate(turn)
	bturn = collections.defaultdict(float)
	for org, account, month, amount in frappe.db.sql(
		'''select organization, cash_account, to_char(posting_date, 'YYYY-MM'), sum(amount) from "tabCash Balance" group by 1, 2, 3'''):
		bturn[((org, account), month)] += flt(amount)
	beeone = {k: v for k, v in _cumulate(bturn).items() if k[1] >= min(m for _, m in onec)}

	def describe(k):
		(org, account), month = k
		title = frappe.db.get_value("Bank Account", account, "title") or frappe.db.get_value("Cash Box", account, "title") or account
		return org, month, title

	return _compare("money", onec, beeone, describe)


def compare_payroll(path=None):
	refs = Refs()
	rows = _org_month_section("payroll", "payroll_months",
		'''select organization, to_char(posting_date, 'YYYY-MM'), sum(amount) from "tabPayroll Settlements" group by 1, 2''', path)
	onec = collections.defaultdict(float)
	for r in _totals("payroll_now", path):
		key = (refs.get("Справочник.Организации", r.get("Организация")),
			refs.get("Справочник.СотрудникиОрганизаций", r.get("Сотрудник")) or f"1С {_ref(r.get('Сотрудник'))}")
		onec[key] += flt(r.get("Сумма"))
	if onec:
		beeone = collections.defaultdict(float)
		for org, emp, amount in frappe.db.sql(
			'select organization, employee, sum(amount) from "tabPayroll Settlements" group by 1, 2'):
			beeone[(org, emp)] += flt(amount)
		rows += _compare("payroll", onec, beeone, lambda k: (k[0], "зараз", _label("Employee", k[1], "title")))
	return rows


def document_rows(organization=None, month_from=None):
	filters = {"category": ["!=", parity.EQUAL]}
	if organization:
		filters["organization"] = organization
	if month_from:
		filters["posting_date"] = [">=", f"{month_from[:7]}-01"]
	out = []
	for c in frappe.get_all(CHECK, filters=filters, fields=["name", "category", "onec_title", "organization", "posting_date",
			"onec_total", "beeone_total", "difference", "beeone_documents"], order_by="posting_date, onec_title", limit_page_length=0):
		out.append({"section": "documents", "organization": c.organization, "month": cstr(c.posting_date)[:7],
			"object": c.onec_title, "onec": c.onec_total, "beeone": c.beeone_total,
			"difference": round(flt(c.beeone_total) - flt(c.onec_total), 2), "different": True,
			"note": f"{c.category}. {(c.difference or '').replace(chr(10), '; ')}"[:500] + (
				f" BeeOne: {c.beeone_documents.replace(chr(10), ', ')}" if c.beeone_documents else ""), "check": c.name})
	return out


COMPARERS = {"ledger": compare_ledger, "stock": compare_stock, "settlements": compare_settlements, "money": compare_money,
	"payroll": compare_payroll}


def rows(sections=None, organization=None, month_from=None, only_differences=True):
	out = []
	for section in sections or SECTIONS:
		found = document_rows(organization, month_from) if section == "documents" else COMPARERS[section]()
		for r in found:
			if only_differences and not r["different"]:
				continue
			if organization and r["organization"] and r["organization"] != organization:
				continue
			if month_from and r["month"] not in ("зараз",) and r["month"] and r["month"] < month_from[:7]:
				continue
			out.append(r)
	order = list(SECTIONS)
	out.sort(key=lambda r: (order.index(r["section"]), r["organization"] or "", r["month"] or "", cstr(r["object"])))
	return out
