# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «CRM» (crm)."""

import string

try:
    from beeone_app.tests.factories import make_tag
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

    from beeone_app.crm.doctype.lead_stage.lead_stage import LeadStage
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

    from beeone_app.crm.doctype.lead_source.lead_source import LeadSource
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

    from beeone_app.crm.doctype.mailing_opt_out.mailing_opt_out import MailingOptOut
    return MailingOptOut(defaults)


def make_task_entry(**values):
    """Factory for creating a Task Entry document with valid defaults."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    subject = values.pop("subject", values.pop("title", f"Task {tag}"))
    due_date = values.pop("due_date", "2026-11-20 18:00:00")
    posting_date = values.pop("posting_date", "2026-11-15 09:00:00")
    assignee = values.pop("assignee", values.pop("assigned_to", "EMP-001"))
    author_employee = values.pop("author_employee", "EMP-002")
    priority = values.pop("priority", "normal")
    if priority == "medium":
        priority = "normal"
    state = values.pop("state", values.pop("status", "new"))
    if state == "open":
        state = "new"
    elif state == "completed":
        state = "done"

    defaults = {
        "doctype": "Task Entry",
        "subject": subject,
        "posting_date": posting_date,
        "due_date": due_date,
        "assignee": assignee,
        "author_employee": author_employee,
        "priority": priority,
        "state": state,
        "remind_before": 60,
    }
    defaults.update(values)
    for obsolete in ("title", "status", "assigned_to", "source_document", "deletion_mark"):
        defaults.pop(obsolete, None)

    if frappe and hasattr(frappe, "get_doc"):
        try:
            from beeone_app.crm.doctype.task_entry.task_entry import _ensure_employee_stub
            _ensure_employee_stub()
        except Exception:
            pass
        try:
            doc = frappe.get_doc(defaults)
        except ImportError:
            return defaults
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.crm.doctype.task_entry.task_entry import TaskEntry
    return TaskEntry(defaults)


def make_crm_event(**values):
    """Factory for a CRM Event: a new counterparty and employee, a future meeting, a unique subject."""
    from beeone_app.tests.factories import make
    from beeone_app.tests.factories.payroll import make_employee

    defaults = {
        "doctype": "CRM Event",
        "event_kind": "meeting",
        "state": "planned",
        "subject": f"Event {make_tag(8)}",
        "start_at": "2030-05-20 10:00:00",
        "end_at": "2030-05-20 10:30:00",
    }
    defaults.update(values)
    if not defaults.get("counterparty") and not defaults.get("lead"):
        defaults["counterparty"] = make("Counterparty").name
    if not defaults.get("responsible"):
        defaults["responsible"] = make_employee().name
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_lead(**values):
    """Factory for a Lead: a new source, stage and working employee, a unique name and e-mail (not unique by contract)."""
    from beeone_app.payroll.employee_history import refresh_current_fields
    from beeone_app.tests.factories.payroll import make_working_employee

    tag = make_tag(8)
    defaults = {
        "doctype": "Lead",
        "lead_name": f"Lead {tag}",
        # a lead has a phone or an e-mail: «Вкажіть телефон або e-mail ліда» (CRM checks on save)
        "main_email": f"lead-{tag}@example.test",
    }
    defaults.update(values)
    if not defaults.get("source"):
        defaults["source"] = make_lead_source().name
    if not defaults.get("stage"):
        defaults["stage"] = make_lead_stage().name
    if not defaults.get("responsible"):
        # «Відповідальний не працює: співробітник звільнений або не прийнятий»: a hired employee (its card state)
        employee = make_working_employee().name
        refresh_current_fields(employee)
        defaults["responsible"] = employee
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
