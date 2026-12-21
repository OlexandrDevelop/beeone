"""Обмін з 1С: періодичне перенесення змін з 1С УТП в BeeOne (docs/інтеграції/обмін-з-1С.md).

Обробка 1С `ВыгрузкаДанныхДляBeeOne` у режимі «Зміни» надсилає пакет (zip) змінених, нових і видалених об'єктів.
`receive` приймає його за ключем, `process_queue` у фоновій черзі завантажує пакети по одному тими самими маперами,
що й одноразове перенесення: пакет накладається на дзеркало (повну копію потрібних даних 1С на сервері), бо мапери
шукають незмінені довідники й документи-підстави; після завантаження пакет вливається в дзеркало.

Правила: створене в BeeOne не змінюється; запис, змінений у BeeOne після останнього перенесення (`modified` >
`utp_map.synced_modified`), і документ закритого періоду не перезаписуються — зміна стає питанням (OneC Sync Issue),
яке на сторінці «Обмін з 1С» застосовують або пропускають. Об'єкт з тією самою версією 1С (`ВерсияДанных`) пропускається.
"""

import hmac
import io
import re
import json
import os
import secrets
import shutil
import tempfile
import time as _time
import zipfile
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, get_first_day, getdate, now_datetime

from beeone_app.migration.utp.package import FOLDERS, Package, read_jsonl

HANDLER = "onec_sync"
RULE = "Exchange Rule"
PACKET = "OneC Sync Packet"
ISSUE = "OneC Sync Issue"
LOCK = "onec-sync"
MAX_SIZE = 200 * 1024 * 1024
FORMAT = "beeone-1c-dump"
# пакети обробки 1С до перейменування продукту (T-2726) приймаються так само
FORMATS = (FORMAT, "hivefirm-1c-dump")
SECRET = "api_key"
ROLES = ("Адміністратор", "Керівник", "Бухгалтер-обліковець")
ADMIN_ROLES = ("Адміністратор",)

# папки об'єктів з посиланням (записи пакета в них — нові й змінені об'єкти)
REF_FOLDERS = ("catalogs", "charts", "accounts", "calc_types", "documents")
# регістри відомостей, які обробка в режимі «Зміни» вивантажує повністю (на них спираються завантажувачі довідників)
FULL_REGISTERS = (
	"КонтактнаяИнформация", "КодыОрганизации", "СтатусыПлательщиковЕдиногоНалога", "ФИОФизЛиц", "РаботникиОрганизаций",
	"ПервоначальныеСведенияОС", "ПараметрыАмортизацииОС",
)
# регістри накопичення, які обробка вивантажує за реєстраторами змінених документів
REGISTRAR_REGISTERS = (
	"ВзаиморасчетыСКонтрагентами", "ВзаиморасчетыСРаботникамиОрганизаций", "ВзаиморасчетыПоНДФЛ", "ВзаиморасчетыПоВзносамВФонды",
	"ПартииТоваровНаСкладах",
)
# позначка видалення довідника BeeOne (як catalogs.deletion_marks)
CATALOG_MARKS = {
	"Counterparty": "deletion_mark", "Counterparty Contract": "deletion_mark", "Bank Account": "deletion_mark",
	"Cash Box": "deletion_mark", "Business Unit": "deletion_mark", "Item": "disabled", "Item UOM": "disabled",
	"Cash Flow Item": "deletion_mark", "Income Expense Item": "deletion_mark", "Contact Person": "deletion_mark",
	"Price Type": "disabled", "Counterparty Price Type": "disabled", "Bank": "deletion_mark",
	"Vehicle": "deletion_mark", "Driver": "deletion_mark",
}
STAT_FIELDS = (
	"catalogs_created", "catalogs_updated", "documents_created", "documents_updated", "documents_unposted",
	"documents_deleted", "skipped", "issues", "errors", "objects",
)
TOLERANCE = timedelta(seconds=1)


# ---------------------------------------------------------------------------------------------------------- paths


def mirror_path():
	return frappe.get_site_path("private", "onec-mirror")


def inbox_path():
	path = frappe.get_site_path("private", "onec-inbox")
	os.makedirs(path, exist_ok=True)
	return path


def sent_state_path():
	"""Стан обміну (тип, guid, версія 1С): що BeeOne вже отримав. Обробка 1С бере його за адресою `sent_state`."""
	return frappe.get_site_path("private", "onec-sent-state.tsv")


def _loaders():
	"""Завантажувачі довідників, що працюють за записами (each) і тому годяться для пакета змін."""
	from beeone_app.migration.utp import catalogs, doc_payroll

	return [
		catalogs.banks, catalogs.organizations, catalogs.business_units, catalogs.counterparties, catalogs.bank_accounts,
		catalogs.cash_boxes, catalogs.price_types, catalogs.counterparty_price_types, catalogs.contracts,
		catalogs.contact_persons, catalogs.uoms, catalogs.item_categories, catalogs.customs_codes, catalogs.items,
		catalogs.item_uoms, catalogs.item_units, catalogs.cash_flow_items, catalogs.income_expense_items, catalogs.drivers, catalogs.vehicles,
		doc_payroll.individuals, doc_payroll.positions, doc_payroll.employees, doc_payroll.fixed_assets,
	]


# ---------------------------------------------------------------------------------------------------------- utp_map state


def ensure_columns():
	from beeone_app.migration.utp.mapping import TABLE, ensure_table

	ensure_table()
	frappe.db.sql(f"alter table {TABLE} add column if not exists synced_modified timestamp(6)")
	frappe.db.sql(f"alter table {TABLE} add column if not exists onec_version varchar(80)")


def _state(onec_type, onec_ref):
	rows = frappe.db.sql(
		"select doctype, docname, synced_modified, onec_version from utp_map where onec_type=%s and onec_ref=%s",
		(onec_type, onec_ref), as_dict=True,
	)
	return rows[0] if rows else None


def _remember(onec_type, onec_ref, doctype, docname, version):
	modified = frappe.db.get_value(doctype, docname, "modified")
	frappe.db.sql(
		"update utp_map set synced_modified=%s, onec_version=coalesce(%s, onec_version) where onec_type=%s and onec_ref=%s",
		(modified, version, onec_type, onec_ref),
	)


def baseline():
	"""Момент синхронізації всіх уже перенесених записів = їхній поточний `modified`; версії 1С — з дзеркала."""
	ensure_columns()
	for (doctype,) in frappe.db.sql("select distinct doctype from utp_map"):
		if not frappe.db.table_exists(doctype):
			continue
		frappe.db.sql(
			f"""update utp_map m set synced_modified = t.modified from `tab{doctype}` t
			where m.doctype = %s and t.name = m.docname and m.synced_modified is null""",
			(doctype,),
		)
	pkg = Package(mirror_path())
	frappe.db.sql("create temporary table if not exists onec_versions (onec_type varchar(200), onec_ref varchar(80), version varchar(80))")
	frappe.db.sql("truncate onec_versions")
	rows = []
	for folder in REF_FOLDERS:
		path = os.path.join(mirror_path(), folder)
		if not os.path.isdir(path):
			continue
		kind = next(k for k, v in FOLDERS.items() if v == folder)
		for file in sorted(os.listdir(path)):
			if not file.endswith(".jsonl"):
				continue
			for r in pkg.records(f"{kind}.{file[:-6]}"):
				if r.get("ВерсияДанных"):
					rows.append((r["_type"], r["Ссылка"]["ref"], r["ВерсияДанных"]))
				if len(rows) >= 2000:
					_versions(rows)
					rows = []
	_versions(rows)
	# guid 1С — перші 36 символів onec_ref (документ 1С може дати кілька записів BeeOne із суфіксом)
	frappe.db.sql(
		"""update utp_map m set onec_version = v.version from onec_versions v
		where m.onec_type = v.onec_type and left(m.onec_ref, 36) = v.onec_ref and m.onec_version is null"""
	)
	frappe.db.sql("drop table if exists onec_versions")
	frappe.db.commit()


