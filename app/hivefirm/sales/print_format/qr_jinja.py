# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Jinja method `qr` for the print forms of sales documents that are opened by the standard print view."""

import frappe
from frappe.beeone import qr as beeone_qr


def qr(data):
    """Data URI of the QR code of `data` in UTF-8 (the payload of NBU has Ukrainian text; BCD charset 1 is UTF-8)."""
    from pyqrcode import create

    payload = beeone_qr._payload(data)
    try:
        code = create(payload, encoding="utf-8")
    except ValueError:
        frappe.throw(frappe._("QR code data is too long"), frappe.ValidationError)
    return beeone_qr._render_png(code, beeone_qr._scale(beeone_qr.DEFAULT_SCALE))
