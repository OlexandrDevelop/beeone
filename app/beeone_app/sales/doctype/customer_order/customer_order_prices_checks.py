# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: save checks of the header — contract, rate, discount card (PRD-021).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Договір», «Курс і Кратність», «Дисконтна картка»,
«Перевірки при записі і проведенні»). The currency of the contract is checked on post (PRD-027).
"""

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check

CONTRACT_KIND = "with_customer"


def _counterparty_title(name):
    return (frappe.db.get_value("Counterparty", name, "counterparty_name") if name else None) or name or ""


@save_check
def check_contract_belongs(doc):
    contract = pricing._get(doc, "contract")
    if not contract:
        return
    values = frappe.db.get_value(
        "Counterparty Contract",
        contract,
        ["contract_name", "counterparty", "organization", "contract_kind"],
        as_dict=True,
    )
    if not values:
        return
    belongs = (
        values.counterparty == pricing._get(doc, "counterparty")
        and values.organization == pricing._get(doc, "organization")
        and values.contract_kind == CONTRACT_KIND
    )
    if not belongs:
        frappe.throw(
            f"Договір „{values.contract_name or contract}“ не належить контрагенту "
            f"„{_counterparty_title(pricing._get(doc, 'counterparty'))}“"
        )


@save_check
def check_rate_positive(doc):
    if not pricing._dec(pricing._get(doc, "exchange_rate")) > 0 or not pricing._dec(
        pricing._get(doc, "exchange_multiplicity")
    ) > 0:
        frappe.throw("Курс і кратність мають бути більшими за нуль")


@save_check
def check_discount_card_owner(doc):
    card = pricing._get(doc, "discount_card")
    if not card:
        return
    title, owner = frappe.db.get_value("Discount Card", card, ["title", "owner_counterparty"])
    if owner and owner != pricing._get(doc, "counterparty"):
        frappe.throw(
            f"Дисконтна картка „{title or card}“ не належить контрагенту "
            f"„{_counterparty_title(pricing._get(doc, 'counterparty'))}“"
        )