def _versions(rows):
	if rows:
		frappe.db.sql(
			"insert into onec_versions (onec_type, onec_ref, version) values {}".format(", ".join(["(%s, %s, %s)"] * len(rows))),
			[x for row in rows for x in row],
		)


# ---------------------------------------------------------------------------------------------------------- the mirror


def init_mirror(path="/home/frappe/utp-dump"):
	"""Дзеркало з повного вивантаження 1С (один раз при підключенні обміну) і момент синхронізації записів."""
	target = mirror_path()
	os.makedirs(target, exist_ok=True)
	for folder in REF_FOLDERS:
		src = os.path.join(path, folder)
		if os.path.isdir(src):
			shutil.copytree(src, os.path.join(target, folder), dirs_exist_ok=True)
	for folder, names in (("info", FULL_REGISTERS), ("accumulation", REGISTRAR_REGISTERS)):
		os.makedirs(os.path.join(target, folder), exist_ok=True)
		for name in names:
			src = os.path.join(path, folder, name + ".jsonl")
			if os.path.exists(src):
				shutil.copy2(src, os.path.join(target, folder, name + ".jsonl"))
	for file in ("constants.jsonl", "manifest.json"):
		if os.path.exists(os.path.join(path, file)):
			shutil.copy2(os.path.join(path, file), os.path.join(target, file))
	_write_meta({"created_from": path, "created_at": str(now_datetime()), "packets": 0})
	baseline()
	return target


def add_registers(path="/home/frappe/utp-dump"):
	"""Файли регістрів, яких бракує дзеркалу (перелік регістрів обміну розширено), — з повного вивантаження."""
	added = []
	for folder, names in (("info", FULL_REGISTERS), ("accumulation", REGISTRAR_REGISTERS)):
		os.makedirs(os.path.join(mirror_path(), folder), exist_ok=True)
		for name in names:
			target = os.path.join(mirror_path(), folder, name + ".jsonl")
			src = os.path.join(path, folder, name + ".jsonl")
			if not os.path.exists(target) and os.path.exists(src):
				shutil.copy2(src, target)
				added.append(f"{folder}/{name}")
	return added


def _meta():
	try:
		with open(os.path.join(mirror_path(), "mirror.json"), encoding="utf-8") as fh:
			return json.load(fh)
	except (OSError, ValueError):
		return {}


def _write_meta(values):
	data = {**_meta(), **values}
	with open(os.path.join(mirror_path(), "mirror.json"), "w", encoding="utf-8") as fh:
		json.dump(data, fh, ensure_ascii=False)


def content_digest(r):
	"""Відбиток змісту запису 1С без службової версії: 1С змінює `ВерсияДанных` і без зміни даних (перепроведення,
	відновлення бази з копії) — така «зміна» нічого не змінює."""
	import hashlib

	body = {k: v for k, v in r.items() if k != "ВерсияДанных"}
	return hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


class OverlayPackage(Package):
	"""Пакет змін поверх дзеркала: записи пакета замінюють записи дзеркала з тим самим посиланням, видалені зникають,
	регістри відомостей пакета замінюють свої файли, рухи регістрів накопичення — рухи своїх реєстраторів."""

	def __init__(self, mirror, delta, changes):
		super().__init__(mirror)
		self.delta = delta
		self.deleted = {t: set(refs) for t, refs in (changes.get("deleted") or {}).items()}
		self.registrars = set()
		folder = os.path.join(delta, "documents")
		if os.path.isdir(folder):
			for file in os.listdir(folder):
				for r in read_jsonl(os.path.join(folder, file)):
					self.registrars.add(r["Ссылка"]["ref"])
		# видалений у 1С документ: його рухи зникають разом із ним
		for onec_type, refs in self.deleted.items():
			if onec_type.startswith("Документ."):
				self.registrars |= set(refs)

	def mirror_digest(self, full_name, ref):
		"""Відбиток запису дзеркала (до цього пакета) або None, якщо його там немає."""
		cache = self.__dict__.setdefault("_digests", {})
		if full_name not in cache:
			cache[full_name] = {r["Ссылка"]["ref"]: content_digest(r) for r in Package.records(self, full_name)} \
				if os.path.exists(self.file(full_name)) else {}
		return cache[full_name].get(ref)

	def delta_file(self, full_name):
		kind, name = full_name.split(".", 1)
		return os.path.join(self.delta, FOLDERS[kind], name + ".jsonl")

	def records(self, full_name):
		kind = full_name.split(".", 1)[0]
		delta = self.delta_file(full_name)
		has_delta = os.path.exists(delta)
		if kind == "РегистрСведений" and has_delta:
			yield from read_jsonl(delta)
			return
		if kind == "РегистрБухгалтерии":
			# T-2736: проводки 1С документів пакета замінюють їхні проводки в дзеркалі; пакет без проводок (обробка
			# до звірки з 1С) дзеркала не змінює
			if not has_delta:
				yield from read_jsonl(self.file(full_name))
				return
			for r in read_jsonl(self.file(full_name)):
				if (r.get("Регистратор") or {}).get("ref") not in self.registrars:
					yield r
			yield from read_jsonl(delta)
			return
		if kind == "РегистрНакопления":
			for r in read_jsonl(self.file(full_name)):
				if (r.get("Регистратор") or {}).get("ref") not in self.registrars:
					yield r
			if has_delta:
				yield from read_jsonl(delta)
			return
		if FOLDERS.get(kind) not in REF_FOLDERS:
			yield from read_jsonl(self.file(full_name))
			return
		fresh = {r["Ссылка"]["ref"]: r for r in read_jsonl(delta)} if has_delta else {}
		gone = self.deleted.get(full_name, set())
		for r in read_jsonl(self.file(full_name)):
			ref = r["Ссылка"]["ref"]
			if ref in gone:
				continue
			yield fresh.pop(ref, r)
		yield from fresh.values()

	def merge(self):
		"""Пакет — у дзеркало: кожен файл переписується атомарно (тимчасовий файл і перейменування)."""
		names = set()
		for folder in os.listdir(self.delta):
			path = os.path.join(self.delta, folder)
			if not os.path.isdir(path):
				continue
			kind = next((k for k, v in FOLDERS.items() if v == folder), None)
			if not kind:
				continue
			for file in os.listdir(path):
				if file.endswith(".jsonl"):
					names.add(f"{kind}.{file[:-6]}")
		names |= set(self.deleted)
		for full_name in sorted(names):
			kind = full_name.split(".", 1)[0]
			if FOLDERS[kind] not in REF_FOLDERS + ("info", "accumulation", "accounting"):
				continue
			if kind == "РегистрСведений" and full_name.split(".", 1)[1] not in FULL_REGISTERS:
				continue
			if kind == "РегистрНакопления" and full_name.split(".", 1)[1] not in REGISTRAR_REGISTERS:
				continue
			target = self.file(full_name)
			os.makedirs(os.path.dirname(target), exist_ok=True)
			tmp = target + ".tmp"
			with open(tmp, "w", encoding="utf-8") as fh:
				for r in self.records(full_name):
					fh.write(json.dumps(r, ensure_ascii=False) + "\n")
			os.replace(tmp, target)
		constants = os.path.join(self.delta, "constants.jsonl")
		if os.path.exists(constants):
			shutil.copy2(constants, os.path.join(self.path, "constants.jsonl"))


