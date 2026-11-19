"""Counterparty dossier skeleton (KNT-054): section registry, fixed order, header.

Section content is added by KNT-056 … KNT-060 through SECTION_BUILDERS.
"""

from hivefirm.counterparties import enums

SECTION_ORDER: list[str] = enums.ids("dossier_section")
SECTION_TITLES: dict[str, str] = dict(enums.ENUMS["dossier_section"])


def _empty_section(section_id):
    def builder(filters):
        return {"id": section_id, "title": SECTION_TITLES[section_id], "columns": [], "rows": []}

    return builder


# id -> callable(filters) -> section; the behaviour tasks replace the entries
SECTION_BUILDERS = {section_id: _empty_section(section_id) for section_id in SECTION_ORDER}


TOP_ITEMS = 10
GROUPINGS = ("month", "quarter", "year")


def period_label(value, grouping):
    """Period of a movement date: «рррр-мм», «рррр-Q1…Q4» or «рррр»."""
    from frappe.utils import getdate

    day = getdate(value)
    if grouping == "year":
        return f"{day.year}"
    if grouping == "quarter":
        return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
    return f"{day.year}-{day.month:02d}"


def grouping_of(filters, key):
    value = filters.get(key)
    return value if value in GROUPINGS else "month"


def selected_sections(filters):
    """Selected section ids in the fixed order; the order given by the user is ignored."""
    raw = filters.get("sections") or []
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.replace(",", "\n").split("\n")]
    chosen = set(raw)
    return [section_id for section_id in SECTION_ORDER if section_id in chosen]


def _crm_enabled():
    from hivefirm.company.settings import is_enabled

    return bool(is_enabled("use_crm"))


def build_sections(filters):
    """Sections of the selected parts only; unselected builders are not called."""
    sections = []
    for section_id in selected_sections(filters):
        if section_id == "crm" and not _crm_enabled():
            continue  # «Взаємодія» exists only with CRM on (П13)
        section = SECTION_BUILDERS[section_id](filters)
        section.setdefault("id", section_id)
        section.setdefault("title", SECTION_TITLES[section_id])
        section.setdefault("columns", [])
        section.setdefault("rows", [])
        sections.append(section)
    return sections


def _date(value):
    from frappe.utils import getdate

    return getdate(value).strftime("%d.%m.%Y")


def _title_of(doctype, name, field):
    import frappe

    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def build_header(filters):
    """Header lines: title, organization and contract (when set), currency of the figures."""
    counterparty = _title_of("Counterparty", filters.get("counterparty"), "counterparty_name")
    lines = [
        f"Досьє контрагента „{counterparty}“ за період "
        f"{_date(filters.get('date_from'))} — {_date(filters.get('date_to'))}"
    ]
    if filters.get("organization"):
        lines.append(f"Організація: {_title_of('Organization', filters['organization'], 'title')}")
    if filters.get("contract"):
        lines.append(f"Договір: {_title_of('Counterparty Contract', filters['contract'], 'contract_name')}")
    mode = filters.get("currency_mode") or enums.default("dossier_currency_mode")
    lines.append(f"Валюта показників: {enums.label('dossier_currency_mode', mode)}")
    return lines


# the builders register themselves in SECTION_BUILDERS on import (KNT-056 … KNT-059)
from hivefirm.counterparties.dossier_sections import (  # noqa: E402,F401
    contacts,
    contracts,
    crm,
    general,
    open_orders,
    payments,
    purchases,
    sales,
    segments,
    settlements,
)
