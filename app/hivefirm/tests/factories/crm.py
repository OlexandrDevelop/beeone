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
    title = values.pop("title", f"Lead Stage {tag}")
    sort_order = values.pop("sort_order", values.pop("stage_order", 1))
    stage_kind = values.pop("stage_kind", values.pop("stage_type", "open"))
    if stage_kind == "in_progress":
        stage_kind = "open"

    defaults = {
        "doctype": "Lead Stage",
        "code": f"LS{tag[:5]}",
        "name": title,
        "title": title,
        "stage_kind": stage_kind,
        "sort_order": sort_order,
        "probability": 10.0 if stage_kind == "open" else (100.0 if stage_kind == "won" else 0.0),
        "color": "#1e88e5",
        "is_inactive": 0,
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
        "title": f"Lead Source {tag}",
        "description": values.get("description") or values.get("comment") or "",
        "monthly_cost": 0,
        "is_inactive": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        meta = frappe.get_meta("Lead Source")
        fieldnames = {f.fieldname for f in meta.fields}
        for obsolete in ("channel_type", "comment"):
            if obsolete not in fieldnames and obsolete in defaults:
                defaults.pop(obsolete, None)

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
    """Factory for creating a Mailing Opt Out record with unique address."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    channel = values.get("channel") or values.get("channel_type") or "email"
    address = values.get("address") or values.get("channel_value") or f"user_{tag}@example.com"
    opted_out_at = values.get("opted_out_at") or values.get("opt_out_date") or "2026-11-14 12:00:00"
    source = values.get("source") or "manual"

    defaults = {
        "doctype": "Mailing Opt Out",
        "channel": channel,
        "address": address,
        "opted_out_at": opted_out_at,
        "source": source,
        "comment": values.get("comment", ""),
    }
    defaults.update(values)
    defaults["channel"] = channel
    defaults["address"] = address
    defaults["opted_out_at"] = opted_out_at
    defaults["source"] = source

    if frappe and hasattr(frappe, "get_doc") and hasattr(frappe, "__file__"):
        meta = frappe.get_meta("Mailing Opt Out")
        fieldnames = {f.fieldname for f in meta.fields}
        for obsolete in ("channel_value", "channel_type", "opt_out_date", "counterparty", "counterparty_type"):
            if obsolete not in fieldnames and obsolete in defaults:
                defaults.pop(obsolete, None)

        try:
            doc = frappe.get_doc(defaults)
        except ImportError:
            return defaults
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.crm.doctype.mailing_opt_out.mailing_opt_out import MailingOptOut
    return MailingOptOut(defaults)