# ---------------------------------------------------------------------------------------------------------- settings


def _rule():
	return frappe.db.get_value(RULE, {"handler": HANDLER}, ["name", "enabled"], as_dict=True)


def _ensure_rule():
	rule = _rule()
	if rule:
		return rule.name
	doc = frappe.get_doc({
		"doctype": RULE, "rule_name": "Обмін з 1С", "handler": HANDLER, "direction": "Import", "enabled": 0,
		"schedule": "Manual", "options": json.dumps({"mirror": "private/onec-mirror"}, ensure_ascii=False),
	}).insert(ignore_permissions=True)
	return doc.name


def _key_ok(rule, key):
	from frappe.utils.password import get_decrypted_password

	stored = get_decrypted_password(RULE, rule, fieldname=SECRET, raise_exception=False)
	return bool(stored and key) and hmac.compare_digest(stored.encode(), key.encode())


def _refused():
	"""Відмова обробці 1С (HTTP 403): `disabled` — обмін вимкнено на сторінці «Обмін з 1С», `forbidden` — ключ не той
	або його немає. Обробка показує користувачу різні підказки; None — можна."""
	rule = _rule()
	if not rule or not rule.enabled:
		frappe.local.response.http_status_code = 403
		return {"ok": 0, "error": "disabled"}
	key = frappe.get_request_header("X-BeeOne-Key") or frappe.get_request_header("X-HiveFirm-Key") or ""
	if not _key_ok(rule.name, key):
		frappe.local.response.http_status_code = 403
		return {"ok": 0, "error": "forbidden"}
	return None


def _check_role(admin=False):
	roles = set(frappe.get_roles())
	if frappe.session.user == "Administrator" or roles & set(ADMIN_ROLES if admin else ROLES):
		return
	frappe.throw(_("Немає прав на обмін з 1С"), frappe.PermissionError)


# ---------------------------------------------------------------------------------------------------------- receiving


@frappe.whitelist(allow_guest=True, methods=["POST"])
def receive():
	"""Прийом пакета змін від обробки 1С: тіло — zip, заголовок `X-BeeOne-Key`; ім'я файла — `X-BeeOne-File`.
	Обробка 1С до перейменування продукту (T-2728) надсилає `X-HiveFirm-Key` / `X-HiveFirm-File` — приймаються так само."""
	refused = _refused()
	if refused:
		return refused
	upload = frappe.request.files.get("file") if frappe.request.files else None
	data = upload.read() if upload else frappe.request.get_data()
	name = (upload.filename if upload else (frappe.get_request_header("X-BeeOne-File")
		or frappe.get_request_header("X-HiveFirm-File"))) or "packet.zip"
	previous = frappe.session.user
	frappe.set_user("Administrator")
	try:
		packet = save_packet(data, name, "http")
	finally:
		frappe.set_user(previous)
	frappe.db.commit()
	return {"ok": 1, "packet": packet}


# ---------------------------------------------------------------------------------------------------------- state


def _mirror_state():
	"""{"тип\tguid": версія} об'єктів дзеркала — стан до першого пакета через веб."""
	state = {}
	if not os.path.isdir(mirror_path()):
		return state
	pkg = Package(mirror_path())
	for folder in REF_FOLDERS:
		path = os.path.join(mirror_path(), folder)
		if not os.path.isdir(path):
			continue
		kind = next(k for k, v in FOLDERS.items() if v == folder)
		for file in sorted(os.listdir(path)):
			if file.endswith(".jsonl"):
				for r in pkg.records(f"{kind}.{file[:-6]}"):
					state[f"{r['_type']}\t{r['Ссылка']['ref']}"] = r.get("ВерсияДанных") or ""
	return state


def _read_sent_state():
	path = sent_state_path()
	if not os.path.exists(path):
		return _mirror_state()
	state = {}
	with open(path, encoding="utf-8") as fh:
		for line in fh:
			parts = line.rstrip("\r\n").split("\t")
			if len(parts) == 3:
				state[f"{parts[0]}\t{parts[1]}"] = parts[2]
	return state


def _write_sent_state(state):
	path = sent_state_path()
	tmp = path + ".tmp"
	with open(tmp, "w", encoding="utf-8") as fh:
		for key in sorted(state):
			fh.write(f"{key}\t{state[key]}\n")
	os.replace(tmp, path)


def _packet_versions(data):
	"""(версії нових і змінених об'єктів, видалені «тип\tguid») пакета-zip."""
	versions, deleted = {}, []
	with zipfile.ZipFile(io.BytesIO(data)) as zf:
		for name in zf.namelist():
			parts = name.replace("\\", "/").split("/")
			if name.endswith("changes.json"):
				changes = json.loads(zf.read(name).decode("utf-8-sig"))
				deleted += [f"{t}\t{ref}" for t, refs in (changes.get("deleted") or {}).items() for ref in refs]
			elif name.endswith(".jsonl") and len(parts) >= 2 and parts[-2] in REF_FOLDERS:
				for line in zf.read(name).decode("utf-8-sig").splitlines():
					if line.strip():
						r = json.loads(line)
						versions[f"{r['_type']}\t{r['Ссылка']['ref']}"] = r.get("ВерсияДанных") or ""
	return versions, deleted


def remember_sent(data):
	"""Прийнятий пакет оновлює стан обміну: наступний запуск обробки не надсилає ці зміни знову."""
	from frappe.utils.synchronization import filelock

	versions, deleted = _packet_versions(data)
	with filelock("onec-sent-state", timeout=60):
		state = _read_sent_state()
		state.update(versions)
		for key in deleted:
			state.pop(key, None)
		_write_sent_state(state)


def resend(prefix="Документ."):
	"""Об'єкти виду `prefix` прибираються зі стану обміну: наступний запуск обробки 1С надішле їх знову (T-2736:
	документи — разом із проводками 1С для звірки). Документи з тим самим змістом обмін лише запам'ятовує.

		bench --site <site> execute beeone_app.migration.utp.sync.resend"""
	from frappe.utils.synchronization import filelock

	with filelock("onec-sent-state", timeout=60):
		state = _read_sent_state()
		kept = {k: v for k, v in state.items() if not k.startswith(prefix)}
		_write_sent_state(kept)
	print(json.dumps({"resend": len(state) - len(kept), "kept": len(kept)}))
	return len(state) - len(kept)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def sent_state():
	"""Стан обміну для обробки 1С (за ключем `X-BeeOne-Key`): перший рядок `#beeone-state<Tab><кількість>`, далі
	«тип<Tab>guid<Tab>версія». Обробка вивантажує лише те, чого тут немає або що має іншу версію."""
	refused = _refused()
	if refused:
		return refused
	state = _read_sent_state()
	lines = [f"#beeone-state\t{len(state)}"] + [f"{k}\t{v}" for k, v in sorted(state.items())]
	frappe.response["filename"] = "beeone-state.txt"
	frappe.response["filecontent"] = ("\r\n".join(lines) + "\r\n").encode("utf-8")
	frappe.response["type"] = "download"


