# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of negative balances on BeeOne accumulation registers."""

import inspect
from typing import Callable, Iterable
import frappe
from frappe import _
from frappe.beeone.registers import meta as reg_meta
from frappe.beeone.registers import totals
from frappe.beeone.registers.query import current_balance as _platform_current_balance


def current_balance(register, filters=None, lock=False, resources=None, ignore_permissions=True):
    """The current balance for the checks of a posting: a check of the system, not a reading of the user — a cashier
    posts a sale without a right to read the stock register (platform: `ignore_permissions`)."""
    return _platform_current_balance(
        register, filters=filters, lock=lock, resources=resources, ignore_permissions=ignore_permissions
    )


def _infer_calling_document():
    """Inspect call stack to find the document executing check_balances."""
    frame = inspect.currentframe()
    if not frame:
        return None
    f = frame.f_back
    while f:
        self_obj = f.f_locals.get("self")
        if self_obj and hasattr(self_obj, "_collect_movements"):
            return self_obj
        if self_obj and hasattr(self_obj, "make_movements") and hasattr(self_obj, "doctype"):
            return self_obj
        f = f.f_back
    return None


def check_negative(
    register: str,
    dimensions: list[str] | tuple[str, ...],
    resource: str,
    message: str,
    allow: Callable[[], bool] | bool | None = None,
    keys: list[dict] | None = None,
) -> None:
    """Check that current balance of `resource` in `register` does not drop below 0.

    - Reads current balance with FOR UPDATE row lock (`current_balance(..., lock=True)`).
    - Checks only changed keys if provided or inferred from the calling document movements.
    - If `allow` returns True, negative balance is permitted.
    - If balance is negative, raises ValidationError with `message`.
    """
    if allow is not None:
        is_allowed = allow() if callable(allow) else bool(allow)
        if is_allowed:
            return

    reg = reg_meta.get_register(register)
    if not reg:
        frappe.throw(_("Register {0} not found").format(register))

    reg_dims = totals.dimensions(reg)

    if keys is None:
        # Try inferring keys from calling document's movements
        doc = _infer_calling_document()
        if doc:
            movements_map = {}
            if hasattr(doc, "_collect_movements"):
                movements_map = doc._collect_movements()
            elif hasattr(doc, "make_movements"):
                raw = doc.make_movements()
                if isinstance(raw, dict):
                    movements_map = raw

            reg_rows = movements_map.get(register) or []
            inferred_keys = []
            seen = set()
            for row in reg_rows:
                key_tuple = tuple((d, row.get(d)) for d in dimensions if d in row)
                if key_tuple not in seen:
                    seen.add(key_tuple)
                    inferred_keys.append({d: row.get(d) for d in dimensions if d in row})
            keys = inferred_keys

    # Check balances for keys or all
    if keys:
        for key in keys:
            filt = {dim: key[dim] for dim in dimensions if dim in key and dim in reg_dims and key[dim] is not None}
            rows = current_balance(register, filters=filt, lock=True, resources=[resource])
            for row in rows:
                val = row.get(resource)
                if val is not None and val < 0:
                    frappe.throw(message, frappe.ValidationError)
    elif keys is None:
        rows = current_balance(register, filters={}, lock=True, resources=[resource])
        for row in rows:
            val = row.get(resource)
            if val is not None and val < 0:
                frappe.throw(message, frappe.ValidationError)


def exact_balance(
    register: str,
    dimensions: list[str] | tuple[str, ...],
    key: dict,
    resources: list[str] | tuple[str, ...],
    lock: bool = True,
) -> dict:
    """Current balance of `resources` for exactly one key of `dimensions` (an empty value is its own key).

    `current_balance` filters only by the filled values, so rows of other keys (another contract instead of an
    empty one) are dropped here. Reads with the FOR UPDATE row lock when `lock` is True.
    """
    filters = {d: key.get(d) for d in dimensions if key.get(d)}
    rows = current_balance(register, filters=filters, lock=lock, resources=list(resources))
    exact = [r for r in rows if all((r.get(d) or None) == (key.get(d) or None) for d in dimensions)]
    return {f: sum(float(r.get(f) or 0) for r in exact) for f in resources}
