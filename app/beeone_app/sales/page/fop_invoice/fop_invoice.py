# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Page «Виставити рахунок» (mode «ФОП»): the access and the entry points; the work is done by beeone_app.sales.fop_invoice."""

import frappe
from frappe.utils import cstr

from beeone_app.sales.fop_invoice import (  # noqa: F401
    create_act,
    create_invoice,
    defaults,
    find_counterparties,
    get_state,
    send_invoice,
    share_link,
)

DRAFT_KEY = "fop_ai_invoice:{user}:{key}"  # the draft of the AI assistant (beeone_app.ai.fop.fop_prepare_invoice)
DRAFT_TTL = 1800


@frappe.whitelist()
def take_draft(key) -> dict:
    """The draft prepared by the assistant for the current user, read once: the key is deleted. Empty for any other user
    or a key that is unknown or has expired. The page fills the form; the user checks and saves the invoice himself."""
    if not frappe.has_permission("Sales Invoice for Payment", "create"):
        return {}
    cache_key = DRAFT_KEY.format(user=frappe.session.user, key=cstr(key).strip()[:64])
    draft = frappe.cache.get_value(cache_key)
    if not draft:
        return {}
    frappe.cache.delete_value(cache_key)
    return draft