def _manifest(zf):
	names = zf.namelist()
	found = [n for n in names if n.rsplit("/", 1)[-1] == "manifest.json" and n.count("/") <= 1]
	if not found:
		frappe.throw(_("У пакеті немає manifest.json"))
	manifest = json.loads(zf.read(found[0]).decode("utf-8-sig"))
	if manifest.get("format") not in FORMATS:
		frappe.throw(_("Пакет не з обробки «ВыгрузкаДанныхДляBeeOne»"))
	return manifest


def save_packet(data, file_name, source):
	"""Пакет у теку вхідних і в журнал (стан «В черзі»); фонове завантаження — після запису транзакції."""
	if not data:
		frappe.throw(_("Порожній пакет"))
	if len(data) > MAX_SIZE:
		frappe.throw(_("Пакет завеликий (понад 200 МБ)"))
	try:
		with zipfile.ZipFile(io.BytesIO(data)) as zf:
			manifest = _manifest(zf)
	except zipfile.BadZipFile:
		frappe.throw(_("Пакет має бути zip-архівом"))
	stamp = now_datetime().strftime("%Y%m%d-%H%M%S")
	safe = "".join(c for c in os.path.basename(file_name) if c.isalnum() or c in "-_.") or "packet.zip"
	path = os.path.join(inbox_path(), f"{stamp}-{secrets.token_hex(3)}-{safe}")
	with open(path, "wb") as fh:
		fh.write(data)
	try:
		remember_sent(data)
	except Exception:
		frappe.log_error(title="Обмін з 1С: стан обміну")
	doc = frappe.get_doc({
		"doctype": PACKET, "file_name": file_name[:255], "file_path": path, "source": source, "status": "queued",
		"received_at": now_datetime(), "created_in_1c": (manifest.get("created_at") or "").replace("T", " ") or None,
	}).insert(ignore_permissions=True)
	enqueue()
	return doc.name


def enqueue():
	frappe.enqueue(
		"beeone_app.migration.utp.sync.process_queue", queue="long", timeout=4 * 3600, job_id="onec-sync-queue",
		deduplicate=True, enqueue_after_commit=True,
	)


def process_queue():
	"""Пакети в черзі — по одному, від найстаршого; другий процес не стартує (блокування)."""
	from frappe.beeone import db

	if not db.try_lock(LOCK):
		return
	try:
		while True:
			name = frappe.db.get_value(PACKET, {"status": "queued"}, "name", order_by="creation asc")
			if not name:
				break
			process_packet(name)
	finally:
		db.release_lock(LOCK)


# ---------------------------------------------------------------------------------------------------------- processing


def process_packet(name):
	packet = frappe.get_doc(PACKET, name)
	frappe.db.set_value(PACKET, name, {"status": "running", "started_at": now_datetime(), "error_message": None})
	frappe.db.commit()
	tmp = tempfile.mkdtemp(prefix="onec-sync-")
	sync = None
	try:
		with zipfile.ZipFile(packet.file_path) as zf:
			_manifest(zf)
			zf.extractall(tmp)
		root = tmp
		if not os.path.exists(os.path.join(root, "manifest.json")):
			inner = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
			root = os.path.join(tmp, inner[0])
		changes = {}
		if os.path.exists(os.path.join(root, "changes.json")):
			with open(os.path.join(root, "changes.json"), encoding="utf-8-sig") as fh:
				changes = json.load(fh)
		if not os.path.isdir(mirror_path()):
			frappe.throw(_("Немає дзеркала даних 1С: спершу виконайте init_mirror з повного вивантаження"))
		pkg = OverlayPackage(mirror_path(), root, changes)
		sync = Sync(name)
		sync.run(pkg, root, changes)
		pkg.merge()
		_write_meta({"updated_at": str(now_datetime()), "packets": cint(_meta().get("packets")) + 1, "last_packet": name})
		_reconcile(root, name)
		status = "partial" if (sync.stats["issues"] or sync.stats["errors"]) else "done"
		_finish(name, status, sync.stats)
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(title=f"Обмін з 1С: пакет {name}")
		_finish(name, "failed", sync.stats if sync else {}, f"{type(e).__name__}: {cstr(e)[:2000]}")
	finally:
		shutil.rmtree(tmp, ignore_errors=True)


def _reconcile(root, packet):
	"""T-2736 (docs/інтеграції/звірка-з-1С.md): підсумки 1С пакета й звірка проводок його документів; збій звірки
	не зупиняє обмін."""
	from beeone_app.migration.utp import reconcile

	try:
		reconcile.save_totals(root)
		reconcile.check_packet(root, packet)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Обмін з 1С: звірка пакета {packet}")


def _finish(name, status, stats, error=None):
	values = {"status": status, "finished_at": now_datetime(), "error_message": error}
	values.update({f: cint(stats.get(f)) for f in STAT_FIELDS if f in stats})
	frappe.db.set_value(PACKET, name, values)
	frappe.db.commit()


