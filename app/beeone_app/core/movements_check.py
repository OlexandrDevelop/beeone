# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Data check «a posted document always has movements» (docs/бухоблік/проводки-документів.md, А1б).

bench --site <site> execute beeone_app.core.movements_check.run

Every posted document (docstatus = 1) of a submittable HiveFirm DocType that declares registers in Document Movements
must have at least one row in one of them (the registers of the document, Ledger Entry included). DocTypes that declare
no registers are the documents without movements (NO_MOVEMENTS of beeone_app/tests/test_movements_guard.py) and are not
checked. The check only reads.
"""

import frappe
from frappe.beeone.registers import meta as reg_meta

CHUNK = 1000


def _doctypes() -> list[str]:
    modules = frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")
    return sorted(
        frappe.get_all("DocType", filters={"is_submittable": 1, "custom": 0, "module": ["in", modules]}, pluck="name")
    )


def _with_rows(register: str, doctype: str, names: list[str]) -> set[str]:
    """Names of `names` that have rows in the register as its recorder."""
    reg = reg_meta.get_register(register)
    if not reg or not reg.registrar_field:
        return set()
    found = set()
    for i in range(0, len(names), CHUNK):
        filters = {reg.registrar_field: ["in", names[i : i + CHUNK]]}
        if reg.registrar_type_field:
            filters[reg.registrar_type_field] = doctype
        found.update(
            frappe.get_all(reg.register_doctype or register, filters=filters, pluck=reg.registrar_field, distinct=True)
        )
    return found


def posted_without_movements(doctypes=None) -> dict[str, list[str]]:
    """{doctype: [names]} of the posted documents without a single register row; DocTypes without registers are skipped."""
    out = {}
    for doctype in doctypes or _doctypes():
        registers = reg_meta.movement_registers(doctype)
        if not registers:
            continue
        missing = set(frappe.get_all(doctype, filters={"docstatus": 1}, pluck="name"))
        for register in registers:
            if not missing:
                break
            missing -= _with_rows(register, doctype, sorted(missing))
        if missing:
            out[doctype] = sorted(missing)
    return out


def run(doctypes=None, show=20) -> dict:
    """Print and return the posted documents without movements; `doctypes` — a comma-separated list or all."""
    if isinstance(doctypes, str):
        doctypes = [name.strip() for name in doctypes.split(",") if name.strip()]
    result = posted_without_movements(doctypes)
    for doctype, names in result.items():
        print(f"{doctype}: {len(names)} posted without movements: {', '.join(names[:show])}", flush=True)
    print(f"total: {sum(len(names) for names in result.values())}", flush=True)
    return result
