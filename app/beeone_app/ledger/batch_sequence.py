# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Відновити послідовність» партій бухобліку, як у 1С (T-2822, docs/бухоблік/партії-запасів-бухобліку.md).

З політикою «Собівартість у бухобліку — партіями при проведенні» документ списує собівартість з партій на свій момент.
Документ заднім числом (надходження, повернення, списання) змінює черги партій пізніших документів, а їхні проводки лишаються
старими. Відновлення перепроводить бухгалтерські проводки документів організації за період, що рухають рахунки з
субконто «Партії», по черзі в порядку моменту (надходження тієї самої миті — раніше): кожен наступний документ бере партії з
уже перерахованих проводок попередніх. Регістри документів (управлінський облік) не змінюються.

Не перепроводяться: документи без політики на свою дату (їхню собівартість доводить К1), документи з проводками 1С або
ручними (`is_manual`) — їхні проводки перенесено з 1С, закриття періоду й закриття місяця.

Запускається кроком К1 закриття періоду за його місяць і командою `restore_sequence` від дати документа заднім числом.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.ledger.chart import LEDGER_ENTRY

SKIPPED_REGISTRARS = ("Ledger Period Closing", "Month Closing")


def batch_accounts() -> list[str]:
	"""Рахунки з видом субконто «Партії»."""
	return frappe.db.sql_list(
		"""select distinct parent from `tabLedger Account Subconto`
		where subconto_kind = 'batch' and parenttype = 'Ledger Account'"""
	)


def documents(organization, date_from, date_to=None) -> list[tuple]:
	"""(DocType, документ) організації з проводками на рахунках з «Партіями» від `date_from` (до `date_to`) у порядку
	моменту; надходження тієї самої миті — раніше. Документи з ручними проводками чи проводками 1С — ні."""
	accounts = batch_accounts()
	if not accounts:
		return []
	values = {"organization": organization, "date_from": getdate(date_from), "accounts": tuple(accounts),
		"skipped": SKIPPED_REGISTRARS}
	until = ""
	if date_to:
		values["date_to"] = getdate(date_to)
		until = "and posting_date <= %(date_to)s"
	rows = frappe.db.sql(
		f"""select registrar_type, registrar, min(posting_date) as posting_date, min(posting_time) as posting_time,
			min(case when account_dr in %(accounts)s and qty_dr > 0 then 0 else 1 end) as receipt,
			max(is_manual) as manual
		from `tab{LEDGER_ENTRY}`
		where organization = %(organization)s and posting_date >= %(date_from)s {until}
			and registrar_type not in %(skipped)s
			and (account_dr in %(accounts)s or account_cr in %(accounts)s)
		group by registrar_type, registrar
		order by posting_date, posting_time, receipt, registrar""",
		values,
		as_dict=True,
	)
	return [(row.registrar_type, row.registrar) for row in rows if not row.manual]


def _signature(doctype, name) -> list:
	rows = frappe.get_all(
		LEDGER_ENTRY, filters={"registrar_type": doctype, "registrar": name},
		fields=["account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "rule_code",
			*(f"subconto_{side}_{slot}" for side in ("dr", "cr") for slot in (1, 2, 3))],
		order_by="line_no", ignore_permissions=True,
	)
	return sorted(repr(sorted(row.items())) for row in rows)


def restore(organization, date_from, date_to=None) -> int:
	"""Перепровести проводки документів з партіями від `date_from` по черзі; повертає кількість документів, проводки
	яких змінилися."""
	from beeone_app.ledger.entry_writer import write_entries
	from beeone_app.ledger.postings import engine
	from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

	changed = 0
	for doctype, name in documents(organization, date_from, date_to):
		if not frappe.db.exists(doctype, name):
			continue
		doc = frappe.get_doc(doctype, name)
		if int(doc.get("docstatus") or 0) != 1 or not engine._has_any_rules(doctype) or not ledger_cost_on_posting(doc):
			continue
		before = _signature(doctype, name)
		write_entries(doc, engine.ledger_entries(doc))
		if _signature(doctype, name) != before:
			changed += 1
	return changed


@frappe.whitelist()
def restore_sequence(organization, date_from, date_to=None) -> dict:
	"""Команда «Відновити послідовність»: партії бухобліку організації від дати (документ заднім числом)."""
	frappe.has_permission("Ledger Period Closing", "create", throw=True)
	if not organization or not date_from:
		frappe.throw(_("Вкажіть організацію і дату"))
	return {"changed": restore(organization, date_from, date_to)}
