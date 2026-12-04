"""Counterparty Dossier parameters (KNT-055): defaults, mutual consistency, choice limits, server checks.

Source of truth: docs/контрагенти/досьє-контрагента.md, "Параметри і відбори › Поведінка параметрів".
"""

import frappe
from frappe.utils import getdate, today

from beeone_app.counterparties import access, enums

COUNTERPARTY = "Counterparty"
CONTRACT = "Counterparty Contract"
ORGANIZATION = "Organization"

# sections that need a right to read the registers they are built from (any one register is enough
# where a section has several sources)
SECTION_REGISTERS = {
    "settlements": ("Customer Settlements", "Supplier Settlements"),
    "sales": ("Sales Register",),
    "purchases": ("Purchases Register",),
}


def _enabled(name) -> bool:
    from beeone_app.company.settings import is_enabled

    return bool(is_enabled(name))


def _today():
    return getdate(today())


def _iso(value) -> str:
    return getdate(value).isoformat()


def _title(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def allowed_organizations(user=None) -> list[str]:
    from beeone_app.company.dashboard.params import allowed_organizations as _allowed

    return _allowed(user)


def available_sections(user=None) -> list[str]:
    """Dossier sections the user may see, in the fixed order."""
    user = user or frappe.session.user
    result = []
    for section_id in enums.ids("dossier_section"):
        if section_id == "crm" and not _enabled("use_crm"):
            continue
        registers = SECTION_REGISTERS.get(section_id)
        if registers and not any(frappe.has_permission(doctype, "read", user=user) for doctype in registers):
            continue
        result.append(section_id)
    return result


def default_filters(context=None, user=None) -> dict:
    """Parameters on opening; `context`: counterparty, contract, source (card/list/document), variant."""
    context = frappe._dict(context or {})
    variant = frappe._dict(context.get("variant") or {})
    organizations = allowed_organizations(user)
    sections = variant.get("sections") or available_sections(user)
    if isinstance(sections, list):
        # the filter is a MultiSelect: its value is the ids separated by a comma
        sections = ", ".join(sections)
    filters = {
        "counterparty": context.get("counterparty") or variant.get("counterparty") or None,
        "date_from": f"{_today().year}-01-01",
        "date_to": _iso(_today()),
        "organization": variant.get("organization") or (organizations[0] if len(organizations) == 1 else None),
        "contract": context.get("contract") if context.get("source") == "document" else None,
        "currency_mode": variant.get("currency_mode") or enums.default("dossier_currency_mode"),
        "sections": sections,
    }
    for field in ("date_from", "date_to"):
        if variant.get(field):
            filters[field] = _iso(variant[field])
    if not filters["contract"] and variant.get("contract"):
        filters["contract"] = variant["contract"]
    return _normalize(filters)


def _normalize(filters: dict) -> dict:
    filters = dict(filters)
    if not _enabled("use_multi_currency"):
        filters["currency_mode"] = enums.default("dossier_currency_mode")
    if filters.get("date_to") and getdate(filters["date_to"]) > _today():
        filters["date_to"] = _iso(_today())
    return filters


def contract_belongs(contract, counterparty=None, organization=None) -> bool:
    row = frappe.db.get_value(CONTRACT, contract, ["counterparty", "organization"], as_dict=True)
    if not row:
        return False
    if counterparty and row.counterparty != counterparty:
        return False
    if organization and row.organization and row.organization != organization:
        return False
    return True


def on_filter_change(filters, field) -> dict:
    """Mutual consistency after `field` changed; the result is not rebuilt until "Сформувати"."""
    filters = dict(filters)
    if field == "counterparty" and filters.get("contract"):
        if not contract_belongs(filters["contract"], counterparty=filters.get("counterparty")):
            filters["contract"] = None
    elif field == "organization" and filters.get("contract"):
        if not contract_belongs(filters["contract"], organization=filters.get("organization")):
            filters["contract"] = None
    elif field == "date_from":
        if filters.get("date_from") and filters.get("date_to") and getdate(filters["date_from"]) > getdate(filters["date_to"]):
            filters["date_to"] = filters["date_from"]
    return _normalize(filters)


def choice_filters(field, filters=None, user=None) -> dict:
    """Frappe filters limiting the choice of `field`; the counterparty one also carries the RLS condition."""
    filters = filters or {}
    if field == "counterparty":
        result = {"is_group": 0, "deletion_mark": 0}
        if access.visible_counterparties_condition(user):
            result["name"] = ("in", visible_counterparties(user))
        return result
    if field == "organization":
        return {"deletion_mark": 0, "name": ("in", allowed_organizations(user) or [""])}
    if field == "contract":
        result = {"deletion_mark": 0, "counterparty": filters.get("counterparty") or ""}
        if filters.get("organization"):
            result["organization"] = filters["organization"]
        return result
    return {}


def visible_counterparties(user=None) -> list[str]:
    condition = access.visible_counterparties_condition(user)
    where = f" WHERE {condition}" if condition else ""
    return [row[0] for row in frappe.db.sql(f"SELECT name FROM `tabCounterparty`{where}")] or [""]


def read_only_fields(context=None) -> list[str]:
    """`counterparty` is read-only in the pinned context (card or document) until unpin()."""
    context = frappe._dict(context or {})
    return ["counterparty"] if context.get("pinned") else []


def unpin(context=None) -> dict:
    context = dict(context or {})
    context["pinned"] = 0
    return context


def hidden_fields() -> list[str]:
    hidden = []
    if not _enabled("use_multiple_organizations"):
        hidden.append("organization")
    if not _enabled("use_contracts"):
        hidden.append("contract")
    if not _enabled("use_multi_currency"):
        hidden.append("currency_mode")
    return hidden


def validate_filters(filters, user=None) -> None:
    """Server checks of the parameters; raises frappe.ValidationError with the documented text."""
    filters = frappe._dict(filters or {})
    user = user or frappe.session.user
    counterparty = filters.get("counterparty")
    if not counterparty:
        frappe.throw("Не вказано контрагента")
    row = frappe.db.get_value(COUNTERPARTY, counterparty, ["counterparty_name", "is_group"], as_dict=True)
    if row and row.is_group:
        frappe.throw(f"„{row.counterparty_name or counterparty}“ — група контрагентів, виберіть контрагента")
    if not access.is_counterparty_visible(counterparty, user):
        frappe.throw("Контрагент недоступний")
    if filters.get("date_from") and filters.get("date_to") and getdate(filters["date_from"]) > getdate(filters["date_to"]):
        frappe.throw("Початок періоду пізніший за його кінець")
    organization = filters.get("organization")
    if organization and organization not in allowed_organizations(user):
        frappe.throw("Організація недоступна")
    contract = filters.get("contract")
    if contract and not contract_belongs(contract, counterparty=counterparty):
        frappe.throw(
            f"Договір „{_title(CONTRACT, contract, 'contract_name')}“ "
            f"не належить контрагенту „{(row and row.counterparty_name) or counterparty}“"
        )
    if not selected_available_sections(filters.get("sections"), user):
        frappe.throw("Виберіть хоча б один розділ досьє")


def selected_available_sections(sections, user=None) -> list[str]:
    """Selected sections without those the user has no rights for (ignored, not an error)."""
    if isinstance(sections, str):
        sections = [part.strip() for part in sections.replace(",", "\n").split("\n") if part.strip()]
    allowed = set(available_sections(user))
    return [section for section in (sections or []) if section in allowed]


@frappe.whitelist()
def get_defaults(context=None):
    return default_filters(frappe.parse_json(context) if context else None)


@frappe.whitelist()
def get_form_state(context=None):
    context = frappe.parse_json(context) if context else {}
    return {
        "hidden": hidden_fields(),
        "read_only": read_only_fields(context),
        "sections": available_sections(),
        "today": _iso(_today()),
    }


@frappe.whitelist()
def filter_changed(filters, field):
    return on_filter_change(frappe.parse_json(filters), field)


@frappe.whitelist()
def get_choice_filters(field, filters=None):
    return choice_filters(field, frappe.parse_json(filters) if filters else None)