class Sync:
	"""Рішення про оновлення, лічильники й питання одного прогону (пакета або застосування питання)."""

	def __init__(self, packet=None, force=False, interactive=False):
		from collections import defaultdict

		ensure_columns()
		self.packet = packet
		self.force = force
		# «Застосувати» на сторінці: без фіксацій посеред запиту і без перехоплення помилок (їх бачить користувач)
		self.interactive = interactive
		self.stats = defaultdict(int)
		self.ctx = None
		self.record = None  # поточний запис 1С (для питань)

	# -------------------------------------------------- the run

	def run(self, pkg, root, changes):
		from beeone_app.migration.utp.base import Context

		ctx = Context.__new__(Context)
		Context.__init__(ctx, root)
		ctx.pkg = pkg
		ctx.sync = self
		ctx.changed, ctx.versions, docs = set(), {}, []
		for folder in REF_FOLDERS:
			path = os.path.join(root, folder)
			if not os.path.isdir(path):
				continue
			for file in sorted(os.listdir(path)):
				for r in read_jsonl(os.path.join(path, file)):
					k = (r["_type"], r["Ссылка"]["ref"])
					ctx.changed.add(k)
					ctx.versions[k] = r.get("ВерсияДанных")
					if folder == "documents":
						docs.append(r["_type"])
		self.stats["objects"] = len(ctx.changed)
		self.ctx = ctx
		with _migration_flags():
			for fn in _loaders():
				fn(ctx)
			self.stats["errors"] += len(ctx.errors)
			for err in ctx.errors:
				self.issue("error", {"_type": "", "Ссылка": {"ref": ""}}, None, None, err)
			ctx.errors = []
			self.documents(ctx, set(docs))
			for onec_type, refs in (changes.get("deleted") or {}).items():
				for ref in refs:
					self.delete(onec_type, ref, None)
			frappe.db.commit()

	def documents(self, ctx, types):
		"""Змінені документи пакета в порядку дати (і порядку видів у межах секунди), як при перенесенні."""
		from beeone_app.migration.utp import documents, payroll

		order = {**{t: 10 + o for t, o in payroll.ORDER.items() if t.startswith("Документ.")}, **documents.ORDER}
		heads = []
		for onec_type in types:
			for r in read_jsonl(ctx.pkg.delta_file(onec_type)):
				heads.append((r.get("Дата") or "", order.get(onec_type, 9), onec_type, r))
		heads.sort(key=lambda h: h[:3])
		for _d, _o, onec_type, r in heads:
			self.document(ctx, onec_type, r)

	def document(self, ctx, onec_type, r):
		self.record = r
		if r.get("ПометкаУдаления"):
			self.delete(onec_type, r["Ссылка"]["ref"], r)
			return
		if self.unchanged(ctx, onec_type, r):
			# лише нова службова версія 1С: запам'ятати її, документ BeeOne не чіпати (і не питати про закритий період)
			frappe.db.sql("update utp_map set onec_version=%s where onec_type=%s and left(onec_ref, 36)=%s",
				(cstr(r.get("ВерсияДанных"))[:80] or None, onec_type, r["Ссылка"]["ref"][:36]))
			self.stats["skipped"] += 1
			return
		if self.interactive:
			targets = self.targets(ctx, onec_type, r)
			for doctype, values, adjust, before in targets or []:
				self.document_target(ctx, r, doctype, values, adjust, before)
			return
		point = "onec_sync_doc"
		frappe.db.savepoint(point)
		try:
			targets = self.targets(ctx, onec_type, r)
			if targets is None:
				return
			for doctype, values, adjust, before in targets:
				self.document_target(ctx, r, doctype, values, adjust, before)
			frappe.db.commit()
		except Exception as e:
			frappe.db.rollback(save_point=point)
			frappe.local.message_log = []
			self.stats["errors"] += 1
			self.issue("error", r, None, None, f"{type(e).__name__}: {cstr(e)[:1000]}")
			frappe.db.commit()

	def targets(self, ctx, onec_type, r):
		"""[(doctype, values, adjust, before)] документа 1С; None — вид, який обмін не переносить.
		Кадрові й зарплатні документи та введення ОС збирають завантажувачі першого перенесення (payroll.py,
		stock_fifo.py); проводки їм формує BeeOne (проводок 1С у пакеті немає). Платіж «ПеречислениеЗП» /
		«ПеречислениеНалога» лишається «Виплатою зарплати» з відомістю / «Сплатою податків» (`adjust`)."""
		from beeone_app.migration.utp import documents, payroll, stock_fifo
		from beeone_app.migration.utp.package import enum

		if onec_type in payroll.HR_KINDS:
			return [("Hire Transfer Dismissal", payroll.hr_values(ctx, r), None, None)]
		if onec_type == payroll.ACCRUAL and r.get("ПредварительныйРасчет"):
			# розрахунок першої половини місяця — «Розрахунок авансу» (як payroll.advances)
			return [("Payroll Advance", payroll.advance_values(ctx, r), None, None)]
		if onec_type in (payroll.ACCRUAL, payroll.VACATION):
			values = payroll.accrual_values(ctx, self.payroll_source(ctx), r)
			if values is None:
				return []
			values["reflect_in_ledger"] = 1
			return [("Payroll Accrual", values, None, None)]
		if onec_type == stock_fifo.ONEC_TYPE:
			values, assets = stock_fifo.acquisition_values(ctx, r, self.asset_batches(ctx))

			def before():
				# «Прийняття до обліку» потребує стану майна «Не прийнято до обліку»
				for asset in assets:
					frappe.db.set_value("Fixed Asset", asset, "asset_state", "not_accepted", update_modified=False)

			return [(stock_fifo.DOCTYPE, values, None, before)]
		mapper = documents.MAPPERS.get(onec_type)
		if not mapper:
			return None
		pairs = mapper(ctx, r) or []
		op = enum(r.get("ВидОперации"))
		if onec_type == payroll.PAYMENT and r.get("Проведен") and op in ("ПеречислениеЗП", "ПеречислениеНалога"):
			return [(doctype, values, (lambda doc, op=op: self.payroll_payment(ctx, r, doc, op)) if doctype == "Bank Payment" else None,
				None) for doctype, values in pairs]
		return [(doctype, values, None, None) for doctype, values in pairs]

	def payroll_source(self, ctx):
		"""Рухи регістрів зарплати 1С (дзеркало + пакет); вид «Індексація» і спосіб виплати «картка» — як при перенесенні."""
		if getattr(self, "_payroll", None) is None:
			from beeone_app.migration.utp import payroll

			self._payroll = payroll.Source(ctx)
			payroll.prepare(ctx, self._payroll)
		return self._payroll

	def asset_batches(self, ctx):
		if getattr(self, "_batches", None) is None:
			from beeone_app.migration.utp import stock_fifo

			self._batches = stock_fifo._batches(ctx)
		return self._batches

	def payroll_payment(self, ctx, r, doc, op):
		"""Платіж ПеречислениеЗП — «Виплата зарплати» з платіжною відомістю (працівники й суми — рухи 1С платежу);
		ПеречислениеНалога — «Сплата податків» (податок — той самий, що в документа, або за рухами регістрів 1С)."""
		from beeone_app.migration.utp import payroll
		from beeone_app.money.doctype.bank_payment.bank_payment_form import check_kind_fields

		src = self.payroll_source(ctx)
		if op == "ПеречислениеЗП":
			doc.operation_kind = "payroll"
			doc.payroll_sheet = payroll.payout_statement(ctx, src, r, doc)
		else:
			kept = [row.tax for row in doc.get("taxes") or [] if row.tax]
			tax = kept[0] if kept else payroll.tax_of_payment(src, r)
			doc.operation_kind = "tax_payment"
			doc.set("taxes", payroll.tax_rows(ctx, src, r, doc, tax))
		doc.income_expense_item = None
		doc.business_line = None
		check_kind_fields(doc)

	def document_target(self, ctx, r, doctype, values, adjust=None, before=None):
		from beeone_app.migration.utp import documents

		suffix = values.get("__suffix") or ""
		src = {"type": r["_type"], "ref": r["Ссылка"]["ref"] + suffix}
		existing = ctx.map.get(src, doctype)
		organization, day = values.get("organization"), values.get("posting_date")
		if not existing or not frappe.db.exists(doctype, existing):
			if not self.force and closed(organization, day):
				self.issue("closed_period", r, doctype, None, _("Новий документ 1С у закритому періоді"))
				return
			if before:
				before()
			if not adjust:
				name = documents.save(ctx, r, doctype, dict(values), submit=bool(r.get("Проведен")))
			else:
				name = documents.save(ctx, r, doctype, dict(values), submit=False)
				doc = frappe.get_doc(doctype, name)
				adjust(doc)
				doc.flags.ignore_permissions = True
				doc.save()
				if r.get("Проведен"):
					doc.submit()
			self.done(src, doctype, name, "documents_created")
			return
		if not self.may_update(src, doctype, existing):
			return
		old = frappe.db.get_value(doctype, existing, ["organization", "posting_date"], as_dict=True) or {}
		if not self.force and (closed(old.get("organization"), old.get("posting_date")) or closed(organization, day)):
			self.issue("closed_period", r, doctype, existing, _("Зміна документа в закритому періоді"))
			return
		self.update_document(r, doctype, existing, values, adjust, before)
		self.done(src, doctype, existing, None)

	def update_document(self, r, doctype, name, values, adjust=None, before=None):
		from beeone_app.migration.utp import management

		children = {k: v for k, v in values.items() if isinstance(v, list)}
		head = {k: v for k, v in values.items() if not isinstance(v, list) and not k.startswith("__")}
		after = values.get("__after")
		doc = frappe.get_doc(doctype, name)
		if doc.meta.has_field("number") and r.get("Номер"):
			head.setdefault("number", str(r["Номер"]).strip())  # T-2739: номер 1С змінено в 1С — і тут
		was_posted = doc.docstatus == 1
		if not adjust and not after and doc.docstatus == (1 if r.get("Проведен") and doc.meta.is_submittable else 0) \
				and _same_values(doc, head, children):
			# змінилося те, чого BeeOne не переносить (планова собівартість…): документ не перепроводиться
			self.stats["skipped"] += 1
			return
		held = self.hold_payouts(doc)
		if was_posted:
			doc.flags.ignore_permissions = True
			doc.flags.beeone_unpost_to_draft = True  # і документ без рухів регістрів (аванс) стає чернеткою
			# документи на підставі (відвантаження за замовленням…) лишаються: документ одразу проводиться знову, як
			# перепроведення в 1С
			doc.flags.ignore_links = True
			doc.cancel()
			doc = frappe.get_doc(doctype, name)
		if doc.docstatus != 0:
			frappe.throw(_("Документ {0} не повернувся в чернетку після скасування проведення").format(name))
		if before:
			before()
		if management.has_flag(doctype):
			head.setdefault("reflect_in_management", management.flag(r))
		kept = list(doc.get("taxes") or []) if adjust else None
		doc.update(head)
		for field, rows in children.items():
			doc.set(field, rows)
		if adjust:
			if kept and not doc.get("taxes"):
				doc.set("taxes", [{"tax": row.tax} for row in kept])
			adjust(doc)
		doc.flags.ignore_permissions = True
		doc.save()
		posted = bool(r.get("Проведен")) and doc.meta.is_submittable
		if posted:
			doc.submit()
		if after:
			frappe.db.set_value(doctype, name, after, update_modified=False)
		self.repost_payouts(held)
		self.stats["documents_updated" if posted or not was_posted else "documents_unposted"] += 1

	def hold_payouts(self, doc):
		"""Нарахування зарплати не скасовується, поки за ним проведено виплату (ZAR-072): виплати скасовуються на час
		оновлення, як це зробив би бухгалтер; `repost_payouts` проводить їх знову."""
		if doc.doctype != "Payroll Accrual" or doc.docstatus != 1:
			return []
		from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import PAYOUT_DOCTYPES, first_payout

		held = []
		while True:
			name = first_payout(doc)
			doctype = next((dt for dt in PAYOUT_DOCTYPES if frappe.db.exists(dt, {"name": name, "docstatus": 1})), None) if name else None
			if not doctype:
				return held
			payout = frappe.get_doc(doctype, name)
			payout.flags.ignore_permissions = True
			payout.flags.beeone_unpost_to_draft = True
			payout.cancel()
			held.append((doctype, name))

	def repost_payouts(self, held):
		for doctype, name in reversed(held):
			payout = frappe.get_doc(doctype, name)
			payout.flags.ignore_permissions = True
			payout.submit()
			# переведення обміном, не правка в BeeOne: момент синхронізації виплати — новий
			for row in frappe.db.sql("select onec_type, onec_ref from utp_map where doctype=%s and docname=%s", (doctype, name), as_dict=True):
				_remember(row.onec_type, row.onec_ref, doctype, name, None)

	def delete(self, onec_type, ref, r):
		"""Об'єкт 1С видалено або позначено на видалення: проведення скасовується, ставиться позначка видалення."""
		rows = frappe.db.sql(
			"select onec_type, onec_ref, doctype, docname from utp_map where onec_type=%s and (onec_ref=%s or onec_ref like %s)",
			(onec_type, ref, ref + "%"), as_dict=True,
		)
		record = r or {"_type": onec_type, "Ссылка": {"type": onec_type, "ref": ref}}
		self.record = record
		for row in rows:
			if not frappe.db.exists(row.doctype, row.docname):
				continue
			src = {"type": row.onec_type, "ref": row.onec_ref}
			meta = frappe.get_meta(row.doctype)
			field = CATALOG_MARKS.get(row.doctype) or ("deletion_mark" if meta.has_field("deletion_mark") else None)
			if field and cint(frappe.db.get_value(row.doctype, row.docname, field)):
				continue
			if not self.may_update(src, row.doctype, row.docname, version=(r or {}).get("ВерсияДанных"), any_version=r is None):
				continue
			point = "onec_sync_delete"
			frappe.db.savepoint(point)
			try:
				doc = frappe.get_doc(row.doctype, row.docname)
				if meta.is_submittable:
					values = frappe.db.get_value(row.doctype, row.docname, ["organization", "posting_date"], as_dict=True) \
						if meta.has_field("posting_date") else {}
					if not self.force and closed((values or {}).get("organization"), (values or {}).get("posting_date")):
						self.issue("closed_period", record, row.doctype, row.docname, _("Видалення документа в закритому періоді"))
						continue
					if doc.docstatus == 1:
						doc.flags.ignore_permissions = True
						doc.flags.beeone_unpost_to_draft = True
						doc.cancel()
				if field:
					frappe.db.set_value(row.doctype, row.docname, field, 1)
				self.done(src, row.doctype, row.docname, "documents_deleted" if meta.is_submittable else "catalogs_updated")
				frappe.db.commit()
			except Exception as e:
				frappe.db.rollback(save_point=point)
				frappe.local.message_log = []
				self.stats["errors"] += 1
				self.issue("error", record, row.doctype, row.docname, f"{type(e).__name__}: {cstr(e)[:1000]}")
				frappe.db.commit()

	# -------------------------------------------------- the decisions

	def unchanged(self, ctx, onec_type, r):
		"""Документ пакета з тим самим змістом, що в дзеркалі до пакета (змінилася лише `ВерсияДанных`)."""
		pkg = getattr(ctx, "pkg", None) if ctx is not None else None
		if self.force or not isinstance(pkg, OverlayPackage):
			return False
		old = pkg.mirror_digest(onec_type, r["Ссылка"]["ref"])
		return old is not None and old == content_digest(r)

	def may_update(self, src, doctype, name, version=None, any_version=False):
		"""Чи можна змінити перенесений запис: є в пакеті, інша версія 1С, не змінений у BeeOne після синхронізації.
		Змінений у BeeOne — питання «conflict»."""
		k = (src["type"], src["ref"][:36])
		ctx = self.ctx
		if not self.force and ctx is not None and ctx.changed is not None and k not in ctx.changed and version is None and not any_version:
			return False
		version = version or (ctx.versions.get(k) if ctx else None)
		state = _state(src["type"], src["ref"]) or {}
		if self.force:
			return True
		if version and state.get("onec_version") == version:
			self.stats["skipped"] += 1
			return False
		modified = frappe.db.get_value(doctype, name, "modified")
		synced = state.get("synced_modified")
		if synced and modified and get_datetime(modified) > get_datetime(synced) + TOLERANCE:
			self.issue("conflict", self.record or {"_type": src["type"], "Ссылка": {"ref": src["ref"][:36]}}, doctype, name,
				_("Запис змінено в BeeOne {0} після останнього перенесення {1}").format(modified, synced))
			return False
		return True

	def done(self, src, doctype, name, stat):
		k = (src["type"], src["ref"][:36])
		version = self.ctx.versions.get(k) if self.ctx else None
		_remember(src["type"], src["ref"], doctype, name, version or (self.record or {}).get("ВерсияДанных"))
		if stat:
			self.stats[stat] += 1

	def issue(self, kind, r, doctype, name, message):
		"""Питання обміну; відкрите питання того самого об'єкта замінюється."""
		onec_type = r.get("_type") or ""
		onec_ref = (r.get("Ссылка") or {}).get("ref") or ""
		if onec_ref:
			for old in frappe.get_all(ISSUE, filters={"onec_type": onec_type, "onec_ref": onec_ref, "state": "open"}, pluck="name"):
				frappe.db.set_value(ISSUE, old, "state", "superseded")
		title = " ".join(filter(None, [onec_type.split(".", 1)[-1], cstr(r.get("Номер") or r.get("Код") or ""),
			cstr(r.get("Наименование") or ""), (r.get("Дата") or "")[:10]]))
		frappe.get_doc({
			"doctype": ISSUE, "kind": kind, "state": "open", "onec_type": onec_type[:200], "onec_ref": onec_ref[:80],
			"onec_title": title[:255] or onec_type[:255], "onec_version": cstr(r.get("ВерсияДанных"))[:80] or None,
			"target_doctype": doctype, "target_name": name, "packet": self.packet, "message": cstr(message)[:5000],
			"payload": json.dumps(r, ensure_ascii=False) if onec_ref else None,
		}).insert(ignore_permissions=True)
		self.stats["issues"] += 1


