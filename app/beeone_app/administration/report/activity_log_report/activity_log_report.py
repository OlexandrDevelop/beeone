"""ADM-005 report structure over the platform Activity Log.

Querying, grouping and event classification belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [{'fieldname': 'period_from', 'label': 'Period From', 'fieldtype': 'Datetime', 'reqd': 1},
 {'fieldname': 'period_to', 'label': 'Period To', 'fieldtype': 'Datetime', 'reqd': 1},
 {'fieldname': 'user', 'label': 'User', 'fieldtype': 'Link', 'options': 'User'},
 {'fieldname': 'operation',
  'label': 'Operation',
  'fieldtype': 'Select',
  'options': '\nLogin\nLogout\nImpersonate\nProcessing\nExchange\nSettings'},
 {'fieldname': 'status', 'label': 'Status', 'fieldtype': 'Select', 'options': '\nSuccess\nFailed'},
 {'fieldname': 'log_level',
  'label': 'Log Level',
  'fieldtype': 'Select',
  'options': '\ninfo\nwarning\nerror'},
 {'fieldname': 'reference_doctype',
  'label': 'Object Type',
  'fieldtype': 'Link',
  'options': 'DocType'},
 {'fieldname': 'ip_address', 'label': 'IP Address', 'fieldtype': 'Data', 'length': 45},
 {'fieldname': 'search', 'label': 'Search Text', 'fieldtype': 'Data', 'length': 100},
 {'fieldname': 'limit', 'label': 'Record Limit', 'fieldtype': 'Int', 'default': 200, 'reqd': 1}]

COLUMNS = [{'fieldname': 'communication_date',
  'label': 'Date and Time',
  'fieldtype': 'Datetime',
  'width': 170},
 {'fieldname': 'user', 'label': 'User', 'fieldtype': 'Link', 'options': 'User', 'width': 180},
 {'fieldname': 'operation', 'label': 'Operation', 'fieldtype': 'Data', 'width': 140},
 {'fieldname': 'log_level', 'label': 'Log Level', 'fieldtype': 'Data', 'width': 110},
 {'fieldname': 'status', 'label': 'Status', 'fieldtype': 'Data', 'width': 100},
 {'fieldname': 'subject', 'label': 'Subject', 'fieldtype': 'Data', 'width': 250},
 {'fieldname': 'content', 'label': 'Content', 'fieldtype': 'Text', 'width': 300},
 {'fieldname': 'reference', 'label': 'Reference', 'fieldtype': 'Data', 'width': 180},
 {'fieldname': 'ip_address', 'label': 'IP Address', 'fieldtype': 'Data', 'width': 140}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Activity Log Report"
DETAIL = "event"


def get_report_structure(filters=None):
    """The tab «Структура»: a journal of events, so the levels are the user, the operation, the status and the
    object type; the event (the default) is the row itself. No resources: the journal has no figures."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("user", "User"), ("operation", "Operation"), ("status", "Status"),
            ("object_type", "Object Type"), (DETAIL, "Event"),
        ],
        default=[DETAIL],
    )


def execute(filters=None):
    """Script report over Activity Log (docs/адміністрування/журнал-реєстрації.md: параметри, колонки)."""
    import frappe
    from frappe import _
    from frappe.utils import cint, get_datetime, now_datetime, today

    filters = frappe._dict(filters or {})
    period_from = get_datetime(filters.period_from or f"{today()} 00:00:00")
    period_to = get_datetime(filters.period_to or now_datetime())
    if period_from > period_to:
        frappe.throw(_("Початок періоду пізніший за кінець"))
    limit = cint(filters.limit) or 200
    if limit < 1:
        limit = 1
    if limit > 5000:
        frappe.throw(_("Максимум 5000 записів; звузьте відбір"))

    conditions = {"communication_date": ["between", [period_from, period_to]]}
    for key in ("user", "status", "reference_doctype"):
        if filters.get(key):
            conditions[key] = filters[key]
    operation = filters.operation
    if operation in ("Login", "Logout", "Impersonate"):
        conditions["operation"] = operation
    elif operation:
        # application events are written with an empty operation (platform: the field has Login/Logout/Impersonate only)
        conditions["operation"] = ["is", "not set"]
        if operation == "Exchange":
            conditions["reference_doctype"] = "Exchange Rule"
    if filters.ip_address:
        conditions["ip_address"] = ["like", f"{filters.ip_address}%"]
    or_filters = None
    if filters.search:
        like = f"%{filters.search}%"
        or_filters = {"subject": ["like", like], "content": ["like", like]}

    rows = frappe.get_all(
        "Activity Log",
        filters=conditions,
        or_filters=or_filters,
        fields=["communication_date", "user", "operation", "status", "subject", "content",
                "reference_doctype", "reference_name", "ip_address"],
        order_by="communication_date desc, creation desc",
        limit_page_length=limit,
    )
    for row in rows:
        row["object_type"] = row.get("reference_doctype")
        row["reference"] = " ".join(x for x in (row.pop("reference_doctype"), row.pop("reference_name")) if x)
        row["log_level"] = "error" if row.get("status") == "Failed" else "info"
    from beeone_app.administration.report import report_structure

    # a row of a group is labelled with its date and time
    return report_structure.apply_list(
        REPORT, get_report_structure(filters), get_columns(), rows, detail=DETAIL,
        label=report_structure.labeller(doctypes={"user": "User", "object_type": "DocType"}),
        value=lambda row, key: row.get("communication_date") if key == DETAIL else row.get(key),
    )
