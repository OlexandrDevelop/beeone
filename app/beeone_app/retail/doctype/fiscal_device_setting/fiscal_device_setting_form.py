# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form behaviour of Fiscal Device Setting (ROZ-020).

Single source of truth: docs/роздріб/фіскальні-пристрої.md (Поведінка полів).
"""

import frappe
from frappe import _
from frappe.utils import today

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Fiscal Device Setting"
DEFAULT_OFFLINE_LIMIT_HOURS = 36
PROVIDER_LABELS = {
    "checkbox": "Checkbox",
    "vchasno_kasa": "Вчасно.Каса",
    "dps_prro": "ДПС ПРРО",
    "emulator": "Емулятор",
    "mg_helpmicro": "Апаратний РРО MG (Хелп Мікро)",
}
# credential fields used only by some providers
PROVIDER_CREDENTIALS = {
    "checkbox": ("provider_login", "provider_password", "license_key"),
    "vchasno_kasa": ("license_key",),
    "dps_prro": ("kep_setting",),
    "emulator": (),
}
ALL_CREDENTIALS = ("provider_login", "provider_password", "license_key", "kep_setting")


def _offline_limit_hours():
    """The latest global Tax Parameter prro_offline_limit_hours valid up to today, else 36."""
    rows = frappe.get_all(
        "Tax Parameter",
        filters={"parameter": "prro_offline_limit_hours", "valid_from": ["<=", today()]},
        or_filters=[["organization", "is", "not set"]],
        fields=["value", "organization"],
        order_by="valid_from desc, creation desc",
        limit=5,
    )
    for row in rows:
        if not row.organization and row.value:
            return int(float(row.value))
    return DEFAULT_OFFLINE_LIMIT_HOURS


def _single_kep_setting(organization):
    if not organization:
        return None
    names = frappe.get_all("Reporting Setting", filters={"organization": organization}, pluck="name", limit=2)
    return names[0] if len(names) == 1 else None


def _fill_title(doc):
    if doc.get("title") and not doc.get("_title_auto"):
        return
    if doc.provider and doc.fiscal_number:
        doc.title = f"{PROVIDER_LABELS.get(doc.provider, doc.provider)} {doc.fiscal_number}"
        doc._title_auto = 1


@on_create(DOCTYPE)
def create_setting(doc):
    doc.code = None
    doc.allow_offline = 0
    doc.test_mode = 0
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        doc.organization = organization


@on_copy(DOCTYPE)
def copy_setting(doc, source):
    doc.name = None
    doc.code = None
    for fieldname in ("fiscal_number", "serial_number", "license_key", "provider_password", "connection_state", "last_check", "device_address", "device_password", "agent_id"):
        doc.set(fieldname, None)
    doc.title = (source.get("title") or "") + _(" (копія)")


@on_change(DOCTYPE, "provider")
def change_provider(doc, row=None):
    keep = PROVIDER_CREDENTIALS.get(doc.provider, ())
    foreign = [f for f in ALL_CREDENTIALS if f not in keep and doc.get(f)]
    if foreign:
        confirm(_("Облікові дані іншого провайдера буде видалено"), key="foreign_credentials")
        for fieldname in foreign:
            doc.set(fieldname, None)
    if doc.provider == "emulator":
        doc.test_mode = 1
    _fill_title(doc)


@on_change(DOCTYPE, "fiscal_number")
def change_fiscal_number(doc, row=None):
    _fill_title(doc)


@on_change(DOCTYPE, "organization")
def change_organization(doc, row=None):
    doc.kep_setting = _single_kep_setting(doc.organization) if doc.provider == "dps_prro" else None


@on_change(DOCTYPE, "allow_offline")
def change_allow_offline(doc, row=None):
    if int(doc.get("allow_offline") or 0):
        doc.offline_limit_hours = _offline_limit_hours()
    else:
        doc.offline_limit_hours = None


@choice(DOCTYPE, "provider")
def provider_choice(doc, row=None):
    """The emulator is offered only in a test database (developer mode)."""
    allowed = list(PROVIDER_LABELS)
    if not frappe.conf.developer_mode:
        allowed.remove("emulator")
    return {"provider": allowed}
