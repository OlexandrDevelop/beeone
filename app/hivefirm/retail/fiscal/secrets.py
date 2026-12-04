# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Secrets of Fiscal Device Setting (ROZ-023): server-only access, masking of texts and dicts.

Single source of truth: docs/роздріб/фіскальні-пристрої.md.
Password fields are encrypted by the Frappe Password mechanism (__Auth); nothing here is whitelisted.
"""

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password

DOCTYPE = "Fiscal Device Setting"
PASSWORD_FIELDS = ("license_key", "provider_password", "device_password")
SECRET_FIELDS = PASSWORD_FIELDS + ("provider_login",)
MASKED = "***"


def get_secret(name, fieldname):
    """Return the decrypted value of a secret; only for server code, never inside an HTTP request."""
    if getattr(frappe.local, "request", None):
        frappe.throw(_("Secrets of a fiscal device are not available through the API"), frappe.PermissionError)
    return get_decrypted_password(DOCTYPE, name, fieldname, raise_exception=False)


def _secret_values(name):
    values = []
    for fieldname in PASSWORD_FIELDS:
        values.append(get_decrypted_password(DOCTYPE, name, fieldname, raise_exception=False))
    values.append(frappe.db.get_value(DOCTYPE, name, "provider_login"))
    # longest first so that a secret containing another one is replaced whole
    return sorted({v for v in values if v and isinstance(v, str)}, key=len, reverse=True)


def strip_secrets(text, name):
    """Replace the license key, password and login of the device in the text with ***."""
    if not text:
        return text
    for value in _secret_values(name):
        text = text.replace(value, MASKED)
    return text


def public_dict(doc):
    """Dict of the document without the secret fields (for logs and responses)."""
    data = doc.as_dict()
    for fieldname in PASSWORD_FIELDS:
        data.pop(fieldname, None)
    return data
