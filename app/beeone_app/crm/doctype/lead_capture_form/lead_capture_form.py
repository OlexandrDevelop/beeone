# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""DocType «Форма заявок» (T-2795): the token, the allowed domains, the distribution of leads, the code to paste into a site."""

import re
import secrets

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.crm import lead_capture_embed as embed
from beeone_app.crm.lead_capture import host_of


def check_routing(doc):
    """The same rules of the distribution for a form and for a Meta connection."""
    if doc.get("source") and frappe.db.get_value("Lead Source", doc.source, "is_inactive"):
        frappe.throw(_("Джерело залучення „{0}“ неактивне").format(doc.source))
    if doc.distribution == "round_robin":
        employees = [row.employee for row in doc.get("assignees") or []]
        if not employees:
            frappe.throw(_("Додайте співробітників для розподілу по черзі"))
        if len(set(employees)) != len(employees):
            frappe.throw(_("Співробітник указаний двічі"))
    elif not doc.get("responsible"):
        frappe.throw(_("Вкажіть відповідального"))
    if not 1 <= int(doc.get("task_hours") or 0) <= 720:
        frappe.throw(_("Термін задачі — від 1 до 720 годин"))
    seen = set()
    for row in doc.get("field_map") or []:
        row.incoming = (row.incoming or "").strip()
        key = row.incoming.lower()
        if key in seen:
            frappe.throw(_("Поле „{0}“ у відповідності вказане двічі").format(row.incoming))
        seen.add(key)


def normalize_domains(text):
    """One domain per line: no scheme, path or port; `*.example.com` stays a wildcard."""
    result = []
    for entry in re.split(r"[\s,;]+", (text or "").strip().lower()):
        if not entry:
            continue
        wildcard = entry.startswith("*.")
        host = host_of(entry[2:] if wildcard else entry)
        if not host:
            frappe.throw(_("Невірний домен: {0}").format(entry))
        item = ("*." if wildcard else "") + host
        if item not in result:
            result.append(item)
    return "\n".join(result)


class LeadCaptureForm(Document):
    def before_insert(self):
        self.token = secrets.token_urlsafe(24)

    def validate(self):
        check_routing(self)
        self.allowed_domains = normalize_domains(self.allowed_domains)
        if not self.token:
            self.token = secrets.token_urlsafe(24)
        # the code is computed on load, never stored
        self.endpoint_url = self.embed_script = self.embed_html = None

    def onload(self):
        self.set_onload("embed", {"endpoint_url": embed.endpoint_url(), "script": embed.script_code(self.token),
                                  "html": embed.html_code(self.token)})
        self.endpoint_url = embed.endpoint_url()
        self.embed_script = embed.script_code(self.token)
        self.embed_html = embed.html_code(self.token)


@frappe.whitelist(methods=["POST"])
def regenerate_token(name):
    """«Новий ключ»: the old code stops working at once."""
    doc = frappe.get_doc("Lead Capture Form", name)
    doc.check_permission("write")
    doc.token = secrets.token_urlsafe(24)
    doc.save()
    return doc.token
