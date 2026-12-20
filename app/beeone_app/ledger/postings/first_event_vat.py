# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ПДВ першої події в оплатах — як у 1С УТП (T-2717, docs/пдв/перша-подія-1С.md, vat/first_event_1c.py).

- ОП-ПДВ-1 (Надходження на рахунок / Надходження в касу / Операція з платіжною карткою, «Оплата від покупця»): оплата, що є першою подією (частина
  понад неоплачене відвантаження угоди), — Дт 6431 Кт 6432 на її ПДВ.
- ОП-ПДВ-2 (Списання з рахунку / Видаток з каси, «Оплата постачальнику»): Дт 6442 Кт 6441 на ПДВ першої події.
Лише для платника ПДВ і плану рахунків із субрахунками 1С (6431/6432, 6441/6442).
"""

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c

SALES = ("Bank Receipt", "Cash Receipt", "Card Payment")  # оплата карткою — така сама перша подія (ПКУ п. 187.1)
PURCHASES = ("Bank Payment", "Cash Payment")


def _entries(doc, dr, cr, content):
	from beeone_app.vat import first_event_1c as fe

	if not (frappe.db.exists("Ledger Account", dr) and frappe.db.exists("Ledger Account", cr)):
		return []
	vat = fe.payment_first_vat(doc)
	if vat <= 0:
		return []
	document = (doc.doctype, doc.name)
	return [{
		"dr": dr, "dr_subconto": c.lenient(dr, counterparty=doc.get("counterparty"), settlement_document=document),
		"cr": cr, "cr_subconto": c.lenient(cr, counterparty=doc.get("counterparty"), settlement_document=document),
		"amount": vat, "content": content,
	}]


def _sale(ctx: PostingContext) -> bool:
	return c.kind(ctx.doc) == "customer_payment" and c.payer(ctx.doc)


def _purchase(ctx: PostingContext) -> bool:
	return c.kind(ctx.doc) == "supplier_payment" and c.payer(ctx.doc)


for _doctype in SALES:
	@rule("ОП-ПДВ-1", _doctype, when=_sale)
	def rule_op_vat_1(ctx: PostingContext) -> list[dict]:
		return _entries(ctx.doc, "6431", "6432", "ПДВ першої події: оплата покупця")

for _doctype in PURCHASES:
	@rule("ОП-ПДВ-2", _doctype, when=_purchase)
	def rule_op_vat_2(ctx: PostingContext) -> list[dict]:
		return _entries(ctx.doc, "6442", "6441", "ПДВ першої події: оплата постачальнику")
