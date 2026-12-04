# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Report «Журнал дій каси» (ROZ-301): the events of the cashier workplace with the filters of the docs.

Single source of truth: docs/роздріб/журнал-дій-каси.md («Перегляд»). A filter by the session shows its events in the
order of `seq`; a gap in the numbers is a row «Втрачено подій: n» (events lost on the way).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

COLUMNS = [
    {"fieldname": "server_time", "label": "Server Time", "fieldtype": "Datetime", "width": 165},
    {"fieldname": "source", "label": "Source", "fieldtype": "Data", "width": 110},
    {"fieldname": "level", "label": "Level", "fieldtype": "Data", "width": 110},
    {"fieldname": "event", "label": "Event", "fieldtype": "Data", "width": 160},
    {"fieldname": "message", "label": "Message", "fieldtype": "Data", "width": 320},
    {"fieldname": "user", "label": "User", "fieldtype": "Link", "options": "User", "width": 160},
    {"fieldname": "pos_register", "label": "POS Register", "fieldtype": "Link", "options": "POS Register", "width": 140},
    {"fieldname": "document", "label": "Document", "fieldtype": "Dynamic Link", "options": "document_type", "width": 150},
    {"fieldname": "duration_ms", "label": "Duration, ms", "fieldtype": "Int", "width": 100},
    {"fieldname": "seq", "label": "Sequence", "fieldtype": "Int", "width": 80},
    {"fieldname": "session_id", "label": "POS Session", "fieldtype": "Data", "width": 120},
    {"fieldname": "name", "label": "Record", "fieldtype": "Link", "options": "POS Event Log", "width": 110},
]
SOURCE_LABELS = {"page": "РМК", "agent": "Програма каси", "server": "Сервер"}
LEVEL_LABELS = {"info": "Інформація", "warning": "Попередження", "error": "Помилка"}
LOST = "Втрачено подій: {0}"
REPORT = "POS Event Log Report"
DETAIL = "record"


def get_report_structure(filters=None):
    """The tab «Структура»: a journal of events, so the levels are the user, the register, the session, the source,
    the level, the event and the document; the record (the default) is the row itself. No resources: the duration
    is not a pair."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("user", "User"), ("pos_register", "POS Register"), ("session_id", "POS Session"), ("source", "Source"),
            ("level", "Level"), ("event", "Event"), ("document", "Document"), (DETAIL, "Record"),
        ],
        default=[DETAIL],
    )


def _conditions(filters):
    conditions = {}
    date_from, date_to = filters.get("date_from"), filters.get("date_to")
    if date_from and date_to:
        conditions["server_time"] = ["between", [f"{getdate(date_from)} 00:00:00", f"{add_days(getdate(date_to), 1)} 00:00:00"]]
    for field in ("user", "pos_register", "shift", "session_id", "source", "level", "event"):
        if filters.get(field):
            conditions[field] = filters[field]
    if filters.get("document"):
        conditions["document"] = filters["document"]
    if cint(filters.get("errors_only")):
        conditions["level"] = "error"
    if filters.get("text"):
        conditions["message"] = ["like", f"%{filters['text']}%"]
    return conditions


def execute(filters=None):
    filters = frappe._dict(filters or {})
    session = filters.get("session_id")
    order = "seq asc, server_time asc" if session else "server_time asc, seq asc"
    fields = [c["fieldname"] for c in COLUMNS] + ["document_type"]
    rows = frappe.get_list("POS Event Log", filters=_conditions(filters), fields=fields, order_by=order, limit_page_length=0)
    data = []
    previous = None
    for row in rows:
        if session and previous is not None and row.seq and previous.seq and row.seq - previous.seq > 1:
            data.append({"level": LEVEL_LABELS["warning"], "message": _(LOST).format(row.seq - previous.seq - 1), "seq": None})
        row.source = SOURCE_LABELS.get(row.source, row.source)
        row.level = LEVEL_LABELS.get(row.level, row.level)
        data.append(row)
        previous = row
    from beeone_app.administration.report import report_structure

    # a row of a group is labelled with its server time
    return report_structure.apply_list(
        REPORT, get_report_structure(filters), [dict(c) for c in COLUMNS], data, detail=DETAIL,
        label=report_structure.labeller(doctypes={"user": "User", "pos_register": "POS Register"}),
        value=lambda row, key: row.get("server_time") if key == DETAIL else row.get(key),
    )
