# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""DocType «Підключення Facebook / Instagram Lead Ads» (T-2795): secrets of a Meta app, the page, the mapping of a Meta form."""

import secrets

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.crm.doctype.lead_capture_form.lead_capture_form import check_routing

METHOD = "/api/method/beeone_app.crm.lead_capture_meta.webhook"


class MetaLeadAdsSettings(Document):
    SECRETS = (("app_secret", "Секрет застосунку Meta"), ("verify_token", "Токен перевірки"),
               ("page_access_token", "Токен доступу сторінки"))

    def _has_secret(self, field):
        """A typed value (a masked one means «unchanged») or the stored one."""
        typed = self.get(field)
        if typed and set(typed) != {"*"}:
            return True
        return bool(not self.is_new() and self.get_password(field, raise_exception=False))

    def validate(self):
        check_routing(self)
        for field, label in self.SECRETS:
            if self._has_secret(field):
                continue
            if self.mode == "emulator":
                # the emulator needs no key of Meta: its own random secrets sign its own webhook
                self.set(field, secrets.token_urlsafe(24))
            elif self.is_active:
                frappe.throw(_("Для режиму «live» заповніть: {0}").format(_(label)))
        self.callback_url = None

    def onload(self):
        self.callback_url = frappe.utils.get_url().rstrip("/") + METHOD


@frappe.whitelist(methods=["POST"])
def send_test_lead(name):
    """«Надіслати тестову заявку» (emulator mode): a signed webhook of the emulated Meta, taken as a real one."""
    from beeone_app.crm import lead_capture_meta as meta

    doc = frappe.get_doc("Meta Lead Ads Settings", name)
    doc.check_permission("write")
    if doc.mode != "emulator":
        frappe.throw(_("Тестова заявка можлива лише в режимі емулятора"))
    return meta.emulate_delivery(doc)
