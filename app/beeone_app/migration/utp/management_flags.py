"""Одноразово: «Відображати в управлінському обліку» = 0 вже перенесеним документам 1С без управлінського обліку.

bench --site <site> execute beeone_app.migration.utp.management_flags.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

Документи, перенесені до появи позначки (`management.off`: «Отражать в управленческом учете» = Ложь — серія БМ;
платіжне доручення без «Оплачено»), уже не мають управлінських рухів (їх зняв `management.strip`), але самі цього не
зберігають: перепроведення повертало б рухи. Команда ставить позначку в базі (`db.set_value`, без перепроведення й без
зміни `modified`), тож рухи документа не змінюються. Пропускаються:
- документи DocType без позначки (замовлення покупця від `management.off` не залежить, тож тут їх немає);
- проведені документи з «Відображати в бухобліку» = 0: з обома знятими позначками документ не проводиться
  (docs/бухоблік/проводки-документів.md, А1б); їх команда лише перелічує — як їх переносити, вирішує Team Lead.
Повторний запуск нічого не змінює (позначка вже 0). `dry` лише рахує. Документи, що ще мають управлінські рухи
(перепроведені до позначки), — у `with_movements`; їх виправляє `fix_management.run`.
"""

import frappe

from beeone_app.migration.utp import management
from beeone_app.migration.utp.base import Context


def management_rows(doc):
	"""Рядки руху документа в його управлінських регістрах."""
	from frappe.beeone.registers import meta as reg_meta

	return sum(management.count(reg, doc) for reg in reg_meta.movement_registers(doc.doctype) if not management.keep(reg))


def run(path="/home/frappe/utp-dump", dry=True, commit_every=200):
	ctx = Context(path)
	set_flags, already, no_field, both_off, with_movements = {}, 0, {}, [], []
	for i, (doctype, name) in enumerate(sorted(management.off_documents(ctx)), 1):
		if not frappe.db.exists(doctype, name):
			continue
		if not management.has_flag(doctype):
			no_field[doctype] = no_field.get(doctype, 0) + 1
			continue
		values = frappe.db.get_value(doctype, name, ["docstatus", "reflect_in_management", "reflect_in_ledger"], as_dict=True)
		if values.docstatus == 1 and not values.reflect_in_ledger:
			both_off.append(f"{doctype} {name}")
			continue
		if values.docstatus == 1 and management_rows(frappe.get_doc(doctype, name)):
			with_movements.append(f"{doctype} {name}")
		if not values.reflect_in_management:
			already += 1
			continue
		set_flags[doctype] = set_flags.get(doctype, 0) + 1
		if not dry:
			frappe.db.set_value(doctype, name, "reflect_in_management", 0, update_modified=False)
			if i % commit_every == 0:
				frappe.db.commit()
	if not dry:
		frappe.db.commit()
	total = sum(set_flags.values())
	print(f"reflect_in_management = 0 {'to set' if dry else 'set'}: {total} documents {set_flags}; already 0: {already}", flush=True)
	print(f"DocTypes without the flag: {no_field}", flush=True)
	print(f"posted with reflect_in_ledger = 0 too (skipped, a decision is needed): {both_off}", flush=True)
	if with_movements:
		print(f"still with management movements ({len(with_movements)}): run fix_management.run", flush=True)
	return {"set": total, "by_doctype": set_flags, "already": already, "no_field": no_field, "both_off": both_off,
		"with_movements": with_movements}
