"""Counterparty dossier skeleton (KNT-054): section registry, fixed order, header.

Section content is added by KNT-056 … KNT-060 through SECTION_BUILDERS.
"""

import frappe

from beeone_app.counterparties import enums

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
    from beeone_app.company.settings import is_enabled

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
from beeone_app.counterparties.dossier_sections import (  # noqa: E402,F401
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


# --- drill-down (KNT-061) ------------------------------------------------------------------------------------

REPORT_NAME = "Counterparty Dossier"
CUSTOMER_SETTLEMENTS = "Customer Settlements Report"
SUPPLIER_SETTLEMENTS = "Supplier Settlements Report"
RECEIVABLES_AGING = "Receivables Aging"
SETTLEMENTS_BY_DOCUMENTS = "Settlements By Documents"
SALES_REPORT = "Sales Report"
PURCHASES_REPORT = "Purchases Report"

# sections whose row opens the record itself: section -> (fixed doctype, row key of the doctype, row key of the name)
RECORD_SECTIONS = {
    "contracts": ("Counterparty Contract", None, "k_name"),
    "contacts": ("Contact Person", None, "ct_name"),
    "segments": ("Counterparty Segment", None, "sg_name"),
    "payments": (None, "p_doctype", "p_doc"),
    "crm": (None, "c_doctype", "c_name"),
}


def _base_filters(filters, fields=("counterparty", "organization", "contract")):
    return {field: filters[field] for field in fields if filters.get(field)}


def period_range(label):
    """First and last day of a dossier period label («рррр-мм», «рррр-Q1…Q4», «рррр»)."""
    import calendar

    from frappe.utils import getdate

    label = str(label)
    if "-Q" in label:
        year, quarter = label.split("-Q")
        first_month = (int(quarter) - 1) * 3 + 1
        last_month = first_month + 2
    elif "-" in label:
        year, first_month = label.split("-")
        first_month = last_month = int(first_month)
    else:
        year, first_month, last_month = label, 1, 12
    year = int(year)
    return (
        getdate(f"{year}-{first_month:02d}-01"),
        getdate(f"{year}-{last_month:02d}-{calendar.monthrange(year, last_month)[1]}"),
    )


def _last_payment_document(filters, row):
    """`(doctype, name)` of the posted money document of the contract dated as `s_last_payment`."""
    from beeone_app.counterparties.dossier_sections.settlements import MONEY_DOCUMENTS

    moment = row.get("s_last_payment")
    if not moment or not row.get("s_contract"):
        return None
    for parent, child in MONEY_DOCUMENTS:
        conditions = {"docstatus": 1, "counterparty": filters.get("counterparty"), "posting_date": str(moment)[:10]}
        if filters.get("organization"):
            conditions["organization"] = filters["organization"]
        documents = frappe.get_list(parent, filters=conditions, fields=["name"], order_by="posting_time desc, name desc", limit_page_length=0)
        if not documents:
            continue
        matched = frappe.get_all(
            child,
            filters={"parent": ["in", [d.name for d in documents]], "parenttype": parent, "contract": row["s_contract"]},
            pluck="parent",
        )
        for document in documents:
            if document.name in matched:
                return parent, document.name
    return None


def _settlements_target(filters, row, column):
    date_to = filters.get("date_to")
    if column == "s_last_payment":
        document = _last_payment_document(filters, row)
        if document:
            return {"doctype": document[0], "name": document[1]}
    if column == "s_overdue":
        return {"report": RECEIVABLES_AGING, "filters": {**_base_filters(filters), **_contract_of(row), "as_of_date": date_to}}
    supplier_only = (row.get("s_supp_debt") or row.get("s_supp_advance")) and not (
        row.get("s_cust_debt") or row.get("s_cust_advance")
    )
    report = SUPPLIER_SETTLEMENTS if supplier_only else CUSTOMER_SETTLEMENTS
    # the settlements reports take the end of the period as `period_to`
    return {"report": report, "filters": {**_base_filters(filters), **_contract_of(row), "period_to": date_to}}


def _contract_of(row):
    return {"contract": row["s_contract"]} if row.get("s_contract") else {}


def _turnover_target(report, filters, row, period_key, item_key):
    result = _base_filters(filters, ("counterparty", "organization"))
    if row.get(item_key):
        result.update({"item": row[item_key], "date_from": filters.get("date_from"), "date_to": filters.get("date_to")})
    elif row.get(period_key):
        result["date_from"], result["date_to"] = (str(day) for day in period_range(row[period_key]))
    return {"report": report, "filters": result}


def drill_target(section, row=None, filters=None, column=None) -> dict | None:
    """The double-click target: `{"report": name, "filters": {...}}` or `{"doctype": name, "name": name}`.

    `row` None is the section title («Взаєморозрахунки» → the statement by documents). None — nothing to open.
    """
    filters = dict(filters or {})
    row = row or {}
    if not row:
        if section == "settlements":
            return {
                "report": SETTLEMENTS_BY_DOCUMENTS,
                "filters": {
                    **_base_filters(filters, ("counterparty", "organization", "contract")),
                    "period_from": filters.get("date_from"),
                    "period_to": filters.get("date_to"),
                },
            }
        return None
    if section == "settlements":
        return _settlements_target(filters, row, column)
    if section in ("sales", "sa_top_items"):
        return _turnover_target(SALES_REPORT, filters, row, "sa_period", "sa_item")
    if section in ("purchases", "pu_top_items"):
        return _turnover_target(PURCHASES_REPORT, filters, row, "pu_period", "pu_item")
    if section == "open_orders":
        from beeone_app.counterparties.dossier_sections.open_orders import KINDS

        doctypes = {kind[0]: kind[1] for kind in KINDS}
        if row.get("o_doc") and row.get("o_type") in doctypes:
            return {"doctype": doctypes[row["o_type"]], "name": row["o_doc"]}
        return None
    if section in RECORD_SECTIONS:
        fixed, doctype_key, key = RECORD_SECTIONS[section]
        doctype = fixed or row.get(doctype_key)
        if row.get(key) and doctype:
            return {"doctype": doctype, "name": row[key]}
    return None


# --- conditional formatting --------------------------------------------------------------------------------


def style(section, row, filters=None, total=False) -> str:
    """CSS-like marks of a row: `red`, `muted`, `bold` (totals), space separated; empty — no formatting."""
    from frappe.utils import flt, getdate

    marks = []
    date_to = getdate((filters or {}).get("date_to")) if (filters or {}).get("date_to") else getdate()
    if section == "settlements" and (flt(row.get("s_net")) < 0 or flt(row.get("s_overdue"))):
        marks.append("red")
    elif section == "open_orders" and row.get("o_shipment_date") and getdate(row["o_shipment_date"]) < date_to:
        marks.append("red")
    elif section == "contracts" and not total:
        expired = bool(row.get("k_valid_until")) and getdate(row["k_valid_until"]) < date_to
        if expired or row.get("row_class") == "muted" or row.get("k_deletion_mark"):
            marks.append("muted")
    if total:
        marks.append("bold")
    return " ".join(marks)


# --- self-check -----------------------------------------------------------------------------------------------


def _sum_by_groups(register, filters, date_to, field, group):
    conditions = [[register, "counterparty", "=", filters.get("counterparty")], [register, "posting_date", "<=", date_to]]
    for key in ("organization", "contract"):
        if filters.get(key):
            conditions.append([register, key, "=", filters[key]])
    return frappe.get_list(
        register,
        filters=conditions,
        fields=[*group, "settlement_type", {"SUM": field, "as": "total"}],
        group_by=", ".join([*group, "settlement_type"]),
        limit_page_length=0,
    )


def _differs(left, right):
    return abs(float(left or 0) - float(right or 0)) > 0.005


def _check_settlements(filters, section, messages):
    from frappe.utils import getdate

    date_to = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    field = "amount_currency" if filters.get("currency_mode") == "contract" else "amount"
    rows = section["rows"]
    for register, debt_key, advance_key, label in (
        ("Customer Settlements", "s_cust_debt", "s_cust_advance", "покупців"),
        ("Supplier Settlements", "s_supp_debt", "s_supp_advance", "постачальників"),
    ):
        debt = advance = 0.0
        for item in _sum_by_groups(register, filters, date_to, field, ["organization", "contract"]):
            if item.get("settlement_type") == "advance":
                advance += abs(float(item.get("total") or 0))
            else:
                debt += float(item.get("total") or 0)
        for key, expected in ((debt_key, debt), (advance_key, advance)):
            got = sum(float(row.get(key) or 0) for row in rows)
            if _differs(got, expected):
                messages.append(f"{key}: у досьє {got:.2f}, у розрахунках {label} {expected:.2f}")
    for row in rows:
        net = float(row.get("s_they_owe") or 0) - float(row.get("s_we_owe") or 0)
        if _differs(row.get("s_net"), net):
            messages.append(f"s_net: договір {row.get('s_contract')}: {row.get('s_net')} ≠ {net:.2f}")
    if section.get("totals") and filters.get("currency_mode") != "contract":
        for key in ("s_net", "s_they_owe", "s_we_owe"):
            if key in section["totals"] and _differs(section["totals"][key], sum(float(r.get(key) or 0) for r in rows)):
                messages.append(f"{key}: підсумок розділу ≠ сума рядків")


def _check_turnovers(filters, section, messages, register, keys):
    from beeone_app.counterparties.dossier_sections.sales import register_filters
    rows = frappe.get_list(
        register,
        filters=register_filters(register, filters),
        fields=[{"SUM": field, "as": field} for field, _key in keys],
        group_by="counterparty",
        order_by="counterparty",
        limit_page_length=0,
    )
    totals = rows[0] if rows else {}
    for field, key in keys:
        got = sum(float(row.get(key) or 0) for row in section["rows"])
        if _differs(got, totals.get(field)):
            messages.append(f"{key}: у досьє {got:.2f}, у звіті {float(totals.get(field) or 0):.2f}")


def verify(filters) -> list:
    """«Перевірка правильності»: the list of discrepancies, empty when everything matches."""
    filters = dict(filters or {})
    chosen = selected_sections(filters) or SECTION_ORDER
    messages = []
    if "settlements" in chosen:
        _check_settlements(filters, SECTION_BUILDERS["settlements"](filters), messages)
    if "sales" in chosen:
        _check_turnovers(filters, SECTION_BUILDERS["sales"](filters), messages, "Sales Register", (("amount", "sa_amount"), ("cost", "sa_cost")))
    if "purchases" in chosen:
        _check_turnovers(filters, SECTION_BUILDERS["purchases"](filters), messages, "Purchases Register", (("amount", "pu_amount"),))
    if "open_orders" in chosen:
        for row in SECTION_BUILDERS["open_orders"](filters)["rows"]:
            if not row.get("o_open_lines") or row["o_open_lines"] <= 0:
                messages.append(f"o_open_lines: замовлення {row.get('o_doc')} без невиконаних позицій")
    return messages


# --- export and print ----------------------------------------------------------------------------------------

MUTED_COLOR = "#808080"
RED_COLOR = "#c00000"


def table_model(filters):
    """Table model of `frappe.beeone.report_export`: a title row, a header row and the rows of every section."""
    filters = dict(filters or {})
    sections = build_sections(filters)
    width = max([len(s["columns"]) for s in sections] or [1])
    keys = [f"c{i}" for i in range(width)]
    rows = []
    for section in sections:
        columns = section["columns"]
        rows.append({"kind": "group", "level": 0, "bold": True, "cells": {keys[0]: section["title"]}})
        rows.append({"kind": "item", "level": 1, "bold": True, "cells": {k: c["label"] for k, c in zip(keys, columns)}})
        body = [(row, False) for row in section["rows"]]
        if section.get("totals"):
            body.append((section["totals"], True))
        for row, total in body:
            marks = style(section["id"], row, filters, total).split()
            color = RED_COLOR if "red" in marks else MUTED_COLOR if "muted" in marks else None
            cells = {}
            for k, column in zip(keys, columns):
                value = row.get(f"{column['fieldname']}_title", row.get(column["fieldname"]))
                cells[k] = value
            rows.append(
                {
                    "kind": "total" if total else "item",
                    "level": 1,
                    "bold": "bold" in marks,
                    "cells": cells,
                    "format": {k: {"color": color} for k in keys} if color else {},
                }
            )
    lines = build_header(filters)
    return {
        "title": lines[0],
        "lines": lines[1:],
        "columns": [{"key": k, "label": "", "kind": "text"} for k in keys],
        "rows": rows,
    }


def report_file(filters, file_type="xlsx") -> bytes:
    """Excel or PDF bytes of the dossier as the screen shows it (`report_export`)."""
    from frappe.beeone import report_export

    table = table_model(filters)
    return report_export.to_pdf(table) if file_type == "pdf" else report_export.to_xlsx(table)


def _loads(value):
    import json

    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return {}
    return value or {}


def _check_access():
    frappe.has_permission("Counterparty", "read", throw=True)


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    _check_access()
    content = report_file(_loads(filters), file_type)
    frappe.response["filename"] = f"counterparty_dossier.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


@frappe.whitelist()
def run_verify(filters=None):
    _check_access()
    return verify(_loads(filters))


@frappe.whitelist()
def get_drill_target(section, row=None, filters=None, column=None):
    _check_access()
    return drill_target(section, _loads(row) or None, _loads(filters), column)


@frappe.whitelist()
def get_variants():
    from beeone_app.counterparties import dossier_variants

    return dossier_variants.list_variants()


@frappe.whitelist()
def get_variant_filters(name, filters=None):
    from beeone_app.counterparties import dossier_variants

    return dossier_variants.apply(_loads(filters), name)


def _whitelist():
    for func in (export_file, run_verify, get_drill_target, get_variants, get_variant_filters):
        globals()[func.__name__] = frappe.whitelist()(func)


_whitelist()

PRINT_FIRST_PAGE = ("general", "settlements")


def counterparty_dossier_context(doc):
    """Print context for the Counterparty: `pages` — the first one holds «Загальні відомості» and a compact
    «Взаєморозрахунки», the next ones the other sections (A4 portrait)."""
    from beeone_app.counterparties import dossier_variants

    filters = dossier_variants.apply({"counterparty": doc.name}, dossier_variants.DEFAULT_VARIANT)
    sections = build_sections(filters)
    compact = ("s_contract", "s_cust_debt", "s_supp_debt", "s_net", "s_overdue")
    first, rest = [], []
    for section in sections:
        entry = {"title": section["title"], "columns": section["columns"], "rows": section["rows"], "totals": section.get("totals") or {}}
        if section["id"] == "settlements":
            entry["columns"] = [c for c in section["columns"] if c["fieldname"] in compact]
        (first if section["id"] in PRINT_FIRST_PAGE else rest).append(entry)
    return {"header": build_header(filters), "first_page": first, "next_sections": rest}
