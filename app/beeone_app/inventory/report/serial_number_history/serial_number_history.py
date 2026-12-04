# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-086/SKL-087 report: Serial Number History (1C:УНФ: history in the serial number card).

Source of truth: docs/склад/звіт-історія-серійного-номера.md. SKL-086: the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping and the server checks. SKL-087: the measures (columns,
rows), the operations, the variants, the drill-down data, the highlighting and the self-check.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from beeone_app.core.forms import on_create

DOCTYPE = "Serial Number History"
STORAGE_TYPES = ("warehouse", "retail_store")

# Grouping (docs "Групування"): rows Serial Number → Operation (by time ascending); no columns.
GROUP_DIMENSIONS = ("serial_number", "registrar", "warehouse", "state", "month")
DEFAULT_GROUPING = ("serial_number", "operation")
SORT_ORDER = ("moment",)

MESSAGE_SERIAL_OR_ITEM = "Вкажіть серійний номер або номенклатуру"
MESSAGE_PERIOD = "Кінець періоду раніше за початок"
MESSAGE_MISMATCH = "Серійний номер „{0}“ не належить номенклатурі „{1}“"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_GROUPING_DIMENSION = "Групування: недоступний вимір"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def get_default_filters():
    """Defaults: the period ends today; it starts at the beginning of the records (empty)."""
    return {"date_to": today()}


@on_create(DOCTYPE)
def on_create_serial_number_history(doc):
    for key, value in get_default_filters().items():
        if _get(doc, key) in (None, ""):
            _set(doc, key, value)


def item_of_serial_number(serial_number):
    """Behaviour: choosing a serial number fills in its item."""
    return frappe.db.get_value("Serial Number", serial_number, "item") if serial_number else None


def serial_number_after_item_change(serial_number, item):
    """Behaviour: changing the item clears the serial number when it belongs to another item."""
    if serial_number and item_of_serial_number(serial_number) != item:
        return None
    return serial_number


def _user_permitted(doctype):
    """Names of the doctype the session user is restricted to (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(doctype)
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_grouping(grouping):
    """Each level is one of the available dimensions (or the operation), no repeats."""
    if isinstance(grouping, str):
        grouping = [part.strip() for part in grouping.split(",") if part.strip()]
    levels = list(grouping or [])
    allowed = GROUP_DIMENSIONS + ("operation",)
    if any(level not in allowed for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters (RLS by organizations and warehouses); returns them normalised."""
    filters = frappe._dict(filters or {})
    filters.date_to = filters.get("date_to") or today()

    if not filters.get("serial_number") and not filters.get("item"):
        frappe.throw(MESSAGE_SERIAL_OR_ITEM)

    if filters.get("date_from") and getdate(filters.date_to) < getdate(filters.date_from):
        frappe.throw(MESSAGE_PERIOD)

    if filters.get("serial_number"):
        owner = item_of_serial_number(filters.serial_number)
        if filters.get("item") and owner != filters.item:
            frappe.throw(MESSAGE_MISMATCH.format(filters.serial_number, filters.item))
        filters.item = owner

    allowed = _user_permitted("Organization")
    if allowed is not None and filters.get("organization") and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)

    if filters.get("warehouse"):
        allowed = _user_permitted("Business Unit")
        if allowed is not None and filters.warehouse not in allowed:
            frappe.throw(MESSAGE_WAREHOUSE)
        if frappe.db.get_value("Business Unit", filters.warehouse, "unit_type") not in STORAGE_TYPES:
            frappe.throw(MESSAGE_WAREHOUSE)

    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


# ---------------------------------------------------------------- SKL-087: measures

REGISTER = "Serial Numbers Stock"
VARIANT_HISTORY = "Історія номера"
VARIANT_IN_STOCK = "Номери на складі"
VARIANT_SHIPPED = "Відвантажені контрагенту"
VARIANTS = (VARIANT_HISTORY, VARIANT_IN_STOCK, VARIANT_SHIPPED)
STATE_IN_STOCK = "in_stock"
STATE_SHIPPED = "shipped"
TONE_WARNING = "tone-warning"
MOMENT_FORMAT = "%d.%m.%Y %H:%M"

