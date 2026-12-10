# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Reminders of the payment stages to the responsible of the counterparty (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А8). Daily: the open stages due from today
to +3 days or overdue, grouped by the user of the responsible employee of the counterparty; one Notification Log a day
per user (the mechanism of the cash desk alerts).
"""

import frappe
from frappe.utils import add_days, flt, getdate

DAYS_AHEAD = 3
MAX_LINES = 20
SUBJECT = "Платежі за графіком"


def _responsible_users(counterparties) -> dict:
    """{counterparty: user} of the responsible employees with a user."""
    rows = frappe.get_all("Counterparty", filters={"name": ["in", list(counterparties)]}, fields=["name", "responsible"])
    employees = {row.responsible for row in rows if row.responsible}
    users = dict(frappe.get_all("Employee", filters={"name": ["in", list(employees)]}, fields=["name", "user"], as_list=True)) if employees else {}
    return {row.name: users.get(row.responsible) for row in rows if users.get(row.responsible)}


def _already_sent(user, day) -> bool:
    return bool(
        frappe.db.exists(
            "Notification Log",
            {"for_user": user, "subject": ["like", f"{SUBJECT}%"], "creation": [">=", f"{day} 00:00:00"]},
        )
    )


def send_payment_reminders(today=None) -> int:
    """Create the reminders of the day; returns how many were sent."""
    from beeone_app.settlements import schedule_state

    today = getdate(today or frappe.utils.today())
    horizon = add_days(today, DAYS_AHEAD)
    stages = [row for row in schedule_state.stages({}, today) if row["rest"] > 0 and row["payment_date"] <= getdate(horizon)]
    if not stages:
        return 0
    users = _responsible_users({row["counterparty"] for row in stages if row["counterparty"]})
    by_user = {}
    for row in stages:
        user = users.get(row["counterparty"])
        if user:
            by_user.setdefault(user, []).append(row)
    sent = 0
    for user, rows in by_user.items():
        if not frappe.db.get_value("User", user, "enabled") or _already_sent(user, today):
            continue
        overdue = sum(1 for row in rows if row["overdue"] > 0)
        rows.sort(key=lambda r: (r["payment_date"], r["counterparty"] or ""))
        lines = [
            f"{row['counterparty']} — {row['planning_document_type']} {row['planning_document']}: "
            f"{frappe.utils.formatdate(row['payment_date'])}, {flt(row['rest'], 2)} {row['currency']}"
            + (f" (прострочено {row['overdue_days']} дн.)" if row["overdue"] > 0 else "")
            for row in rows[:MAX_LINES]
        ]
        first = rows[0]
        frappe.get_doc(
            {
                "doctype": "Notification Log",
                "for_user": user,
                "type": "Alert",
                "subject": f"{SUBJECT}: {len(rows)} етапів, прострочено {overdue}"[:140],
                "email_content": "<br>".join(frappe.utils.escape_html(line) for line in lines),
                "document_type": first["planning_document_type"],
                "document_name": first["planning_document"],
            }
        ).insert(ignore_permissions=True)
        sent += 1
    return sent