def _same_value(old, new):
	if new in (None, "") and old in (None, "", 0):
		return True
	if isinstance(new, (int, float)) and not isinstance(new, bool) or isinstance(old, (int, float)) and not isinstance(old, bool):
		try:
			return abs(float(old or 0) - float(new or 0)) < 0.005
		except (TypeError, ValueError):
			return False
	return cstr(old)[:19] == cstr(new)[:19] if hasattr(old, "isoformat") or hasattr(new, "isoformat") else cstr(old) == cstr(new)


ROW_SERVICE = {"doctype", "name", "idx", "parent", "parentfield", "parenttype", "owner", "creation", "modified", "modified_by"}


def _same_values(doc, head, children):
	"""Значення, які обмін записав би в документ, уже в ньому (шапка й рядки табличних частин у тому самому порядку)."""
	for key, value in head.items():
		if doc.meta.has_field(key) and not _same_value(doc.get(key), value):
			return False
	for field, rows in children.items():
		current = doc.get(field) or []
		if len(current) != len(rows):
			return False
		for have, want in zip(current, rows):
			for key, value in (want or {}).items():
				if key not in ROW_SERVICE and not isinstance(value, list) and not _same_value(have.get(key), value):
					return False
	return True


class _migration_flags:
	"""Прапорці перенесення на час прогону; ліміт готівки з контрагентом — історія 1С (повертається після прогону)."""

	def __enter__(self):
		from beeone_app.money import cash_limits

		self.saved = (frappe.flags.in_import, frappe.flags.mute_emails, frappe.flags.get("in_migration_utp"),
			cash_limits.check_counterparty_daily_limit)
		frappe.flags.in_import = True
		frappe.flags.mute_emails = True
		frappe.flags.in_migration_utp = True
		cash_limits.check_counterparty_daily_limit = lambda *args, **kwargs: None

	def __exit__(self, *exc):
		from beeone_app.money import cash_limits

		frappe.flags.in_import, frappe.flags.mute_emails, frappe.flags.in_migration_utp, \
			cash_limits.check_counterparty_daily_limit = self.saved
		return False


