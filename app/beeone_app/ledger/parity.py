"""Паритет проводок з 1С (docs/бухоблік/паритет-проводок-1С.md): проводки, які HiveFirm робить при проведенні
перенесеного з 1С документа, проти проводок 1С цього документа.

Рішення користувача 2026-12-03: HiveFirm повинна робити проводки, ідентичні 1С, по всіх документах. Перенесені
документи несуть проводки 1С (Ledger Entry з реєстратором — документом), тож мірило — `engine.ledger_entries(doc)`
(з субрахунками, як їх ставить запис проводок — `subaccounts.resolve_entry`) проти цих проводок. Лише читання: транзакція відкочується.

	bench --site <site> execute beeone_app.ledger.parity.run --kwargs "{'doctypes': 'Bank Payment', 'date_from': '2026-11-01'}"

Результат — `private/files/parity/parity-<час>.json` і `.xlsx` сайту (шляхи повертає `run`).
"""

import collections
import json
import os
import time

import frappe
from frappe.utils import now_datetime

# категорії результату документа (у порядку звіту)
EQUAL = "збігається"
SUBACCOUNT = "лише субрахунки"
ACCOUNTS = "ті самі суми, інші рахунки"
AMOUNTS = "різні суми"
NO_HF = "HiveFirm не робить проводок"
NO_1C = "у 1С немає проводок"
ERROR = "помилка розрахунку"
NOT_LEDGER = "не відображається в бухобліку"
CATEGORIES = (EQUAL, SUBACCOUNT, ACCOUNTS, AMOUNTS, NO_HF, NO_1C, ERROR)
# документи, проводки яких не робить проведення документа (закриття, бухоперації) — звіряються окремо
SKIP = ("Ledger Operation", "Ledger Period Closing")


def aggregate(entries):
	"""{(рахунок Дт, рахунок Кт): сума} проводок, округлено до копійки; нульові пари відкидаються."""
	out = collections.Counter()
	for row in entries:
		out[(str(row.get("account_dr") or ""), str(row.get("account_cr") or ""))] += float(row.get("amount") or 0)
	return {k: round(v, 2) for k, v in out.items() if round(v, 2)}


def _prefix(a, b):
	return a.startswith(b) or b.startswith(a)


def only_subaccounts(hf, onec):
	"""Ті самі суми, рахунки різняться лише рівнем субрахунку (643 ↔ 6432)."""
	if sorted(hf.values()) != sorted(onec.values()):
		return False
	left = sorted(hf.items(), key=lambda x: (x[1], x[0]))
	right = sorted(onec.items(), key=lambda x: (x[1], x[0]))
	return all(_prefix(a[0], b[0]) and _prefix(a[1], b[1]) for (a, _), (b, _) in zip(left, right))


def classify(hf, onec):
	"""Категорія документа за агрегованими проводками HiveFirm і 1С."""
	if hf == onec:
		return EQUAL
	if not hf:
		return NO_HF
	if not onec:
		return NO_1C
	if only_subaccounts(hf, onec):
		return SUBACCOUNT
	if sorted(hf.values()) == sorted(onec.values()):
		return ACCOUNTS
	return AMOUNTS


def differences(hf, onec):
	"""[(«HF» | «1С», «Дт/Кт», сума)] — пари, яких бракує або забагато з одного боку."""
	out = []
	for key in sorted(set(hf) | set(onec)):
		d = round(hf.get(key, 0) - onec.get(key, 0), 2)
		if d:
			out.append(("HF" if d > 0 else "1С", f"{key[0]}/{key[1]}", abs(d)))
	return out


def _documents(doctypes=None, date_from=None, date_to=None, organization=None):
	"""(doctype, name, posting_date) проведених документів, перенесених з 1С (utp_map)."""
	wanted = set(doctypes) if doctypes else None
	for (doctype,) in frappe.db.sql("select distinct doctype from utp_map order by doctype"):
		if doctype in SKIP or (wanted and doctype not in wanted) or not frappe.db.table_exists(doctype):
			continue
		meta = frappe.get_meta(doctype)
		if not meta.is_submittable:
			continue
		conditions, values = ["d.docstatus = 1"], {"doctype": doctype}
		if meta.has_field("posting_date"):
			if date_from:
				conditions.append("d.posting_date >= %(date_from)s")
				values["date_from"] = date_from
			if date_to:
				conditions.append("d.posting_date <= %(date_to)s")
				values["date_to"] = date_to
		if organization and meta.has_field("organization"):
			conditions.append("d.organization = %(organization)s")
			values["organization"] = organization
		day = "d.posting_date" if meta.has_field("posting_date") else "null"
		rows = frappe.db.sql(
			f"""select distinct d.name, {day} from `tab{doctype}` d join utp_map m on m.doctype = %(doctype)s and m.docname = d.name
			where {" and ".join(conditions)} order by 2, 1""",
			values,
		)
		for name, day_value in rows:
			yield doctype, name, day_value


