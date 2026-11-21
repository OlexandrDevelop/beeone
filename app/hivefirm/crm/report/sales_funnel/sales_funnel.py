"""CRM-012 report structure: Sales Funnel (1C: Отчет.ВоронкаПродаж).

Defines the filter and column contract only; the funnel calculation
(cohort / flow counting, conversion, forecast) belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'date_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'date_to', 'label': 'Period To', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'},
 {'fieldname': 'responsible', 'label': 'Responsible', 'fieldtype': 'Link', 'options': 'Employee'},
 {'fieldname': 'source', 'label': 'Source', 'fieldtype': 'Link', 'options': 'Lead Source'},
 {'fieldname': 'date_kind',
  'label': 'Date Kind',
  'fieldtype': 'Select',
  'options': 'lead_created\nstage_entered',
  'default': 'lead_created',
  'reqd': 1},
 {'fieldname': 'include_lost', 'label': 'Include Lost', 'fieldtype': 'Check', 'default': '1'},
 {'fieldname': 'weighted', 'label': 'Weighted Forecast', 'fieldtype': 'Check', 'default': '0'}]

COLUMNS = [{'fieldname': 'stage',
  'label': 'Funnel Stage',
  'fieldtype': 'Link',
  'width': 200,
  'options': 'Lead Stage'},
 {'fieldname': 'entered', 'label': 'Entered Stage', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'passed', 'label': 'Passed Further', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'conv_prev',
  'label': 'Conversion from Previous, %',
  'fieldtype': 'Percent',
  'width': 130},
 {'fieldname': 'conv_start',
  'label': 'Conversion from Start, %',
  'fieldtype': 'Percent',
  'width': 130},
 {'fieldname': 'lost_here', 'label': 'Lost at Stage', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'avg_days',
  'label': 'Average Days at Stage',
  'fieldtype': 'Float',
  'width': 130,
  'precision': 1},
 {'fieldname': 'amount',
  'label': 'Leads Amount',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'forecast',
  'label': 'Forecast',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'won_amount',
  'label': 'Won Amount',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return columns and calculated funnel rows for each lead stage."""
    import frappe

    filters = frappe._dict(filters or {})
    stages = frappe.get_all(
        "Lead Stage",
        fields=["name", "title", "sort_order", "probability", "stage_kind"],
        order_by="sort_order asc",
    )

    conds = []
    vals = {}
    if filters.get("responsible"):
        conds.append("responsible = %(responsible)s")
        vals["responsible"] = filters.responsible
    if filters.get("source"):
        conds.append("source = %(source)s")
        vals["source"] = filters.source
    if filters.get("date_from"):
        conds.append("period >= %(date_from)s")
        vals["date_from"] = filters.date_from
    if filters.get("date_to"):
        conds.append("period <= %(date_to)s")
        vals["date_to"] = f"{filters.date_to} 23:59:59"

    where = f"WHERE {' AND '.join(conds)}" if conds else ""
    entries = frappe.db.sql(f"""
        SELECT lead, stage, previous_stage, expected_amount
        FROM `tabLead Stage Register`
        {where}
        ORDER BY period ASC
    """, vals, as_dict=True)

    stage_entered = {s.title: set() for s in stages}
    stage_passed = {s.title: set() for s in stages}
    stage_lost = {s.title: set() for s in stages}
    stage_amount = {s.title: 0.0 for s in stages}

    lead_stages = {}
    for e in entries:
        st_title = e.stage
        for s in stages:
            if s.name == e.stage or s.title == e.stage:
                st_title = s.title
                break
        if st_title in stage_entered:
            stage_entered[st_title].add(e.lead)
            stage_amount[st_title] += float(e.expected_amount or 0.0)
        lead_stages.setdefault(e.lead, []).append(st_title)

    titles_order = [s.title for s in stages]
    for lead, visited in lead_stages.items():
        for i, st in enumerate(titles_order[:-1]):
            if st in visited:
                if any(other in visited for other in titles_order[i + 1:]):
                    stage_passed[st].add(lead)

    first_entered = len(stage_entered[titles_order[0]]) if titles_order and titles_order[0] in stage_entered else 0
    prev_entered = 0

    rows = []
    for s in stages:
        if s.stage_kind == "lost" and not int(filters.get("include_lost", 1)):
            continue
        ent = len(stage_entered.get(s.title, set()))
        pas = len(stage_passed.get(s.title, set()))
        lost = len(stage_lost.get(s.title, set()))

        conv_prev = round(ent / prev_entered * 100.0, 1) if prev_entered else (100.0 if ent else 0.0)
        conv_start = round(ent / first_entered * 100.0, 1) if first_entered else 0.0
        amt = stage_amount.get(s.title, 0.0)
        prob = float(s.probability or 0.0)
        forecast = round(amt * prob / 100.0, 2)

        rows.append({
            "stage": s.title,
            "stage_name": s.title,
            "entered": ent,
            "passed": pas,
            "conv_prev": conv_prev,
            "conv_start": conv_start,
            "lost_here": lost,
            "avg_days": 0.0,
            "amount": amt,
            "forecast": forecast,
            "won_amount": amt if s.stage_kind == "won" else 0.0,
        })
        prev_entered = ent

    return get_columns(), rows
