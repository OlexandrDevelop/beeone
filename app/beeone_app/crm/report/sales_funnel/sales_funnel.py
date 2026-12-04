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


REPORT = "Sales Funnel"


def get_report_structure(filters=None):
    """The tab «Структура»: the funnel is a sequence of stages with conversions from the previous one, so the stage
    is the only level. Resources: entered over passed further, the leads amount over the forecast."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[("stage", "Funnel Stage")],
        default=["stage"],
        resources=[
            ("flow", "Entered Stage", ("entered", "Entered Stage"), ("passed", "Passed Further")),
            ("amounts", "Leads Amount", ("amount", "Leads Amount"), ("forecast", "Forecast")),
        ],
    )


def execute(filters=None):
    """Cohort/flow transitions; empty unrelated stages never change the cohort base."""
    import frappe
    from frappe.utils import getdate, get_datetime, flt, cint, nowdate

    filters = frappe._dict(filters or {})
    end = getdate(filters.date_to or nowdate())
    start = getdate(filters.date_from or end.replace(day=1))
    if start > end:
        frappe.throw(frappe._("Invalid reporting period"))
    stages = frappe.get_list("Lead Stage", fields=["name", "title", "sort_order", "probability", "stage_kind"],
                             order_by="sort_order, name", limit_page_length=0)
    by_name = {stage.name: stage for stage in stages}
    aliases = {stage.title: stage.name for stage in stages}
    def stage_key(value):
        return value if value in by_name else aliases.get(value)
    cohort = filters.get("date_kind", "lead_created") == "lead_created"
    conditions = {key: filters[key] for key in ("source", "responsible") if filters.get(key)}
    if cohort:
        conditions["created_on"] = ["between", [start, end]]
    leads = frappe.get_list("Lead", filters=conditions,
        fields=["name", "counterparty", "converted_on"], limit_page_length=0)
    lead_by_name = {lead.name: lead for lead in leads}
    facts = {stage.name: dict(entered=set(), passed=set(), lost=set(), durations=[], amount=0.0, won_amount=0.0)
             for stage in stages}
    if not leads:
        from beeone_app.administration.report import report_structure

        return report_structure.apply_list(REPORT, get_report_structure(filters), get_columns(), [], detail="stage")
    histories = frappe.get_list("Lead Stage Register", filters={
        "lead": ["in", list(lead_by_name)], "period": ["<=", f"{end} 23:59:59.999999"],
    }, fields=["lead", "stage", "previous_stage", "period", "status", "expected_amount"],
        order_by="period, creation, name", limit_page_length=0)
    previous, latest = {}, {}
    for entry in histories:
        key = stage_key(entry.stage)
        if not key:
            continue
        day = getdate(entry.period)
        included = cohort or start <= day <= end
        if included:
            facts[key]["entered"].add(entry.lead)
        old = previous.get(entry.lead)
        old_key = stage_key(entry.previous_stage) or (old[0] if old else None)
        if old_key and old_key != key and included:
            if by_name[key].stage_kind == "lost":
                facts[old_key]["lost"].add(entry.lead)
            elif by_name[key].stage_kind == "won" or by_name[key].sort_order > by_name[old_key].sort_order:
                facts[old_key]["passed"].add(entry.lead)
            if old:
                facts[old_key]["durations"].append(max((get_datetime(entry.period) - old[1]).total_seconds(), 0) / 86400)
        previous[entry.lead] = (key, get_datetime(entry.period))
        latest[entry.lead] = (key, flt(entry.expected_amount))
    for key, amount in latest.values():
        facts[key]["amount"] += amount
    converted = {lead.counterparty: lead.name for lead in leads if lead.counterparty and lead.converted_on
                 and start <= getdate(lead.converted_on) <= end}
    if converted:
        for sale in frappe.get_list("Sales Register", filters={"counterparty": ["in", list(converted)],
            "posting_date": ["between", [start, end]]},
            fields=["counterparty", "direction", "amount"], limit_page_length=0):
            last = latest.get(converted[sale.counterparty])
            if last and by_name[last[0]].stage_kind == "won":
                facts[last[0]]["won_amount"] += flt(sale.amount) * (-1 if sale.direction == "expense" else 1)
    base = len(leads) if cohort else next((len(facts[s.name]["entered"]) for s in stages if facts[s.name]["entered"]), 0)
    previous_open = 0
    rows = []
    for stage in stages:
        fact = facts[stage.name]
        count = len(fact["entered"])
        if stage.stage_kind == "lost" and not cint(filters.get("include_lost", 1)):
            continue
        durations = fact["durations"]
        rows.append(dict(stage=stage.name, stage_name=stage.title, entered=count, passed=len(fact["passed"]),
            lost_here=len(fact["lost"]), conv_start=flt(count / base * 100, 1) if base else 0,
            conv_prev=flt(count / previous_open * 100, 1) if previous_open else (100 if count and stage.stage_kind == "open" else 0),
            avg_days=flt(sum(durations) / len(durations), 1) if durations else 0,
            amount=flt(fact["amount"], 2), probability=flt(stage.probability),
            forecast=flt(fact["amount"] * flt(stage.probability) / 100 if cint(filters.weighted) else fact["amount"], 2),
            won_amount=flt(fact["won_amount"], 2)))
        if stage.stage_kind == "open":
            previous_open = count
    from beeone_app.administration.report import report_structure

    return report_structure.apply_list(REPORT, get_report_structure(filters), get_columns(), rows, detail="stage")