class _management_movements:
	"""Документ без управлінського обліку: при проведенні рухи управлінських регістрів пишуться, проводки формуються з них, і
	рухи видаляються (core/document.py). Звірка читає записані регістри — для такого документа рухи рахуються як при
	проведенні (T-2723)."""

	def __init__(self, doc):
		self.doc, self.patch = doc, None

	def __enter__(self):
		from frappe.beeone.registers.record_set import RecordSet

		from beeone_app.core.document import reflects_in_management

		if not hasattr(self.doc, "_collect_movements") or reflects_in_management(self.doc):
			return self
		movements = self.doc._collect_movements()
		original, doc = RecordSet.read, self.doc

		def read(record_set, *args, **kwargs):
			if (record_set.recorder_type, record_set.recorder) == (doc.doctype, doc.name) and record_set.reg.name in movements:
				return [frappe._dict(row) for row in movements[record_set.reg.name]]
			return original(record_set, *args, **kwargs)

		from unittest import mock

		self.patch = mock.patch.object(RecordSet, "read", read)
		self.patch.start()
		return self

	def __exit__(self, *exc):
		if self.patch:
			self.patch.stop()


def check_document(doctype, name):
	"""(категорія, проводки HiveFirm, проводки 1С, повідомлення) одного документа; нічого не записує."""
	from beeone_app.ledger.postings import engine
	from beeone_app.ledger.subaccounts import resolve_entry

	doc = frappe.get_doc(doctype, name)
	if doc.meta.has_field("reflect_in_ledger") and not doc.get("reflect_in_ledger"):
		return NOT_LEDGER, {}, {}, None
	try:
		# as written: entry_writer puts a group (641, 643, 644, 372, …) on its subaccount (T-2557)
		with _management_movements(doc):
			hf = aggregate([resolve_entry(e) for e in engine.ledger_entries(doc)])
	except Exception as e:
		frappe.local.message_log = []
		return ERROR, {}, {}, f"{type(e).__name__}: {e}"[:300]
	onec = aggregate(frappe.get_all("Ledger Entry", filters={"registrar_type": doctype, "registrar": name},
		fields=["account_dr", "account_cr", "amount"]))
	return classify(hf, onec), hf, onec, None


def run(doctypes=None, date_from=None, date_to=None, organization=None, limit=None, xlsx=True):
	"""Звірка всіх (або відібраних) перенесених документів; повертає підсумок і шляхи JSON / xlsx (у JSON — і всі
	документи, і пари рахунків за видами). Лише читання."""
	if isinstance(doctypes, str):
		doctypes = [d.strip() for d in doctypes.split(",") if d.strip()]
	limit = int(limit) if limit else None
	t0 = time.time()
	summary, rows = {}, []
	try:
		for n, (doctype, name, day) in enumerate(_documents(doctypes, date_from, date_to, organization)):
			if limit and n >= limit:
				break
			st = summary.setdefault(doctype, {"docs": 0, "categories": collections.Counter(), "pairs": collections.Counter(),
				"pairs_sum": collections.Counter(), "examples": {}})
			st["docs"] += 1
			category, hf, onec, message = check_document(doctype, name)
			st["categories"][category] += 1
			if category == NOT_LEDGER:
				continue
			for side, pair, amount in differences(hf, onec):
				st["pairs"][f"{side} {pair}"] += 1
				st["pairs_sum"][f"{side} {pair}"] += amount
			if category != EQUAL:
				st["examples"].setdefault(category, name)
			rows.append({"doctype": doctype, "name": name, "date": str(day or ""), "category": category,
				"hf_total": round(sum(hf.values()), 2), "onec_total": round(sum(onec.values()), 2),
				"hf": _text(hf), "onec": _text(onec), "message": message})
	finally:
		frappe.db.rollback()
	result = {
		"created_at": str(now_datetime()), "seconds": round(time.time() - t0), "filters": {"doctypes": doctypes,
			"date_from": date_from, "date_to": date_to, "organization": organization, "limit": limit},
		"totals": _totals(summary),
		"doctypes": {dt: {"docs": st["docs"], "categories": dict(st["categories"]),
			"pairs": [{"side": k.split(" ", 1)[0], "pair": k.split(" ", 1)[1], "docs": v, "amount": round(st["pairs_sum"][k], 2)}
				for k, v in st["pairs"].most_common()], "examples": st["examples"]} for dt, st in sorted(summary.items())},
	}
	folder = frappe.get_site_path("private", "files", "parity")
	os.makedirs(folder, exist_ok=True)
	stamp = now_datetime().strftime("%Y%m%d-%H%M%S")
	path = os.path.join(folder, f"parity-{stamp}.json")
	with open(path, "w", encoding="utf-8") as fh:
		json.dump({**result, "documents": rows}, fh, ensure_ascii=False, indent=1)
	result["json"] = path
	if xlsx:
		result["xlsx"] = write_xlsx(result, rows, path[:-5] + ".xlsx")
	return {"totals": result["totals"], "json": path, "xlsx": result.get("xlsx")}


