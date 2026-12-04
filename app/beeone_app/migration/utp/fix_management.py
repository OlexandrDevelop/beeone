"""Виправлення вже перенесених даних (звірка 20.11.2026): рухи документів без управлінського обліку й недовантажені документи.

bench --site <site> execute beeone_app.migration.utp.fix_management.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

1. Документи HiveFirm, перенесені з документів 1С без управлінського обліку (`management.off`: «Отражать в
   управленческом учете» = Ложь — серія БМ; платіжне доручення без «Оплачено»), втрачають рухи управлінських регістрів
   (запаси, розрахунки, гроші, продажі, замовлення, доходи й витрати); ПДВ і проводки лишаються. Документ із позначкою
   «Відображати в управлінському обліку» отримує її = 0 (`management_flags`), тож перепроведення рухів не повертає.
2. Документи 1С, яких немає в utp_map (завантаження впало: замовлення в оплаті непроведене / іншого контрагента /
   виконане, рахунок контрагента чужий), завантажуються виправленим завантажувачем.

Повторний запуск нічого не змінює: знятих рухів уже немає, завантажені документи є в utp_map. `dry` лише рахує.
Далі: repost.run(path=...) (собівартість і залишки після зміни рухів), ledger_import.run(path), reconcile.run(path).
"""

import time

import frappe
from frappe.utils import cstr

from beeone_app.migration.utp import documents, management
from beeone_app.migration.utp.base import Context


def run(path="/home/frappe/utp-dump", dry=True, commit_every=50):
	frappe.flags.in_import = True
	frappe.flags.mute_emails = True
	ctx = Context(path)
	t0 = time.time()

	# 1. рухи управлінських регістрів документів без управлінського обліку
	stripped, docs = {}, 0
	for i, (doctype, name) in enumerate(sorted(management.off_documents(ctx)), 1):
		if frappe.db.get_value(doctype, name, "docstatus") != 1:
			continue
		doc = frappe.get_doc(doctype, name)
		# з обома знятими позначками документ не проводиться: позначку такому не ставимо (рішення — management_flags)
		if management.has_flag(doctype) and doc.get("reflect_in_ledger") and not dry:
			frappe.db.set_value(doctype, name, "reflect_in_management", 0, update_modified=False)
		if dry:
			from frappe.beeone.registers import meta as reg_meta

			n = sum(management.count(reg, doc) for reg in reg_meta.movement_registers(doctype) if not management.keep(reg))
		else:
			n = management.strip(doc)
		if n:
			docs += 1
			stripped[doctype] = stripped.get(doctype, 0) + n
		if not dry and i % commit_every == 0:
			frappe.db.commit()
	if not dry:
		frappe.db.commit()
	print(f"management movements {'to remove' if dry else 'removed'}: {docs} documents, rows {stripped}", flush=True)

	# 2. документи 1С без відповідника в HiveFirm
	from beeone_app.money import cash_limits

	cash_limits.check_counterparty_daily_limit = lambda *args, **kwargs: None
	frappe.flags.in_migration_utp = True
	mapped = {(t, ref.split(":", 1)[0]) for t, ref in ctx.map.data}
	missing = loaded = 0
	for onec_type, r in documents.iter_documents(ctx):
		if (onec_type, r["Ссылка"]["ref"]) in mapped:
			continue
		missing += 1
		label = f"{onec_type} {r.get('Номер')} {r.get('Дата')}"
		if dry:
			if r.get("Проведен"):
				print("missing", label, flush=True)
			continue
		try:
			out = documents.MAPPERS[onec_type](ctx, r) or []
			for doctype, values in out:
				documents.save(ctx, r, doctype, values, submit=bool(r.get("Проведен")))
			frappe.db.commit()
			loaded += bool(out)
		except Exception as e:
			frappe.db.rollback()
			ctx.log("doc", label, f"{type(e).__name__}: {cstr(e)}")
	print(f"documents without HiveFirm match: {missing}, loaded {loaded}, errors {len(ctx.errors)}, {time.time() - t0:.0f}s", flush=True)
	return {"stripped_documents": docs, "stripped_rows": stripped, "missing": missing, "loaded": loaded, "errors": ctx.errors}
