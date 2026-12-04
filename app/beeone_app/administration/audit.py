# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Records of the administration service processing in the platform Activity Log.

Source: docs/адміністрування/журнал-реєстрації.md ("Що пишеться в журнал"): a service
processing is written with an empty `operation`, the full description in `subject`
and `content`, the status Success / Failed.
"""

import frappe


def log_event(subject: str, content: str = "", status: str = "Success", reference_doctype: str | None = None, reference_name: str | None = None):
    """Write one record of a service processing; a failure of the log never breaks the processing."""
    try:
        doc = frappe.get_doc(
            {
                "doctype": "Activity Log",
                "subject": (subject or "")[:140],
                "content": content,
                "status": status,
                "user": frappe.session.user,
                "reference_doctype": reference_doctype,
                "reference_name": reference_name,
            }
        )
        doc.flags.ignore_permissions = True
        doc.insert()
        return doc
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Administration activity log")
        return None