def _text(entries):
	return "; ".join(f"{dr}/{cr} {amount:.2f}" for (dr, cr), amount in sorted(entries.items()))


def _totals(summary):
	out = collections.Counter()
	for st in summary.values():
		out.update(st["categories"])
	ledger = sum(v for k, v in out.items() if k != NOT_LEDGER)
	return {"documents": sum(st["docs"] for st in summary.values()), "in_ledger": ledger, **dict(out),
		"equal_percent": round(100 * out[EQUAL] / ledger, 1) if ledger else None}


def write_xlsx(result, rows, path):
	"""Аркуші «Підсумок», «Пари рахунків», «Документи»."""
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Font, PatternFill
	from openpyxl.utils import get_column_letter

	head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")

	def head(ws, columns, widths):
		ws.append(columns)
		for i, width in enumerate(widths, 1):
			cell = ws.cell(row=ws.max_row, column=i)
			cell.font, cell.fill = head_font, head_fill
			cell.alignment = Alignment(wrap_text=True, vertical="center")
			ws.column_dimensions[get_column_letter(i)].width = width
		ws.freeze_panes = ws.cell(row=ws.max_row + 1, column=1)

	wb = Workbook()
	ws = wb.active
	ws.title = "Підсумок"
	ws.append([f"Паритет проводок HiveFirm з 1С, {result['created_at'][:16]}"])
	ws["A1"].font = Font(bold=True, size=13)
	ws.append([])
	head(ws, ["Вид документа", "Документів", NOT_LEDGER, "У бухобліку", *CATEGORIES, "% збігу"],
		[28, 11, 14, 11, 11, 12, 14, 11, 14, 12, 10, 9])
	for doctype, st in result["doctypes"].items():
		c = st["categories"]
		ledger = st["docs"] - c.get(NOT_LEDGER, 0)
		ws.append([_(doctype), st["docs"], c.get(NOT_LEDGER, 0), ledger, *[c.get(k, 0) for k in CATEGORIES],
			round(100 * c.get(EQUAL, 0) / ledger, 1) if ledger else None])
	t = result["totals"]
	ws.append(["Разом", t["documents"], t.get(NOT_LEDGER, 0), t["in_ledger"], *[t.get(k, 0) for k in CATEGORIES], t["equal_percent"]])
	for cell in ws[ws.max_row]:
		cell.font = Font(bold=True)

	ws = wb.create_sheet("Пари рахунків")
	head(ws, ["Вид документа", "Є лише в", "Дт/Кт", "Документів", "Сума, грн"], [28, 12, 14, 12, 18])
	for doctype, st in result["doctypes"].items():
		for p in st["pairs"]:
			ws.append([_(doctype), "HiveFirm" if p["side"] == "HF" else "1С", p["pair"], p["docs"], p["amount"]])
			ws.cell(row=ws.max_row, column=5).number_format = "#,##0.00"

	ws = wb.create_sheet("Документи")
	head(ws, ["Вид документа", "Документ", "Дата", "Результат", "Сума HiveFirm", "Сума 1С", "Проводки HiveFirm", "Проводки 1С", "Помилка"],
		[26, 18, 11, 24, 14, 14, 60, 60, 40])
	for r in rows:
		ws.append([_(r["doctype"]), r["name"], r["date"], r["category"], r["hf_total"], r["onec_total"], r["hf"], r["onec"], r["message"]])
		ws.cell(row=ws.max_row, column=5).number_format = ws.cell(row=ws.max_row, column=6).number_format = "#,##0.00"
	ws.auto_filter.ref = f"A1:I{ws.max_row}"
	wb.save(path)
	return path


def _(doctype):
	return frappe._(doctype)
