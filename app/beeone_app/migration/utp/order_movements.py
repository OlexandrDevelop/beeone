"""Одноразово: рухи проведених замовлень покупця, з яких їх зняв завантажувач (T-2534).

bench --site <site> execute beeone_app.migration.utp.order_movements.run --kwargs "{'dry': 1}"

Завантажувач знімав управлінські рухи замовлень 1С з «Отражать в управленческом учете» = Ложь (серія БМ), хоча 1С на
цю позначку в замовленні не зважає (docs/бухоблік/проводки-документів.md, А1б п. 5). Такі замовлення лишились
проведеними без жодного руху — їх показує `beeone_app.core.movements_check.run`. Команда перепроводить кожне з них
звичайним проведенням у порядку дати й друкує кількість замовлень і рядки за регістрами. Повторний запуск нічого не
змінює: замовлень без рухів уже немає. `dry` перепроводить кожне замовлення й відкочує, тож лише рахує.
"""

import time

import frappe
from frappe.beeone.registers import meta as reg_meta

from beeone_app.core import movements_check
from beeone_app.migration.utp import management

DOCTYPE = "Customer Order"


def run(dry=True, commit_every=50, show=20):
	in_import = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		return _run(dry, commit_every, show)
	finally:
		frappe.flags.in_import = in_import


def _run(dry, commit_every, show):
	names = movements_check.posted_without_movements([DOCTYPE]).get(DOCTYPE, [])
	heads = sorted(
		(str(date), str(tm or ""), name)
		for name, date, tm in frappe.get_all(DOCTYPE, filters={"name": ["in", names]},
			fields=["name", "posting_date", "posting_time"], as_list=True)
	) if names else []
	print(f"posted {DOCTYPE} without movements: {len(heads)} {[h[2] for h in heads[:show]]}", flush=True)
	rows, reposted, errors, t0 = {}, 0, [], time.time()
	for i, (_d, _t, name) in enumerate(heads, 1):
		frappe.db.savepoint("utp_order_movements")
		try:
			doc = frappe.get_doc(DOCTYPE, name)
			doc.repost()
		except Exception as e:
			frappe.db.rollback(save_point="utp_order_movements")  # лише це замовлення
			errors.append(f"{name}: {type(e).__name__}: {str(e)[:300]}")
			print("ERR", errors[-1], flush=True)
			continue
		reposted += 1
		for register in reg_meta.movement_registers(DOCTYPE):
			n = management.count(register, doc)
			if n:
				rows[register] = rows.get(register, 0) + n
		if dry:
			frappe.db.rollback(save_point="utp_order_movements")  # dry: рухи лише рахуються
		elif i % commit_every == 0:
			frappe.db.commit()
	if not dry:
		frappe.db.commit()
	print(f"{'to repost' if dry else 'reposted'} {reposted}, rows {rows}, errors {len(errors)}, {time.time() - t0:.0f}s", flush=True)
	return {"found": len(heads), "reposted": reposted, "rows": rows, "errors": errors}
