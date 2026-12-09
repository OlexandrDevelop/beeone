"""Субконто «Партії» рахунків запасів, як «Партии» плану рахунків 1С УТП (docs/бухоблік/партії-запасів-бухобліку.md).

Створює вид субконто `batch` і додає його останнім (третім) субконто рахункам запасів `BATCH_ACCOUNTS` (281, 201, 26, …).
Рахунок, у якого вже три субконто (152 / 153 і субрахунки: «Необоротні активи», «Номенклатура», «Склади»), не змінюється.
Наявні проводки не змінюються: слот «Партії» в них порожній («<не заповнено>») — історію 1С заповнює
`beeone_app.patches.ledger_batch_history`, нові проводки отримують партію при проведенні. Повторюваний.
"""

import frappe

from beeone_app.ledger.data.subconto_kinds import BATCH_ACCOUNTS

BATCH = "batch"
MAX_SUBCONTO = 3


def execute():
	from beeone_app.ledger.install import install_subconto_kinds

	install_subconto_kinds()
	if not frappe.db.exists("Subconto Kind", BATCH):
		return {"added": [], "full": []}
	added, full = [], []
	for code in BATCH_ACCOUNTS:
		if not frappe.db.exists("Ledger Account", code):
			continue
		doc = frappe.get_doc("Ledger Account", code)
		kinds = [row.subconto_kind for row in doc.subconto]
		if BATCH in kinds:
			continue
		if len(kinds) >= MAX_SUBCONTO:
			full.append(code)
			continue
		# предвизначений рахунок форма не змінює: оновлення плану рахунків — напряму, рядком після наявних
		frappe.get_doc({"doctype": "Ledger Account Subconto", "parent": code, "parenttype": "Ledger Account",
			"parentfield": "subconto", "idx": len(kinds) + 1, "subconto_kind": BATCH, "turnover_only": 0}).db_insert()
		frappe.clear_document_cache("Ledger Account", code)
		added.append(code)
	return {"added": added, "full": full}
