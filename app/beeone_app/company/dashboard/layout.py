# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Blocks, page layout, report variants and tones of the Manager Dashboard (docs/компанія/монітор-керівника.md,
"Групування", "Варіанти звіту", "Оформлення").

The layout (order and hidden blocks) is stored per user in the platform `Defaults`; the own variants of a user are saved
through the platform `report_variants` under the report name `Manager Dashboard`.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.company import settings
from beeone_app.company.dashboard import registry

REPORT = "Manager Dashboard"
LAYOUT_KEY = "beeone_dashboard_layout"
RED = "red"
ORANGE = "orange"
TONE_COLORS = {RED: "#a50e0e", ORANGE: "#e65100"}


def _user(user: str | None) -> str:
    return user or frappe.session.user


def _check_own(user: str) -> None:
    if user != frappe.session.user and "System Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
        frappe.throw(_("Налаштування сторінки можна змінювати лише собі"), frappe.PermissionError)


def default_layout() -> dict:
    return {"blocks": [{"id": block, "hidden": 0} for block in registry.BLOCKS]}


def clean_layout(layout) -> dict:
    """Known blocks in the given order (a repeated or unknown block is ignored); missing blocks follow in the default order."""
    if isinstance(layout, str):
        layout = frappe.parse_json(layout)
    seen: dict[str, int] = {}
    for item in (layout or {}).get("blocks") or []:
        block = item.get("id") if isinstance(item, dict) else item
        if block in registry.BLOCKS and block not in seen:
            seen[block] = int(bool(item.get("hidden"))) if isinstance(item, dict) else 0
    for block in registry.BLOCKS:
        seen.setdefault(block, 0)
    return {"blocks": [{"id": block, "hidden": hidden} for block, hidden in seen.items()]}


def layout_save(user: str | None, layout) -> dict:
    user = _user(user)
    _check_own(user)
    layout = clean_layout(layout)
    frappe.defaults.set_user_default(LAYOUT_KEY, frappe.as_json(layout), user=user)
    return layout


def layout_load(user: str | None = None) -> dict:
    user = _user(user)
    stored = frappe.defaults.get_user_default(LAYOUT_KEY, user=user)
    return clean_layout(stored) if stored else default_layout()


def build_blocks(widgets: list[dict], layout: dict | None = None) -> list[dict]:
    """Blocks in the order of the layout; a hidden block and a block without a single available widget are dropped.

    A widget is available when it carries data (the user may read it); the widgets keep their order inside a block."""
    layout = clean_layout(layout) if layout else default_layout()
    available = [w for w in widgets if w.get("id")]
    blocks = []
    for item in layout["blocks"]:
        if item["hidden"]:
            continue
        members = [w for w in available if w.get("block") == item["id"]]
        if members:
            blocks.append({"id": item["id"], "title": registry.BLOCKS[item["id"]], "widgets": members})
    return blocks


# ------------------------------------------------------------------ cache setting
def set_cache_minutes(minutes) -> int:
    """`dashboard_cache_minutes` (0 switches the cache off); only «Адміністратор»."""
    user = frappe.session.user
    if user != "Administrator" and settings.ADMIN_ROLE not in frappe.get_roles(user):
        frappe.throw(_("Недостатньо прав для зміни налаштувань обліку"), frappe.PermissionError)
    minutes = frappe.utils.cint(minutes)
    if minutes < 0:
        frappe.throw(_("Час життя кешу не може бути від'ємним"))
    doc = frappe.get_doc(settings.DOCTYPE)
    doc.dashboard_cache_minutes = minutes
    doc.flags.ignore_permissions = True
    doc.flags.ignore_mandatory = True
    in_patch, frappe.flags.in_patch = frappe.flags.in_patch, True  # the role was checked above
    try:
        doc.save()
    finally:
        frappe.flags.in_patch = in_patch
    settings.clear_settings_cache()
    return minutes


# ------------------------------------------------------------------ variants
def standard_variants() -> list[dict]:
    return [{"id": key, "title": _(v["title"]), "widgets": v["widgets"], "standard": 1} for key, v in registry.VARIANTS.items()]


def variant_widget_ids(variant: str | None, available: list[str]) -> list[str]:
    """Widget ids of a variant restricted to the available ones (unreadable widgets never get in).

    `variant` is a standard variant id, or the title of the user's own variant; None means the main variant."""
    standard = registry.VARIANTS.get(variant or "main")
    if standard is not None:
        wanted = standard["widgets"]
    else:
        saved = _user_variant(variant)
        if saved is None:
            frappe.throw(_("Невідомий варіант «{0}»").format(variant))
        wanted = saved["settings"]["filters"].get("widgets") or []
    if wanted is None:
        return list(available)
    return [w for w in available if w in wanted]


def _user_variant(title: str | None) -> dict | None:
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title)


def save_user_variant(title: str, widgets: list[str], is_default: int = 0) -> dict:
    """The user's own variant: the chosen widgets (unknown ids dropped, registry order kept)."""
    from frappe.beeone import report_variants

    if not title or title in registry.VARIANTS or title in {v["title"] for v in registry.VARIANTS.values()}:
        frappe.throw(_("Назва варіанта збігається зі стандартним"))
    chosen = [w for w in registry.WIDGETS if w in (widgets or [])]
    return report_variants.save_variant(REPORT, title, {"filters": {"widgets": chosen}}, is_default=is_default)


def list_variants() -> list[dict]:
    from frappe.beeone import report_variants

    own = [
        {"id": v["title"], "title": v["title"], "widgets": v["settings"]["filters"].get("widgets") or [], "standard": 0}
        for v in report_variants.list_variants(REPORT)
    ]
    return standard_variants() + own


def delete_user_variant(title: str) -> bool:
    from frappe.beeone import report_variants

    saved = report_variants.get_variant(REPORT, title=title)
    return bool(saved) and report_variants.delete_variant(saved["name"])


# ------------------------------------------------------------------ tones
def _negative(value) -> bool:
    try:
        return Decimal(str(value)) < 0
    except Exception:
        return False


def tones(widget: dict) -> dict:
    """Tone of the figures of a widget card: negative values and a cash gap are `red`, the overdue debt is `orange`."""
    result: dict[str, str] = {}
    if _negative(widget.get("value")):
        result["value"] = RED
    if widget.get("overdue") and Decimal(str(widget["overdue"])) > 0:
        result["overdue"] = widget.get("overdue_color") or ORANGE
    if widget.get("profit_color") or _negative(widget.get("profit")):
        result["profit"] = RED
    if widget.get("color") and widget.get("id") == "cash_gaps":
        result["value"] = RED
    return result
