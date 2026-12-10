"""The daily check of the cash gaps (docs/гроші/звіт-платіжний-календар.md, «Попередження»): a notification of the system
to the responsible users with the first date of a gap and the sum that is missing."""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.mobile import events as mobile_events
from beeone_app.money.cash_forecast import summary
from beeone_app.money.cash_forecast.settings import get_settings

RECIPIENT_ROLES = ("Керівник", "Бухгалтер-обліковець")
LOG = "Notification Log"
REPORT = "Payment Calendar Report"


def responsible_users(organization):
    """Enabled users with a role of the managers; those restricted to other organizations are skipped."""
    from frappe.permissions import get_user_permissions

    names = set(frappe.get_all("Has Role", filters={"role": ("in", RECIPIENT_ROLES), "parenttype": "User"}, pluck="parent"))
    users = []
    for user in sorted(names - {"Administrator", "Guest"}):
        if not frappe.db.get_value("User", user, "enabled"):
            continue
        allowed = {entry.get("doc") for entry in (get_user_permissions(user) or {}).get("Organization", [])}
        if allowed and organization not in allowed:
            continue
        users.append(user)
    return users


def _already_sent(user, subject, today):
    return bool(frappe.db.exists(LOG, {"for_user": user, "subject": subject, "creation": (">=", getdate(today))}))


def check_cash_gaps(today=None) -> int:
    """For every organization: the first gap in the next `alert_days` days -> one notification per responsible user a
    day (the same gap is not repeated). Returns how many notifications were created."""
    settings = get_settings()
    if not int(settings.alert_enabled or 0):
        return 0
    today = getdate(today or nowdate())
    sent = 0
    for organization in frappe.get_all("Organization", pluck="name"):
        gap = summary.first_gap({organization}, today, add_days(today, int(settings.alert_days or 30)))
        if not gap:
            continue
        subject = (
            f"{organization}: касовий розрив з {gap['date']:%d.%m.%Y}, не вистачає {flt(gap['shortfall'], 2):,.2f}"
        ).replace(",", " ")[:140]
        content = (
            f"Організація {frappe.utils.escape_html(organization)}: перший касовий розрив {gap['date']:%d.%m.%Y}; "
            f"найглибший — {gap['min_date']:%d.%m.%Y}, залишок {flt(gap['min_balance'], 2):,.2f}; розривів за період: {gap['gaps']}."
        ).replace(",", " ")
        for user in responsible_users(organization):
            if _already_sent(user, subject, today):
                continue
            frappe.get_doc(
                {
                    "doctype": LOG,
                    "for_user": user,
                    "type": "Alert",
                    "subject": subject,
                    "email_content": content,
                    "document_type": "Report",
                    "document_name": REPORT,
                }
            ).insert(ignore_permissions=True)
            mobile_events.on_cash_gap(user, subject, content)  # T-2791: the same alert to the devices of the user
            sent += 1
    return sent
