# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Counterparty codes: algorithm A2 (EDRPOU / RNOKPP / ITN checks, duplicate warnings)."""

import frappe
from frappe import _

from beeone_app.core.localization import validate_edrpou, validate_rnokpp


def _digits(value: str, length: int) -> bool:
    return len(value) == length and value.isascii() and value.isdigit()


def _passes(validator, code: str) -> bool:
    """Run a FND-009 validator without leaving its frappe.throw text in the message log."""
    log = getattr(frappe.local, "message_log", None)
    size = len(log) if log is not None else 0
    try:
        validator(code)
        return True
    except Exception:
        return False
    finally:
        log = getattr(frappe.local, "message_log", None)
        if log is not None and len(log) > size:
            del log[size:]


def check_codes(doc) -> list[str]:
    """Errors of A2 for the element: edrpou by the kind, itn by length.

    A 12-digit ITN has no checksum check: FND-009 has no VAT-payer ITN algorithm
    and the tax service does not publish one (task decision).
    """
    errors = []
    edrpou = (doc.get("edrpou") or "").strip()
    if edrpou:
        if doc.get("counterparty_kind") == "legal_entity":
            if not (_digits(edrpou, 8) and _passes(validate_edrpou, edrpou)):
                errors.append(_("Код ЄДРПОУ „{0}“ некоректний").format(edrpou))
        elif not (_digits(edrpou, 10) and _passes(validate_rnokpp, edrpou)):
            errors.append(_("РНОКПП „{0}“ некоректний").format(edrpou))
    itn = (doc.get("itn") or "").strip()
    if itn:
        ok = _digits(itn, 12) or (_digits(itn, 10) and _passes(validate_rnokpp, itn))
        if not ok:
            errors.append(_("ІПН „{0}“ некоректний").format(itn))
    return errors


def own_organization_of(counterparty: str | None) -> str | None:
    """The organization whose `own_counterparty` is the counterparty (None if there is none)."""
    if not counterparty or not frappe.get_meta("Organization").has_field("own_counterparty"):
        return None
    return frappe.db.get_value("Organization", {"own_counterparty": counterparty}, "name")


def extra_warnings(doc, field: str, found: dict) -> list[str]:
    """Extra explanations of a code duplicate: the counterparty represents our organization (KNT-026)."""
    organization = own_organization_of(doc.name)
    if not organization:
        return []
    return [_("Контрагент представляє нашу організацію „{0}“").format(organization)]


def _others(doc, field: str, value: str, ci: bool = False) -> list[dict]:
    column = "lower(counterparty_name)" if ci else field
    param = value.lower() if ci else value
    return frappe.db.sql(
        f"""select name, counterparty_name, edrpou from `tabCounterparty`
        where {column} = %(value)s and coalesce(deletion_mark, 0) = 0
        and coalesce(is_group, 0) = 0 and name != %(name)s order by name""",
        {"value": param, "name": doc.name or ""},
        as_dict=True,
    )


def code_warnings(doc) -> list[str]:
    """Warnings of A2 (the save is not blocked): duplicates and a missing EDRPOU."""
    messages = []
    for field in ("edrpou", "itn"):
        value = (doc.get(field) or "").strip()
        if not value:
            continue
        for found in _others(doc, field, value):
            messages.append(_("Контрагент з таким кодом уже існує: „{0}“").format(found.counterparty_name))
            messages.extend(extra_warnings(doc, field, found))
    name = (doc.get("counterparty_name") or "").strip()
    if name:
        for found in _others(doc, "counterparty_name", name, ci=True):
            messages.append(
                _("Контрагент з найменуванням „{0}“ уже існує (код {1})").format(name, found.name)
            )
    if (
        doc.get("counterparty_kind") == "legal_entity"
        and (doc.get("is_customer") or doc.get("is_supplier"))
        and not (doc.get("edrpou") or "").strip()
    ):
        messages.append(_("Не заповнено код ЄДРПОУ"))
    return messages