def closed(organization, day):
	"""Дата в закритому періоді організації: проведене закриття місяця або дата заборони змін не раніша (без винятків
	за ролями: обмін не має права змінювати закритий період сам)."""
	if not day:
		return False
	day = getdate(day)
	if organization and frappe.db.exists(
		"Ledger Period Closing", {"organization": organization, "period": get_first_day(day), "docstatus": 1}
	):
		return True
	for filters in ({"organization": organization}, [["organization", "is", "not set"]]) if organization else \
			([["organization", "is", "not set"]],):
		dates = [getdate(d) for d in frappe.get_all("Period Lock", filters=filters, pluck="lock_date") if d]
		if dates:
			return day <= max(dates)
	return False


# ---------------------------------------------------------------------------------------------------------- the page


@frappe.whitelist()
def overview():
	_check_role()
	rule = _rule()
	meta = _meta()
	size = 0
	if os.path.isdir(mirror_path()):
		for base, _dirs, files in os.walk(mirror_path()):
			size += sum(os.path.getsize(os.path.join(base, f)) for f in files)
	last = frappe.get_all(PACKET, fields=["name", "status", "received_at", "finished_at"], order_by="creation desc", limit=1)
	return {
		"enabled": bool(rule and rule.enabled),
		"configured": bool(rule),
		"has_key": bool(rule and frappe.db.sql("select 1 from `__Auth` where doctype=%s and name=%s and fieldname=%s",
			(RULE, rule.name, SECRET))),
		"mirror": {"exists": os.path.isdir(mirror_path()), "size": size, **meta},
		"last_packet": last[0] if last else None,
		"open_issues": frappe.db.count(ISSUE, {"state": "open"}),
		"queued": frappe.db.count(PACKET, {"status": ["in", ["queued", "running"]]}),
		"url": frappe.utils.get_url("/api/method/beeone_app.migration.utp.sync.receive"),
		"is_admin": frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & set(ADMIN_ROLES)),
		"run": run_progress(),
	}


@frappe.whitelist()
def packets(limit=50):
	_check_role()
	rows = frappe.get_all(PACKET, fields=["name", "file_name", "created_in_1c", "received_at", "source", "status", "started_at",
		"finished_at", *STAT_FIELDS, "error_message"], order_by="creation desc", limit=cint(limit) or 50)
	for row in rows:
		row.part, row.parts = packet_part(row.file_name)
	return rows


PART = re.compile(r"-(\d+)-of-(\d+)(?:\.zip)?$")
FINISHED = ("done", "partial", "failed")
# картка запуску лишається на сторінці ще стільки після завантаження останньої частини
RUN_SHOWN = timedelta(minutes=30)


def run_progress(now=None):
	"""Поточний (останній) запуск обробки частинами: скільки частин отримано й завантажено, оцінка часу до кінця.

	Оцінка: середній час завантаження частини × незавантажені частини; поки обробка 1С ще надсилає — ще й середній
	проміжок між частинами × неотримані (береться більше). Перші частини дають грубу оцінку, далі вона уточнюється.
	None — запусків частинами не було або останній завершився понад RUN_SHOWN тому."""
	now = get_datetime(now or now_datetime())
	last = frappe.get_all(PACKET, filters={"file_name": ["like", "%-of-%"]}, fields=["file_name"], order_by="creation desc", limit=1)
	found = PART.search(last[0].file_name) if last else None
	if not found:
		return None
	prefix, parts = last[0].file_name[: found.start()], int(found.group(2))
	rows = frappe.get_all(PACKET, filters={"file_name": ["like", prefix + "-%-of-%"]},
		fields=["file_name", "status", "received_at", "started_at", "finished_at"], order_by="creation asc")
	received = len({packet_part(r.file_name)[0] for r in rows})
	finished = [r for r in rows if r.status in FINISHED]
	processed = len({packet_part(r.file_name)[0] for r in finished})
	took = [(get_datetime(r.finished_at) - get_datetime(r.started_at)).total_seconds() for r in finished
		if r.started_at and r.finished_at]
	per_part = sum(took) / len(took) if took else None
	times = sorted(get_datetime(r.received_at) for r in rows if r.received_at)
	gap = (times[-1] - times[0]).total_seconds() / (len(times) - 1) if len(times) > 1 else None
	done = processed >= parts
	eta = None
	if not done and per_part is not None:
		eta = (parts - processed) * per_part
		if received < parts and gap is not None:
			eta = max(eta, (parts - received) * gap + per_part)
	ended = max((get_datetime(r.finished_at) for r in finished if r.finished_at), default=None) if done else None
	if done and ended and now - ended > RUN_SHOWN:
		return None
	return {
		"parts": parts, "received": received, "processed": processed,
		"failed": sum(1 for r in finished if r.status == "failed"),
		"running": any(r.status == "running" for r in rows),
		"eta_seconds": round(eta) if eta is not None else None,
		"started_at": str(times[0]) if times else None, "finished_at": str(ended) if ended else None, "done": done,
	}


