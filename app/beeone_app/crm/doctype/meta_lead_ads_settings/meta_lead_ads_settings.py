# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""DocType «Підключення Facebook / Instagram Lead Ads» (T-2795): secrets of a Meta app, the page, the mapping of a Meta form."""

import secrets

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.crm.doctype.lead_capture_form.lead_capture_form import check_routing
from beeone_app.crm import lead_capture_meta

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
        if self.mode == "central":
            # T-2812: the keys of the one Meta app of BeeOne are in the admin; the page comes only from «Підключити Facebook»
            if self.has_value_changed("mode") and not lead_capture_meta.central_available():
                frappe.throw(_("Підключення через BeeOne потребує ключа встановлення BeeOne"))
            if self.page_id and frappe.db.exists("Meta Lead Ads Settings", {
                    "mode": "central", "page_id": self.page_id, "name": ["!=", self.name or ""]}):
                frappe.throw(_("Сторінку {0} уже підключено в іншому підключенні").format(self.page_name or self.page_id))
            self.callback_url = None
            return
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
        self.set_onload("central_available", lead_capture_meta.central_available())


@frappe.whitelist(methods=["POST"])
def send_test_lead(name):
    """«Надіслати тестову заявку» (emulator mode): a signed webhook of the emulated Meta, taken as a real one."""
    from beeone_app.crm import lead_capture_meta as meta

    doc = frappe.get_doc("Meta Lead Ads Settings", name)
    doc.check_permission("write")
    if doc.mode == "central":
        return meta.emulate_central(doc)
    if doc.mode != "emulator":
        frappe.throw(_("Тестова заявка можлива лише в режимі емулятора"))
    return meta.emulate_delivery(doc)


# ---- «Підключити Facebook» (T-2812): the login of Meta and the choice of the page run in the admin of BeeOne ----

def _writable(name):
    doc = frappe.get_doc("Meta Lead Ads Settings", name)
    doc.check_permission("write")
    return doc


def card_url(name):
    from urllib.parse import quote

    return frappe.utils.get_url("/desk/meta-lead-ads-settings/" + quote(name))


@frappe.whitelist(methods=["POST"])
def connect_start(name):
    """The address of the login of Meta; the browser comes back to this card with `meta_page` (or `meta_error`)."""
    from beeone_app.crm import lead_capture_meta as meta

    doc = _writable(name)
    if doc.mode == "live":
        frappe.throw(_("Підключення з власними ключами (live): кнопка «Підключити Facebook» для нього не діє"))
    return meta.admin_call("start", {"return_url": card_url(doc.name), "connection": doc.name})


@frappe.whitelist(methods=["POST"])
def connect_finish(name, page_id):
    """The page chosen in the admin: checked with the admin (not taken from the address) and kept in the card."""
    from beeone_app.crm import lead_capture_meta as meta

    doc = _writable(name)
    page = next((p for p in meta.admin_call("pages").get("pages") or [] if str(p.get("page_id")) == str(page_id)), None)
    if not page:
        frappe.throw(_("Сторінку не підключено цим сайтом"))
    doc.update({"mode": "central", "is_active": 1, "page_id": page["page_id"], "page_name": page.get("page_name"),
                "connected_on": page.get("connected_on") or frappe.utils.now_datetime()})
    doc.save()
    return {"page_id": doc.page_id, "page_name": doc.page_name, "connected_on": doc.connected_on}


@frappe.whitelist(methods=["POST"])
def disconnect(name):
    """«Відключити»: the admin unsubscribes the page and forgets its token; the card keeps its settings."""
    from beeone_app.crm import lead_capture_meta as meta

    doc = _writable(name)
    if doc.mode != "central" or not doc.page_id:
        frappe.throw(_("Сторінку не підключено"))
    # 404: the admin no longer has the page for this site (disconnected there): the card is cleared anyway
    meta.admin_call("disconnect", {"page_id": doc.page_id}, missing_ok=True)
    doc.update({"page_id": None, "page_name": None, "connected_on": None})
    doc.save()
    return {"ok": True}
