"""Перепроведення перенесених документів у хронологічному порядку.

Потрібне, коли рухи документа змінились після завантаження (документ провівся без рухів або з неповними рухами):
собівартість, зарахування авансів і залишки залежать від порядку, тому документи перепроводяться всі підряд за датою.

bench --site <site> execute hivefirm.migration.utp.repost.run --kwargs "{'doctypes': 'Purchase Receipt,Sales Shipment'}"
(без doctypes — усі проведені документи з таблиці відповідностей utp_map).
Документ з «Відображати в управлінському обліку» = 0 перепроводиться без управлінських рухів сам. Документи 1С без
управлінського обліку (`management.off`) DocType без цієї позначки (Customer Order) після перепроведення знову
втрачають рухи управлінських регістрів; для цього потрібен пакет 1С (`path`).
"""

import time

import frappe

from hivefirm.migration.utp.mapping import Map

# у межах однієї секунди: замовлення → надходження → переміщення/реалізація → гроші (як при завантаженні)
PRIORITY = {"Supplier Order": 1, "Customer Order": 1, "Purchase Receipt": 2, "Stock Surplus": 2, "Landed Cost": 3,
	"Stock Transfer": 4, "Sales Shipment": 5, "Stock Write-off": 5, "Customer Return": 6}


def run(doctypes=None, since=None, commit_every=50, path="/home/frappe/utp-dump"):
	frappe.flags.in_import = True
	from hivefirm.migration.utp import management
	from hivefirm.migration.utp.base import Context

	off = management.off_documents(Context(path))
	from hivefirm.money import cash_limits

	cash_limits.check_counterparty_daily_limit = lambda *args, **kwargs: None
	wanted = set(doctypes.split(",")) if doctypes else None
	names = {}
	for doctype, docname in Map().data.values():
		if wanted and doctype not in wanted:
			continue
		if not frappe.get_meta(doctype).is_submittable:
			continue
		names.setdefault(doctype, []).append(docname)
	heads = []
	for doctype, docs in names.items():
		for i in range(0, len(docs), 1000):
			chunk = docs[i : i + 1000]
			for name, date, tm in frappe.get_all(doctype, filters={"name": ["in", chunk], "docstatus": 1},
					fields=["name", "posting_date", "posting_time"], as_list=True):
				if since and str(date) < since:
					continue
				heads.append((str(date), str(tm or ""), PRIORITY.get(doctype, 9), doctype, name))
	heads.sort()
	print(f"repost {len(heads)} documents", flush=True)
	errors, t0 = [], time.time()
	for i, (_d, _t, _p, doctype, name) in enumerate(heads, 1):
		frappe.db.savepoint("utp_repost")
		try:
			doc = frappe.get_doc(doctype, name)
			doc.repost()
			if (doctype, name) in off and not management.has_flag(doctype):
				management.strip(doc)
		except Exception as e:
			frappe.db.rollback(save_point="utp_repost")  # лише цей документ; перепроведені раніше лишаються
			errors.append(f"{doctype} {name}: {type(e).__name__}: {str(e)[:300]}")
			print("ERR", errors[-1], flush=True)
			continue
		if i % commit_every == 0:
			frappe.db.commit()
		if i % 500 == 0:
			print(f"{i}/{len(heads)}, {time.time() - t0:.0f}s, errors {len(errors)}", flush=True)
	frappe.db.commit()
	print(f"done {len(heads)}, errors {len(errors)}, {time.time() - t0:.0f}s", flush=True)
