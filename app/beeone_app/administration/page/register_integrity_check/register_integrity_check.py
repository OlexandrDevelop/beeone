# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

ADMIN_ROLES = {"Administrator", "System Manager"}
READ_ROLES = ADMIN_ROLES | {"Бухгалтер-обліковець"}
MAX_ROWS = 200


def _roles() -> set[str]:
    return set(frappe.get_roles(frappe.session.user))


def _check_permission(fix: bool) -> None:
    allowed = ADMIN_ROLES if fix else READ_ROLES
    if frappe.session.user == "Administrator" or _roles() & allowed:
        return
    frappe.throw(_("Недостатньо прав для перевірки регістрів"), exc=frappe.PermissionError)


def _parse_month(value: str | None):
    from frappe.beeone.registers.check import parse_month

    if not value:
        return None
    try:
        month = parse_month(value)
    except frappe.ValidationError:
        month = None
    if month is None:
        frappe.throw(_("Місяць має вигляд РРРР-ММ: {0}").format(value))
    if month > getdate(nowdate()):
        frappe.throw(_("Місяць не може бути пізнішим за поточний: {0}").format(value))
    return month


def _closure_active() -> bool:
    from frappe.beeone.period_closure import CLOSURE_FLAG

    return bool(frappe.flags.get(CLOSURE_FLAG))


@frappe.whitelist()
def get_registers() -> list[str]:
    """Registers available for the check, from the platform metadata."""
    _check_permission(False)
    from frappe.beeone.registers.meta import register_doctypes

    return sorted(register_doctypes())


@frappe.whitelist()
def run_check(register: str | None = None, from_month: str | None = None, fix_totals: Any = 0) -> dict[str, Any]:
    """Run the platform register check; with `fix_totals` rebuild the totals tables first."""
    fix = bool(cint(fix_totals))
    _check_permission(fix)
    month = _parse_month(from_month)

    from frappe.beeone.registers.check import check_registers
    from frappe.beeone.registers.meta import register_doctypes

    if register and register not in register_doctypes():
        frappe.throw(_("Регістр „{0}“ не існує").format(register), exc=frappe.DoesNotExistError)
    if fix and _closure_active():
        frappe.throw(_("Під час закриття місяця виправлення підсумків заборонене"))

    result = check_registers(register or None, month, fix=fix)
    issues = [
        {"register": i.register, "check": i.check, "subject": i.subject, "detail": i.detail}
        for i in result["issues"]
    ]
    from beeone_app.administration.audit import log_event

    log_event(
        _("Перевірка регістрів: результат"),
        _("Перевірено регістрів: {0}; розбіжностей: {1}; виправлено підсумків: {2}").format(
            len(result["checked"]) if isinstance(result["checked"], (list, tuple, set)) else result["checked"],
            len(issues),
            len(result["fixed"]) if isinstance(result["fixed"], (list, tuple, set)) else result["fixed"],
        ),
        status="Failed" if issues else "Success",
    )
    return {
        "checked": result["checked"],
        "skipped": result["skipped"],
        "fixed": result["fixed"],
        "issues": issues,
        "issue_count": len(issues),
        "has_issues": 1 if issues else 0,
    }
