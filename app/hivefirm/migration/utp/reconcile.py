"""Звірка після перенесення: кінцеві залишки регістрів 1С УТП (з рухів пакета) проти регістрів HiveFirm.

bench --site <site> execute hivefirm.migration.utp.reconcile.run --kwargs "{'path': '/home/frappe/utp-dump'}"
Звіт: <path>-reconcile.txt (розбіжності більші за поріг, найбільші зверху).
"""

from collections import defaultdict

import frappe

from hivefirm.migration.utp.base import Context
from hivefirm.migration.utp.package import empty


def sign(r):
	kind = (r.get("ВидДвижения") or {}).get("value", "")
	return -1 if kind in ("Expense", "Расход") else 1


def onec_balances(ctx, register, keys, resource):
	out = defaultdict(float)
	for r in ctx.pkg.records("РегистрНакопления." + register):
		if not r.get("Активность", True):
			continue
		k = tuple(ctx.map.target(r.get(f)) if not empty(r.get(f)) else None for f in keys)
		out[k] += sign(r) * float(r.get(resource) or 0)
	return out


def hf_balances(doctype, keys, resource, where=""):
	"""Balance by `keys`. HiveFirm registers write an expense either negative (stock, settlements) or positive with the
	direction «expense» (cash): an expense is counted as −|value| in both cases."""
	table = f'"tab{doctype}"'
	cols = ", ".join(keys)
	rows = frappe.db.sql(
		f"""select {cols}, sum(case when direction='expense' then -abs({resource}) else {resource} end)
		from {table} {where} group by {cols}"""
	)
	return {tuple(r[:-1]): float(r[-1] or 0) for r in rows}


def compare(title, onec, hf, label, tolerance):
	lines = []
	for k in set(onec) | set(hf):
		a, b = onec.get(k, 0.0), hf.get(k, 0.0)
		if abs(a - b) > tolerance:
			lines.append((abs(a - b), f"{label(k)}: 1С {a:,.2f} / HiveFirm {b:,.2f} / різниця {b - a:,.2f}"))
	lines.sort(reverse=True)
	head = f"== {title}: позицій {len(set(onec) | set(hf))}, розбіжностей {len(lines)}; разом 1С {sum(onec.values()):,.2f}, HiveFirm {sum(hf.values()):,.2f}"
	return [head] + [x[1] for x in lines[:300]]


def run(path="/home/frappe/utp-dump"):
	ctx = Context(path)
	report = []

	# товари: склад × номенклатура, кількість
	onec = onec_balances(ctx, "ТоварыНаСкладах", ["Склад", "Номенклатура"], "Количество")
	onec = {(k[0][1] if k[0] else None, k[1][1] if k[1] else None): v for k, v in onec.items()}
	hf = hf_balances("Stock In Warehouses", ["warehouse", "item"], "qty")
	names = dict(frappe.db.sql('select name, item_name from "tabItem"'))
	report += compare("Товари на складах (кількість)", onec, hf, lambda k: f"{k[0]} · {names.get(k[1], k[1])}", 0.001)

	# розрахунки: контрагент, сальдо (борг контрагента перед нами «+», наш борг «−»)
	onec = onec_balances(ctx, "ВзаиморасчетыСКонтрагентами", ["Контрагент"], "СуммаУпр")
	onec = {(k[0][1] if k[0] else None,): v for k, v in onec.items()}
	# борг і аванс — окремі сальдо (обидва додатні): борг покупця − аванс покупця + аванс постачальнику − борг постачальнику
	hf = defaultdict(float)
	for register, sign in (("Customer Settlements", 1), ("Supplier Settlements", -1)):
		for kind, kind_sign in (("debt", 1), ("advance", -1)):
			for k, v in hf_balances(register, ["counterparty"], "amount", f"where settlement_type='{kind}'").items():
				hf[k] += sign * kind_sign * v
	cps = dict(frappe.db.sql('select name, counterparty_name from "tabCounterparty"'))
	report += compare("Розрахунки з контрагентами (грн)", onec, dict(hf), lambda k: cps.get(k[0], k[0]), 0.01)

	# гроші: каса / банківський рахунок
	onec = onec_balances(ctx, "ДенежныеСредства", ["БанковскийСчетКасса"], "СуммаУпр")
	onec = {(k[0][1] if k[0] else None,): v for k, v in onec.items()}
	hf = hf_balances("Cash Balance", ["cash_account"], "amount")
	report += compare("Грошові кошти (грн)", onec, hf, lambda k: str(k[0]), 0.01)

	text = "\n".join(report)
	with open(path.rstrip("/") + "-reconcile.txt", "w") as fh:
		fh.write(text)
	print("\n".join(line for line in report if line.startswith("==")))
