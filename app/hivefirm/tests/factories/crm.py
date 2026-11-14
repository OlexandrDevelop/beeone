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


def make_lead_source(**values):
    """Factory for creating a Lead Source with a unique title."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Lead Source",
        "name": f"lead_source_{tag}",
        "title": f"Lead Source {tag}",
        "channel_type": "web",
        "comment": "",
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        try:
            doc = frappe.get_doc(defaults)
        except ImportError:
            # Keep factory data usable before the site's DocType metadata is migrated.
            return defaults
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.crm.doctype.lead_source.lead_source import LeadSource
    return LeadSource(defaults)


def make_mailing_opt_out(**values):
    """Factory for creating a Mailing Opt Out record with unique channel_value."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Mailing Opt Out",
        "name": f"optout_{tag}",
        "channel_value": f"user_{tag}@example.com",
        "channel_type": "email",
        "opt_out_date": "2026-11-14",
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        try:
            doc = frappe.get_doc(defaults)
        except ImportError:
            return defaults
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.crm.doctype.mailing_opt_out.mailing_opt_out import MailingOptOut
    return MailingOptOut(defaults)