# Operation (kind of the registrar document) → documents that produce it (docs "Колонки").
OPERATION_RECEIPT = "Надходження"
OPERATION_TRANSFER = "Переміщення"
OPERATION_SHIPMENT = "Відвантаження"
OPERATION_RETURN = "Повернення"
OPERATION_WRITE_OFF = "Списання"
OPERATIONS = {
    OPERATION_RECEIPT: (
        "Purchase Receipt",
        "Stock Surplus",
        "Warehouse Receipt Order",
        "Opening Balance Entry",
        "Opening Balance Serial",
        "Production",
    ),
    OPERATION_TRANSFER: ("Stock Transfer",),
    OPERATION_SHIPMENT: ("Sales Shipment", "POS Receipt", "Warehouse Issue Order"),
    OPERATION_RETURN: ("Customer Return", "Supplier Return", "POS Return"),
    OPERATION_WRITE_OFF: ("Stock Write-off",),
}
OPERATION_OF = {doctype: op for op, doctypes in OPERATIONS.items() for doctype in doctypes}

STATE_LABELS = {STATE_IN_STOCK: "На складі", STATE_SHIPPED: "Відвантажено", "written_off": "Списано"}
UNUSUAL_NOTE = "Нетиповий перехід: повторне відвантаження"


def operation_of(registrar_type):
    """Operation label for the kind of the registrar document."""
    return OPERATION_OF.get(registrar_type, registrar_type or "")


