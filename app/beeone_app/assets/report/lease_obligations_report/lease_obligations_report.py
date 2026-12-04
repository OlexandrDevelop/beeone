# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Script Report «Lease Obligations Report» (MAI-035): obligations under lease agreements on a date.

Source of truth: docs/майно/звіт-зобовʼязання-з-оренди.md. Rows: lease kind -> lessor -> lease agreement.
The finance obligation is the credit balance of 531 (subconto: lessor, contract); the operating off-balance value
is the debit balance of 01 of the lessor shared among its leases with an open receipt in proportion to the received value.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

from beeone_app.assets import enums, lease_state

LIABILITY_ACCOUNT = "531"
OFF_BALANCE_ACCOUNT = "01"
ROLES = ("Бухгалтер", "Керівник")
FINANCE, OPERATING = "finance", "operating"
# variant -> lease kind and the state it keeps
VARIANTS = {
    "finance_lease": {"label": "Фінансова оренда", "lease_kind": FINANCE, "state": None},
    "operating_lease": {"label": "Операційна оренда", "lease_kind": OPERATING, "state": "in_rent"},
}
STATES = {"not_received": "Не отримано", "in_rent": "В оренді", "returned": "Повернено"}
SUMS = (
    "liability_balance", "remaining_payments", "current_part", "long_term_part",
    "next_payment_amount", "off_balance_value", "monthly_rent",
)
TOTAL = "Разом"
REPORT = "Lease Obligations Report"
DETAIL = "lease"


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the lease kind, the lessor and the state; the lease agreement is the
    row itself. The default is the grouping of the report: kind → lessor → lease (a variant drops the kind).
    Resources: the current part over the long-term part, the next payment date over its amount, the value on 01
    over the monthly rent."""
    from beeone_app.administration.report import report_structure

    variant = VARIANTS.get((filters or {}).get("variant") or "")
    return report_structure.build(
        dimensions=[
            ("lease_kind", "Lease Kind"), ("counterparty", "Lessor"), ("state", "State"),
            (DETAIL, "Lease Agreement"),
        ],
        default=["counterparty", DETAIL] if variant else ["lease_kind", "counterparty", DETAIL],
        resources=[
            ("liability_parts", "Liability", ("current_part", "Current Part"), ("long_term_part", "Long-term Part")),
            ("next_payment", "Next Payment", ("next_payment_date", "Date"), ("next_payment_amount", "Amount")),
            ("operating", "Value on 01", ("off_balance_value", "Value on 01"), ("monthly_rent", "Monthly Rent")),
        ],
    )


def execute(filters=None):
    from beeone_app.administration.report import report_structure

    filters = frappe._dict(filters or {})
    check_access()
    apply_defaults(filters)
    validate_filters(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    filters._levels = report_structure.chosen_levels(structure, user_settings)
    return report_structure.stack(get_columns(), get_data(filters), structure, user_settings)


def check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def apply_defaults(filters):
    if not filters.get("report_date"):
        filters.report_date = nowdate()
    if not filters.get("organization"):
        from beeone_app.company.settings import get_setting

        filters.organization = frappe.db.get_value(
            "User Default", {"user": frappe.session.user}, "organization"
        ) or get_setting("default_organization")
    variant = VARIANTS.get(filters.get("variant") or "")
    if variant:
        filters.lease_kind = variant["lease_kind"]


def validate_filters(filters):
    if not filters.get("organization"):
        frappe.throw(_("Organization is not specified"))
    if filters.get("variant") and filters.variant not in VARIANTS:
        frappe.throw(_("Invalid variant: {0}").format(filters.variant))
    if filters.get("lease_kind") and filters.lease_kind not in (OPERATING, FINANCE):
        frappe.throw(_("Invalid lease kind: {0}").format(filters.lease_kind))


def get_columns():
    def money(fieldname, label):
        return {"fieldname": fieldname, "label": _(label), "fieldtype": "Currency", "width": 130, "precision": 2}

    return [
        {"fieldname": "lease", "label": _("Lease Agreement"), "fieldtype": "Data", "width": 260},
        {"fieldname": "object_name", "label": _("Object"), "fieldtype": "Data", "width": 180},
        {"fieldname": "state", "label": _("State"), "fieldtype": "Data", "width": 110},
        money("liability_balance", "Liability"),
        money("remaining_payments", "Remaining Payments"),
        money("current_part", "Current Part"),
        money("long_term_part", "Long-term Part"),
        {"fieldname": "next_payment_date", "label": _("Next Payment"), "fieldtype": "Date", "width": 110},
        money("next_payment_amount", "Next Payment Amount"),
        money("off_balance_value", "Value on 01"),
        money("monthly_rent", "Monthly Rent"),
    ]


def lease_state_on(lease, day) -> str:
    """«Не отримано» / «В оренді» / «Повернено» by the pairs of posted receipts and returns up to `day`."""
    if lease_state.open_receipt(lease, day):
        return "in_rent"
    day = getdate(day)
    received = any(getdate(row.posting_date) <= day for kind, row in lease_state.events(lease) if kind == "receipt")
    return "returned" if received else "not_received"


def _balances(organization, account, day, levels):
    from beeone_app.ledger import queries

    return queries.balance(organization, [account], day, levels=levels)


def liability_by_lease_key(organization, day) -> dict:
    """{(lessor, contract): credit balance of 531}."""
    result = {}
    for row in _balances(organization, LIABILITY_ACCOUNT, day, (1, 2)):
        lessor, contract = row["levels"]
        key = (lessor or "", contract or "")
        result[key] = result.get(key, 0.0) + flt(row["amount"])
    return {key: max(-value, 0.0) for key, value in result.items()}


def off_balance_by_lessor(organization, day) -> dict:
    """{lessor: debit balance of 01}."""
    result = {}
    for row in _balances(organization, OFF_BALANCE_ACCOUNT, day, (1,)):
        (lessor,) = row["levels"]
        result[lessor or ""] = result.get(lessor or "", 0.0) + flt(row["amount"])
    return {key: max(value, 0.0) for key, value in result.items()}


def schedule_figures(schedule, day) -> dict:
    """Columns of the payment schedule on `day`: remaining payments, current part (12 months), next payment."""
    day, border = getdate(day), add_months(getdate(day), 12)
    rows = sorted((r for r in schedule), key=lambda r: getdate(r.payment_date))
    future = [r for r in rows if getdate(r.payment_date) > day]
    past = [r for r in rows if getdate(r.payment_date) <= day]
    figures = {
        "remaining_payments": flt(sum(flt(r.amount) for r in future), 2),
        "current_part": flt(sum(flt(r.principal) for r in future if getdate(r.payment_date) <= border), 2),
        "next_payment_date": future[0].payment_date if future else None,
        "next_payment_amount": flt(future[0].amount, 2) if future else 0.0,
        "schedule_balance": flt(past[-1].balance, 2) if past else None,
    }
    return figures


def open_amount_shares(leases, day) -> dict:
    """{lease: share of the lessor's open received value} among the operating leases of one lessor."""
    amounts = {}
    for lease in leases:
        receipt = lease_state.open_receipt(lease, day)
        amounts[lease] = flt(receipt.amount) if receipt else 0.0
    total = sum(amounts.values())
    return {lease: (value / total if total else 0.0) for lease, value in amounts.items()}


def get_leases(filters) -> list:
    conditions = {"organization": filters.organization, "deletion_mark": 0}
    if filters.get("lease_kind"):
        conditions["lease_kind"] = filters.lease_kind
    if filters.get("counterparty"):
        conditions["counterparty"] = filters.counterparty
    return frappe.get_all(
        "Lease Agreement",
        filters=conditions,
        fields=[
            "name", "title", "lease_kind", "counterparty", "contract", "object_name",
            "monthly_rent", "recognised_value",
        ],
        order_by="lease_kind, counterparty, object_name, name",
        ignore_permissions=True,
    )


def get_data(filters):
    day = getdate(filters.report_date)
    variant = VARIANTS.get(filters.get("variant") or "")
    liabilities = liability_by_lease_key(filters.organization, day)
    off_balance = off_balance_by_lessor(filters.organization, day)
    leases = get_leases(filters)

    # operating leases of every lessor share its 01 balance (also those cut off by the state variant)
    shares = {}
    for lessor in {l.counterparty for l in leases if l.lease_kind == OPERATING}:
        names = [l.name for l in leases if l.lease_kind == OPERATING and l.counterparty == lessor]
        shares.update(open_amount_shares(names, day))

    lines = []
    for lease in leases:
        state = lease_state_on(lease.name, day)
        if variant and variant["state"] and state != variant["state"]:
            continue
        lines.append(_lease_line(lease, state, day, liabilities, off_balance, shares))
    if filters.get("_levels"):
        return _structure_tree(lines, filters._levels)
    return _tree(lines, filters, variant)


def _structure_tree(lines, levels):
    """The levels of the tab «Структура» over the lease lines; a total row at the end."""
    from beeone_app.administration.report import report_structure

    titles = report_structure.labeller(doctypes={"counterparty": "Counterparty"})

    def label(key, value):
        if key == "lease_kind" and value:
            return enums.label("lease_kind", value)
        return titles(key, value)

    data = report_structure.group_rows(lines, levels, SUMS, detail=DETAIL, label=label, label_field="lease")
    if lines:
        data.append(_sum_row(_(TOTAL), lines, 0))
    return data


def _lease_line(lease, state, day, liabilities, off_balance, shares):
    schedule = frappe.get_all(
        "Lease Schedule Row",
        filters={"parent": lease.name, "parenttype": "Lease Agreement"},
        fields=["payment_date", "amount", "principal", "balance"],
        order_by="payment_date, idx",
        ignore_permissions=True,
    )
    figures = schedule_figures([frappe._dict(r) for r in schedule], day)
    finance = lease.lease_kind == FINANCE
    liability = flt(liabilities.get((lease.counterparty or "", lease.contract or ""), 0.0), 2) if finance else 0.0
    current = figures["current_part"]
    line = frappe._dict(
        lease=lease.title or lease.name,
        lease_name=lease.name,
        lease_kind=lease.lease_kind,
        counterparty=lease.counterparty,
        object_name=lease.object_name,
        state=_(STATES[state]),
        liability_balance=liability,
        remaining_payments=figures["remaining_payments"],
        current_part=current,
        long_term_part=max(flt(liability - current, 2), 0.0),
        next_payment_date=figures["next_payment_date"],
        next_payment_amount=figures["next_payment_amount"],
        off_balance_value=0.0,
        monthly_rent=0.0,
        # the next payment is shown in red when it is overdue: its date is before the report date, or the
        # liability exceeds the balance of the schedule on the date (a due payment is not paid)
        overdue=False,
    )
    if figures["next_payment_date"] and getdate(figures["next_payment_date"]) < day:
        line.overdue = True
    if finance and figures["schedule_balance"] is not None and liability - figures["schedule_balance"] > 0.005:
        line.overdue = True
    if not finance:
        line.monthly_rent = flt(lease.monthly_rent, 2)
        line.off_balance_value = flt(off_balance.get(lease.counterparty or "", 0.0) * shares.get(lease.name, 0.0), 2)
    return line


def _sum_row(label, lines, indent, **extra):
    row = frappe._dict(lease=label, indent=indent, is_group=1, bold=1, **extra)
    for key in SUMS:
        row[key] = flt(sum(flt(line.get(key)) for line in lines), 2)
    return row


def _tree(lines, filters, variant):
    """Lease kind -> lessor -> lease (the variants drop the kind level); a total row at the end."""
    data = []
    by_kind = {}
    for line in lines:
        by_kind.setdefault(line.lease_kind, []).append(line)
    for kind in (FINANCE, OPERATING):
        kind_lines = by_kind.get(kind)
        if not kind_lines:
            continue
        indent = 0
        if not variant:
            data.append(_sum_row(enums.label("lease_kind", kind), kind_lines, 0))
            indent = 1
        lessors = {}
        for line in kind_lines:
            lessors.setdefault(line.counterparty or "", []).append(line)
        for lessor, group in sorted(lessors.items(), key=lambda item: _title("Counterparty", item[0])):
            data.append(_sum_row(_title("Counterparty", lessor), group, indent))
            for line in sorted(group, key=lambda l: (l.lease or "")):
                line.indent = indent + 1
                data.append(line)
    if lines:
        data.append(_sum_row(_(TOTAL), lines, 0))
    return data


def _title(doctype, name):
    if not name:
        return ""
    from frappe.desk.search import get_link_title

    return get_link_title(doctype, name) or name


@frappe.whitelist()
def card_filters(lease, report_date):
    """Filters of the «Ledger Account Card» of 531 for the lease: its organization, contract and lessor."""
    if not set(ROLES) & set(frappe.get_roles()) and frappe.session.user != "Administrator":
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    values = frappe.db.get_value("Lease Agreement", lease, ["organization", "counterparty", "contract"], as_dict=True)
    selection = {"counterparty": values.counterparty}
    if values.contract:
        selection["contract"] = values.contract
    day = getdate(report_date)
    return {
        "account": LIABILITY_ACCOUNT,
        "organization": values.organization,
        "date_from": day.replace(month=1, day=1),
        "date_to": day,
        "subconto_filters": frappe.as_json(selection),
    }
