# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «CRM» (crm)."""

import string

try:
    from hivefirm.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random
    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_lead_stage(**values):
    """Фабрика для створення запису Lead Stage з унікальною назвою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Lead Stage",
        "name": f"lead_stage_{tag}",
        "title": f"Lead Stage {tag}",
        "stage_order": 1,
        "stage_type": "in_progress",
        "color": "#1e88e5",
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.crm.doctype.lead_stage.lead_stage import LeadStage
    doc = LeadStage(defaults)
    return doc