def get_columns(filters=None):
    return [
        {"fieldname": "serial_number", "label": _("Serial Number"), "fieldtype": "Data", "width": 200},
        {"fieldname": "moment", "label": _("Date"), "fieldtype": "Data", "width": 140},
        {"fieldname": "registrar", "label": _("Registrar"), "fieldtype": "Dynamic Link", "options": "registrar_type", "width": 180},
        {"fieldname": "registrar_type", "label": _("Registrar Type"), "fieldtype": "Data", "hidden": 1},
        {"fieldname": "operation", "label": _("Operation"), "fieldtype": "Data", "width": 120},
        {"fieldname": "counterparty", "label": _("Counterparty"), "fieldtype": "Link", "options": "Counterparty", "width": 160},
        {"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "options": "Business Unit", "width": 140},
        {"fieldname": "bin", "label": _("Bin"), "fieldtype": "Link", "options": "Storage Bin", "width": 100},
        {"fieldname": "state", "label": _("State After Operation"), "fieldtype": "Data", "width": 130},
        {"fieldname": "warranty_until", "label": _("Warranty Until"), "fieldtype": "Date", "width": 110},
    ]


def _serial_numbers(filters):
    conditions, values = [], {}
    if filters.get("serial_number"):
        conditions.append("name = %(serial_number)s")
        values["serial_number"] = filters.serial_number
    elif filters.get("item"):
        conditions.append("item = %(item)s")
        values["item"] = filters.item
    serials = frappe.db.sql(
        "select name, serial_number, item, warranty_until from `tabSerial Number` where "
        + " and ".join(conditions or ["1=1"]),
        values,
        as_dict=True,
    )
    _set_states(serials)
    return serials


def _set_states(serials):
    """The state of a serial number is virtual: it is the state of its last receipt record in the register."""
    if not serials:
        return
    state_of = {}
    for rec in frappe.db.sql(
        "select serial_number, state from `tabSerial Numbers Stock` where serial_number in %(serials)s "
        "and direction = 'receipt' order by posting_date, posting_time, creation",
        {"serials": [s.name for s in serials]},
        as_dict=True,
    ):
        state_of[rec.serial_number] = rec.state
    for serial in serials:
        serial["state"] = state_of.get(serial.name)


def _register_rows(serials, filters):
    """Register records of the serial numbers up to the end of the period (and from its start for history)."""
    if not serials:
        return []
    conditions = ["serial_number in %(serials)s", "posting_date <= %(date_to)s"]
    values = {"serials": [s.name for s in serials], "date_to": filters.date_to}
    if filters.get("organization"):
        conditions.append("organization = %(organization)s")
        values["organization"] = filters.organization
    if filters.get("warehouse"):
        conditions.append("warehouse = %(warehouse)s")
        values["warehouse"] = filters.warehouse
    return frappe.db.sql(
        "select serial_number, warehouse, bin, state, registrar_type, registrar, direction, posting_date, "
        "posting_time, creation from `tabSerial Numbers Stock` where " + " and ".join(conditions) +
        " order by posting_date, posting_time, creation",
        values,
        as_dict=True,
    )


def _counterparty(registrar_type, registrar, cache):
    """The counterparty of the registrar document, when it has the field."""
    key = (registrar_type, registrar)
    if key not in cache:
        value = None
        if registrar_type and registrar and frappe.db.exists("DocType", registrar_type):
            if frappe.get_meta(registrar_type).has_field("counterparty"):
                value = frappe.db.get_value(registrar_type, registrar, "counterparty")
        cache[key] = value
    return cache[key]


def build_events(serials, filters):
    """One event per (serial number, registrar document), in time order.

    The state and the place come from the receipt record (the state after the operation); a document that
    only writes an expense (return to a supplier) shows the place it took the number from, no state.
    """
    by_serial = {s.name: s for s in serials}
    grouped, order = {}, []
    for rec in _register_rows(serials, filters):
        key = (rec.serial_number, rec.registrar_type, rec.registrar)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(rec)

    cache, events = {}, []
    for key in order:
        recs = grouped[key]
        receipts = [r for r in recs if r.direction == "receipt"]
        main = (receipts or recs)[-1]
        serial = by_serial[key[0]]
        moment = main.posting_date and frappe.utils.get_datetime(f"{main.posting_date} {main.posting_time or '00:00:00'}")
        events.append(
            {
                "serial_number": serial.serial_number or serial.name,
                "serial_name": serial.name,
                "moment": moment,
                "registrar_type": main.registrar_type,
                "registrar": main.registrar,
                "operation": operation_of(main.registrar_type),
                "counterparty": _counterparty(main.registrar_type, main.registrar, cache),
                "warehouse": main.warehouse,
                "bin": main.bin,
                "state": main.state if receipts else None,
                "warranty_until": serial.warranty_until,
            }
        )
    events.sort(key=lambda e: (e["serial_number"], e["moment"] or 0))
    _mark_unusual(events)
    return events


def _mark_unusual(events):
    """Shipped → shipped for the same serial number is an unusual transition (yellow)."""
    previous = {}
    for event in events:
        before = previous.get(event["serial_name"])
        if event["state"] == STATE_SHIPPED and before == STATE_SHIPPED:
            event["tone"] = TONE_WARNING
            event["note"] = _(UNUSUAL_NOTE)
        if event["state"]:
            previous[event["serial_name"]] = event["state"]


def _present(event):
    row = dict(event)
    row["moment"] = event["moment"].strftime(MOMENT_FORMAT) if event["moment"] else None
    row["state_key"] = event["state"]
    row["state"] = _(STATE_LABELS.get(event["state"], event["state"])) if event["state"] else None
    row["operation"] = _(event["operation"]) if event["operation"] else event["operation"]
    return row


def _group_header(label, indent, **extra):
    return {"serial_number": label, "indent": indent, "is_group": 1, **extra}


def _history_rows(events, serials):
    """Serial number → Operation (time ascending)."""
    rows, current = [], None
    state_of = {s.name: s.state for s in serials}
    for event in events:
        if event["serial_name"] != current:
            current = event["serial_name"]
            state = state_of.get(current)
            label = f"{event['serial_number']} — {_(STATE_LABELS.get(state, state or ''))}"
            rows.append(_group_header(label, 0, state_key=state, current_state=1))
        row = _present(event)
        row["indent"] = 1
        rows.append(row)
    return rows


def _latest(events):
    latest = {}
    for event in events:
        if event["state"]:
            latest[event["serial_name"]] = event
    return latest


def _in_stock_rows(events):
    """Warehouse → Bin → Serial Number for the numbers whose state is «На складі»."""
    tree = {}
    for event in _latest(events).values():
        if event["state"] == STATE_IN_STOCK:
            tree.setdefault(event["warehouse"] or "", {}).setdefault(event["bin"] or "", []).append(event)
    rows = []
    for warehouse in sorted(tree):
        rows.append(_group_header(warehouse or "—", 0, warehouse=warehouse or None))
        for bin_ in sorted(tree[warehouse]):
            rows.append(_group_header(bin_ or "—", 1, warehouse=warehouse or None, bin=bin_ or None))
            for event in sorted(tree[warehouse][bin_], key=lambda e: e["serial_number"]):
                row = _present(event)
                row["indent"] = 2
                rows.append(row)
    return rows


def _shipped_rows(events):
    """Counterparty → Serial Number for the numbers whose state is «Відвантажено»."""
    tree = {}
    for event in _latest(events).values():
        if event["state"] == STATE_SHIPPED:
            tree.setdefault(event["counterparty"] or "", []).append(event)
    rows = []
    for counterparty in sorted(tree):
        rows.append(_group_header(counterparty or "—", 0, counterparty=counterparty or None))
        for event in sorted(tree[counterparty], key=lambda e: e["serial_number"]):
            row = _present(event)
            row["indent"] = 1
            rows.append(row)
    return rows


REPORT = "Serial Number History"
DETAIL = "event"
DEFAULT_LEVELS = {
    VARIANT_HISTORY: ["serial_number", DETAIL],
    VARIANT_IN_STOCK: ["warehouse", "bin", DETAIL],
    VARIANT_SHIPPED: ["counterparty", DETAIL],
}


def get_report_structure(filters=None):
    """The tab «Структура»: a history of operations, so the levels are the meaningful ones of an event — the serial
    number, the operation, the registrar, the counterparty, the warehouse, the bin, the state and the month; the
    event is the row itself. The default is the tree of the variant. No resources: the report has no figures."""
    from beeone_app.administration.report import report_structure

    variant = (filters or {}).get("variant") or VARIANT_HISTORY
    return report_structure.build(
        dimensions=[
            ("serial_number", "Serial Number"), ("operation", "Operation"), ("registrar", "Registrar"),
            ("counterparty", "Counterparty"), ("warehouse", "Warehouse"), ("bin", "Bin"),
            ("state", "State After Operation"), ("month", "Month"), (DETAIL, "Event"),
        ],
        default=DEFAULT_LEVELS.get(variant, DEFAULT_LEVELS[VARIANT_HISTORY]),
    )


def _structure_rows(events, levels):
    """The levels of the tab «Структура» over the events of the variant."""
    from beeone_app.administration.report import report_structure

    titles = report_structure.labeller(doctypes={"counterparty": "Counterparty", "warehouse": "Business Unit"})

    def value(event, key):
        if key == "month":
            return event["moment"].strftime("%Y-%m") if event.get("moment") else None
        if key == DETAIL:
            return event.get("moment").strftime(MOMENT_FORMAT) if event.get("moment") else None
        return event.get(key)

    def label(key, val):
        if key == "state" and val:
            return _(STATE_LABELS.get(val, val))
        if key == "operation" and val:
            return _(val)
        return titles(key, val)

    rows = [{**event, "_row": _present(event)} for event in events]
    data = report_structure.group_rows(rows, levels, detail=DETAIL, label=label, label_field="serial_number", value=value)
    return [{**row.pop("_row"), "indent": row["indent"]} if "_row" in row else row for row in data]


def get_rows(filters, levels=None):
    filters = validate_filters(filters)
    variant = filters.get("variant") or VARIANT_HISTORY
    serials = _serial_numbers(filters)
    events = build_events(serials, filters)
    if variant == VARIANT_IN_STOCK:
        if levels:
            return _structure_rows([e for e in _latest(events).values() if e["state"] == STATE_IN_STOCK], levels)
        return _in_stock_rows(events)
    if variant == VARIANT_SHIPPED:
        if levels:
            return _structure_rows([e for e in _latest(events).values() if e["state"] == STATE_SHIPPED], levels)
        return _shipped_rows(events)
    if filters.get("date_from"):
        start = getdate(filters.date_from)
        events = [e for e in events if e["moment"] and e["moment"].date() >= start]
    if levels:
        return _structure_rows(events, levels)
    return _history_rows(events, serials)


def get_report_summary(filters):
    """The current state of the serial number is shown in the header."""
    if not filters.get("serial_number"):
        return []
    state = frappe.db.get_value("Serial Number", filters.serial_number, "state")
    return [
        {
            "label": _("Current State"),
            "value": _(STATE_LABELS.get(state, state or "")),
            "indicator": "Green" if state == STATE_IN_STOCK else "Orange",
            "datatype": "Data",
        }
    ]


@frappe.whitelist()
def self_check(serial_number):
    """The last receipt record = the state in the catalog; at most one «На складі» in total."""
    state = frappe.db.get_value("Serial Number", serial_number, "state")
    recs = frappe.db.sql(
        "select state, direction, qty from `tabSerial Numbers Stock` where serial_number = %s "
        "order by posting_date, posting_time, creation",
        (serial_number,),
        as_dict=True,
    )
    receipts = [r for r in recs if r.direction == "receipt"]
    last_state = receipts[-1].state if receipts else None
    in_stock = sum(cint(r.qty) for r in recs if r.state == STATE_IN_STOCK)
    errors = []
    if last_state != state:
        errors.append(f"state: register {last_state}, catalog {state}")
    if in_stock > 1:
        errors.append(f"in_stock count {in_stock} > 1")
    return {"ok": not errors, "register_state": last_state, "catalog_state": state, "in_stock": in_stock, "errors": errors}


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.get("serial_number") and not filters.get("item"):
        return get_columns(filters), [], None, None, []
    from beeone_app.administration.report import report_structure

    filters = validate_filters(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    rows = get_rows(filters, report_structure.chosen_levels(structure, user_settings))
    columns, rows = report_structure.stack(get_columns(filters), rows, structure, user_settings)
    return columns, rows, None, None, get_report_summary(filters)