def packet_part(file_name):
	"""(частина, частин) запуску обробки з імені пакета `beeone-1c-changes-<час>-0003-of-0012.zip`, інакше (None, None)."""
	found = PART.search(file_name or "")
	return (int(found.group(1)), int(found.group(2))) if found else (None, None)


@frappe.whitelist()
def issues(state="open", kind=None, limit=200):
	_check_role()
	filters = {}
	if state:
		filters["state"] = state
	if kind:
		filters["kind"] = kind
	return frappe.get_all(ISSUE, filters=filters, fields=["name", "kind", "state", "onec_type", "onec_title", "onec_version",
		"target_doctype", "target_name", "packet", "message", "creation", "resolved_by", "resolved_at"],
		order_by="creation desc", limit=cint(limit) or 200)


@frappe.whitelist()
def upload_packet(file_url):
	"""Пакет, завантажений на сторінці вручну (zip з каталогу обміну)."""
	_check_role(admin=True)
	file_doc = frappe.get_doc("File", {"file_url": file_url})
	data = file_doc.get_content(encodings=[])
	if isinstance(data, str):
		data = data.encode("latin-1")
	name = save_packet(data, file_doc.file_name, "manual")
	file_doc.delete(ignore_permissions=True)
	return name


@frappe.whitelist()
def retry(name):
	_check_role(admin=True)
	if frappe.db.get_value(PACKET, name, "status") != "failed":
		frappe.throw(_("Повторити можна лише пакет, що завершився помилкою"))
	frappe.db.set_value(PACKET, name, {"status": "queued", "error_message": None})
	enqueue()
	return "queued"


@frappe.whitelist()
def resolve(names, action):
	"""«Застосувати» / «Пропустити» питання обміну."""
	_check_role()
	if isinstance(names, str):
		names = json.loads(names) if names.strip().startswith("[") else [names]
	result = {"done": 0, "errors": []}
	applied = []
	for name in names:
		issue = frappe.get_doc(ISSUE, name)
		if issue.state != "open":
			continue
		# кожне питання — окремо: застосоване фіксується одразу, помилка одного відкочує лише його
		frappe.db.commit()
		try:
			if action == "apply":
				_apply(issue)
			elif action == "skip":
				_skip(issue)
			else:
				frappe.throw(_("Невідома дія {0}").format(action))
			frappe.db.set_value(ISSUE, name, {"state": "applied" if action == "apply" else "skipped",
				"resolved_by": frappe.session.user, "resolved_at": now_datetime()})
			frappe.db.commit()
			result["done"] += 1
			if action == "apply" and issue.onec_type.startswith("Документ.") and issue.onec_ref:
				applied.append((issue.onec_type, issue.onec_ref))
		except Exception as e:
			frappe.db.rollback()
			frappe.local.message_log = []
			result["errors"].append({"issue": name, "title": issue.onec_title, "message": cstr(e)[:500]})
	if applied:
		# T-2736: застосовані документи — звірка проводок з 1С (дзеркало читається один раз)
		from beeone_app.migration.utp import reconcile

		try:
			reconcile.check_refs(applied)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="Обмін з 1С: звірка застосованих документів")
	return result


def _apply(issue):
	if not issue.payload:
		frappe.throw(_("Немає даних 1С, які можна застосувати"))
	r = json.loads(issue.payload)
	if not (set(r) - {"_type", "Ссылка"}):
		frappe.throw(_("Немає даних 1С, які можна застосувати: запис уже оновлено з пакета; пропустіть питання"))
	sync = Sync(issue.packet, force=True, interactive=True)
	from beeone_app.migration.utp.base import Context

	ctx = Context(mirror_path())
	ctx.sync = sync
	k = (r["_type"], r["Ссылка"]["ref"])
	ctx.changed, ctx.versions = {k}, {k: r.get("ВерсияДанных")}
	sync.ctx = ctx
	with _migration_flags():
		if r["_type"].startswith("Документ."):
			sync.document(ctx, r["_type"], r)
		else:
			ctx.pkg = _SingleOverlay(mirror_path(), r)
			for fn in _loaders():
				fn(ctx)
			if ctx.errors:
				frappe.throw("; ".join(ctx.errors)[:1000])
	if sync.stats["issues"]:
		frappe.throw(_("Зміну не застосовано: {0}").format(sync.stats["issues"]))


class _SingleOverlay(Package):
	"""Дзеркало з одним записом довідника з питання (для «Застосувати»)."""

	def __init__(self, mirror, record):
		super().__init__(mirror)
		self.record = record

	def records(self, full_name):
		replaced = False
		for r in super().records(full_name):
			if full_name == self.record["_type"] and r["Ссылка"]["ref"] == self.record["Ссылка"]["ref"]:
				replaced = True
				yield self.record
			else:
				yield r
		if full_name == self.record["_type"] and not replaced:
			yield self.record


def _skip(issue):
	"""Запис BeeOne лишається; момент синхронізації — поточний, версія 1С — версія питання."""
	if issue.target_doctype and issue.target_name and frappe.db.exists(issue.target_doctype, issue.target_name):
		rows = frappe.db.sql("select onec_type, onec_ref from utp_map where doctype=%s and docname=%s",
			(issue.target_doctype, issue.target_name), as_dict=True)
		for row in rows:
			_remember(row.onec_type, row.onec_ref, issue.target_doctype, issue.target_name, issue.onec_version)


@frappe.whitelist()
def enable(enabled):
	_check_role(admin=True)
	rule = _ensure_rule()
	frappe.db.set_value(RULE, rule, "enabled", cint(enabled))
	return cint(enabled)


@frappe.whitelist()
def new_key():
	"""Новий ключ доступу обробки 1С; показується один раз."""
	_check_role(admin=True)
	from frappe.utils.password import set_encrypted_password

	rule = _ensure_rule()
	key = secrets.token_urlsafe(32)
	set_encrypted_password(RULE, rule, key, fieldname=SECRET)
	return key


@frappe.whitelist()
def state_file():
	"""Стан обміну файлом — для обробки, зібраної до обміну через веб (каталог обміну з beeone-state.txt)."""
	_check_role(admin=True)
	state = _read_sent_state()
	if not state:
		frappe.throw(_("Немає дзеркала даних 1С"))
	frappe.response["filename"] = "beeone-state.txt"
	frappe.response["filecontent"] = ("\ufeff" + "\r\n".join(f"{k}\t{v}" for k, v in sorted(state.items())) + "\r\n").encode("utf-8")
	frappe.response["type"] = "download"
