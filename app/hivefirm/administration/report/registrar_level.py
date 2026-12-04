# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The grouping «Документ-реєстратор» of the reports over a register (user 2026-11-23: to study the movements of the
stock, the settlements, the reserves), as in 1C.

A report that offers it reads the movements of the period with their registrar (`select_sql` / `GROUP_SQL`); the
movements before the period have no registrar and make the row «Залишок на початок». The value of the dimension is
`KEY` = "<registrar type>\x1f<registrar>" (the names of two DocTypes may meet). The group of a document is shown as in
1C («Видаткова накладна БМ… від 04.11.2026», beeone presentation), the groups go in the order of the documents, and
the balances run: the opening of a document is the closing of the one before (`run_balances`). A double click on the
group opens the document (`bo_document`, beeone report drill-down).
"""

import frappe
from frappe import _

KEY = "registrar"
LABEL = "Документ-реєстратор"
OPENING = "Залишок на початок"
SEP = "\x1f"


def dimension():
    return {"key": KEY, "label": _(LABEL)}


def select_sql(alias="s", date_param="date_from"):
    """The columns of a register query: the registrar of a movement of the period (empty before it) and its moment."""
    in_period = f"{alias}.`posting_date` >= %({date_param})s"
    return (
        f"case when {in_period} then concat({alias}.`registrar_type`, '{SEP}', {alias}.`registrar`) else '' end as `{KEY}`, "
        f"min(case when {in_period} then {alias}.`posting_date` end) as `_reg_date`, "
        f"min(case when {in_period} then {alias}.`posting_time` end) as `_reg_time`"
    )


def group_sql(alias="s", date_param="date_from"):
    """The GROUP BY term of the registrar (the same expression as in `select_sql`)."""
    return (
        f"case when {alias}.`posting_date` >= %({date_param})s "
        f"then concat({alias}.`registrar_type`, '{SEP}', {alias}.`registrar`) else '' end"
    )


def split(value):
    """(doctype, name) of a key; (None, None) for the opening balance."""
    if not value or SEP not in value:
        return None, None
    doctype, name = value.split(SEP, 1)
    return doctype, name


def titles(values):
    """{key: presentation} of the registrar keys; the empty key is «Залишок на початок»."""
    from frappe.beeone.presentation import document_titles

    pairs = [split(v) for v in values if v]
    found = document_titles(pairs)
    out = {"": _(OPENING)}
    for value in values:
        if value:
            out[value] = found.get(split(value), split(value)[1])
    return out


def _time(value):
    """A posting time as "HH:MM:SS" (a TIME of MariaDB comes as a timedelta: "9:05:00" would sort after "10:00:00")."""
    if value in (None, ""):
        return ""
    if hasattr(value, "total_seconds"):
        seconds = int(value.total_seconds())
        return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
    text = str(value)
    return text.zfill(8) if len(text.split(".")[0]) == 7 else text


def moment(rows):
    """The sort key of a registrar group: the opening first, then by the first movement of the document."""
    dates = [(str(r.get("_reg_date") or ""), _time(r.get("_reg_time"))) for r in rows if r.get("_reg_date")]
    return (1, *min(dates)) if dates else (0, "", "")


def document(value, title=None):
    """`bo_document` of a group row (the drill-down «Open»)."""
    doctype, name = split(value)
    return {"doctype": doctype, "name": name, "title": title} if doctype else None


def run_balances(nodes, balances, finish=None):
    """Running balances over the sibling registrar groups (in their order): `balances` are (opening, receipt, expense,
    closing) field names with `expense` positive, or (opening, turnover, closing) with a signed turnover; the
    opening of the first is the opening of all of them. `finish(node)` recomputes the derived fields."""
    for fields in balances:
        opening = fields[0]
        running = sum(frappe.utils.flt(n.get(opening)) for n in nodes)
        for node in nodes:
            node[opening] = running
            if len(fields) == 4:
                _o, receipt, expense, closing = fields
                running = running + frappe.utils.flt(node.get(receipt)) - frappe.utils.flt(node.get(expense))
            else:
                _o, turnover, closing = fields
                running = running + frappe.utils.flt(node.get(turnover))
            node[closing] = running
    if finish:
        for node in nodes:
            finish(node)
