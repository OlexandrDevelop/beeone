"""Рахунки майна й запасів з 1С (T-2722, docs/бухоблік/рахунки-майна-1С.md).

- рахунок «Запаси» товару: 1С задає «Счет учета БУ» рядка прибуткової накладної (1521 / 1531 — капітальні інвестиції,
  209, 221, 2821); у HiveFirm це «Рахунки обліку» (Ledger Account Mapping, призначення `stock`, об'єкт — номенклатура);
- група основного засобу (рахунок 103 / 104 / 105 / 106 / 109 / 112): «Счета бухгалтерского учета ОС» 1С;
- рахунок витрат зносу рядка «Прийняття до обліку майна» (`expense_account`): «Способы отражения расходов по амортизации»
  основного засобу 1С.

	bench --site <site> execute beeone_app.migration.utp.assets_1c.run --kwargs "{'dry': 1}"
"""

import json
from collections import Counter, defaultdict

import frappe

from beeone_app.migration.utp.expense_accounts_1c import _codes, code
from beeone_app.migration.utp.package import read_jsonl

DEFAULT_STOCK = "281"
GROUP_BY_ACCOUNT = {"101": "land", "103": "buildings", "104": "machinery", "105": "vehicles", "106": "tools_furniture",
	"109": "other_fixed", "112": "low_value", "127": "intangible"}


def group_of(account):
	"""Група майна за рахунком 1С (1121 → 112)."""
	for prefix in sorted(GROUP_BY_ACCOUNT, key=len, reverse=True):
		if account and account.startswith(prefix):
			return GROUP_BY_ACCOUNT[prefix]
	return None


def stock_mapping(item, account):
	"""Рахунок «Запаси» номенклатури в «Рахунках обліку» (без організації і складу); повертає, чи змінено."""
	found = frappe.db.get_value("Ledger Account Mapping", {"account_purpose": "stock", "object_type": "Item", "object": item,
		"organization": ["is", "not set"], "warehouse": ["is", "not set"]}, ["name", "account"], as_dict=True)
	if found and found.account == account:
		return False
	if found:
		frappe.db.set_value("Ledger Account Mapping", found.name, "account", account, update_modified=False)
	else:
		frappe.get_doc({"doctype": "Ledger Account Mapping", "account_purpose": "stock", "object_type": "Item", "object": item,
			"account": account}).insert(ignore_permissions=True)
	return True


def run(path="/home/frappe/utp-dump", dry=True):
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	codes = _codes(path)
	refs = {(t, r): (dt, dn) for t, r, dt, dn in frappe.db.sql("select onec_type, onec_ref, doctype, docname from utp_map")}

	def mapped(onec_type, ref, doctype):
		hit = refs.get((onec_type, ref))
		return hit[1] if hit and hit[0] == doctype else None

	changed = defaultdict(int)
	# рахунки «Запаси» номенклатури — найчастіший рахунок рядків 1С (за рівності — не 281)
	used = defaultdict(Counter)
	for r in read_jsonl(f"{path}/documents/ПоступлениеТоваровУслуг.jsonl"):
		if not r.get("Проведен"):
			continue
		for table in ("Товары", "Оборудование"):
			for x in r.get(table) or []:
				account = code(x.get("СчетУчетаБУ"), codes=codes)
				if account:
					used[(x.get("Номенклатура") or {}).get("ref")][account] += 1
	for ref, counts in used.items():
		account = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] == DEFAULT_STOCK))[0][0]
		item = mapped("Справочник.Номенклатура", ref, "Item")
		if item and account != DEFAULT_STOCK and stock_mapping(item, account):
			changed["Ledger Account Mapping"] += 1
	# групи основних засобів
	for r in read_jsonl(f"{path}/info/СчетаБухгалтерскогоУчетаОС.jsonl"):
		asset = mapped("Справочник.ОсновныеСредства", (r.get("ОсновноеСредство") or {}).get("ref"), "Fixed Asset")
		group = group_of(code(r.get("СчетУчета"), codes=codes))
		if asset and group and frappe.db.get_value("Fixed Asset", asset, "asset_group") != group:
			frappe.db.set_value("Fixed Asset", asset, "asset_group", group, update_modified=False)
			changed["Fixed Asset"] += 1
	# рахунок витрат зносу рядків «Прийняття до обліку майна»
	methods = {r["Ссылка"]["ref"]: r for r in read_jsonl(f"{path}/catalogs/СпособыОтраженияРасходовПоАмортизации.jsonl")}
	for r in read_jsonl(f"{path}/info/СпособыОтраженияРасходовПоАмортизацииОСБухгалтерскийУчет.jsonl"):
		asset = mapped("Справочник.ОсновныеСредства", (r.get("ОсновноеСредство") or {}).get("ref"), "Fixed Asset")
		method = methods.get((r.get("СпособыОтраженияРасходовПоАмортизации") or {}).get("ref")) or {}
		lines = method.get("Способы") or []
		account = code((lines[0] if lines else {}).get("СчетЗатрат"), codes=codes)
		if not (asset and account):
			continue
		for name in frappe.get_all("Asset Acquisition Item", filters={"asset": asset, "expense_account": ["!=", account]}, pluck="name"):
			frappe.db.set_value("Asset Acquisition Item", name, "expense_account", account, update_modified=False)
			changed["Asset Acquisition Item"] += 1
		for name in frappe.get_all("Asset Acquisition Item", filters={"asset": asset, "expense_account": ["is", "not set"]}, pluck="name"):
			frappe.db.set_value("Asset Acquisition Item", name, "expense_account", account, update_modified=False)
			changed["Asset Acquisition Item"] += 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return dict(changed)


def revenue_mappings(path="/home/frappe/utp-dump", dry=True):
	"""T-2723: рахунок доходу послуг як у 1С — 1С продає послуги на 702 (HiveFirm за замовчуванням 703): «Рахунки обліку»
	(`revenue` × номенклатура) для послуг, які в 1С реалізовано лише на 702."""
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	codes = _codes(path)
	items = dict(frappe.db.sql("select onec_ref, docname from utp_map where doctype = 'Item'"))
	credit = defaultdict(set)
	for e in read_jsonl(f"{path}/accounting/Хозрасчетный.jsonl"):
		if e["Регистратор"]["type"] == "Документ.РеализацияТоваровУслуг" and codes.get((e.get("СчетКт") or {}).get("ref"), "").startswith("70"):
			credit[e["Регистратор"]["ref"]].add(codes[e["СчетКт"]["ref"]])
	used = defaultdict(set)
	for r in read_jsonl(f"{path}/documents/РеализацияТоваровУслуг.jsonl"):
		for x in r.get("Услуги") or []:
			used[(x.get("Номенклатура") or {}).get("ref")] |= credit.get(r["Ссылка"]["ref"], set())
	changed = 0
	for ref, accounts in used.items():
		item = items.get(ref)
		if item and accounts == {"702"} and frappe.db.get_value("Item", item, "item_type") == "service":
			found = frappe.db.get_value("Ledger Account Mapping", {"account_purpose": "revenue", "object_type": "Item", "object": item}, "name")
			if not found:
				frappe.get_doc({"doctype": "Ledger Account Mapping", "account_purpose": "revenue", "object_type": "Item",
					"object": item, "account": "702"}).insert(ignore_permissions=True)
				changed += 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed
