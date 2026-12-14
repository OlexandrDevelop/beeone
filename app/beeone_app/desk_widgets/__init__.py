"""Desktop widgets of the manager (T-2762): the own widget types of BeeOne for every client (docs/platform/SHELL.md
§6.3.2). The data functions take the options the user chose (checked by the shell against the declared choices); the
render functions are `beeone.desk_widgets.*` (public/js/beeone_desk_widgets.js), the colours are the theme variables
only (public/css/beeone_desk_widgets.css).
"""

from frappe import _

from beeone_app.desk_widgets.common import OPTION_BUSINESS_LINE, OPTION_ORGANIZATION, option_period, translated
from beeone_app.desk_widgets.overdue import option_direction

PREFIX = "beeone_app."
MODULE = "beeone_app.desk_widgets"
# the icons of the shell sprite (ui.js) in the dialog «Додати віджет»
ICONS = {"sales_kpi": "cart", "sales_dynamics": "chart", "sales_by_line": "trending", "gross_margin": "trending",
         "budget": "wallet", "payment_plan": "calendar", "debts": "cash", "overdue_payments": "alert",
         "fop_actions": "plus", "fop_income": "trending", "fop_limit": "chart", "fop_due": "wallet",
         "fop_reports": "calendar", "fop_receipts": "cash"}
# the widgets «Мій ФОП» (T-2887): name, label, sizes, data function, the register the user must read; the order is the
# default order of the desktop of the administrator and the manager in the mode of the sole proprietor
FOP_WIDGETS = [
    ("fop_actions", "Швидкі дії", ["l", "m"], "fop.actions", "Organization"),
    ("fop_income", "Дохід ФОП", ["l"], "fop.income", "Tax Book Entry"),
    ("fop_limit", "Ліміт групи", ["l", "m"], "fop.limit", "Tax Book Entry"),
    ("fop_due", "До сплати", ["l"], "fop.due", "Budget Settlement"),
    ("fop_reports", "Звіти ФОП", ["m", "l"], "fop.reports", "Regulated Report"),
    ("fop_receipts", "Останні надходження", ["xl", "l"], "fop.receipts", "Tax Book Entry"),
]
FOP_ROLES = ("Адміністратор", "Керівник", "System Manager")


def beeone_widgets() -> dict:
    line, org = translated(OPTION_BUSINESS_LINE), translated(OPTION_ORGANIZATION)
    day_month = option_period()
    budget_period = option_period(choices=[["month", _("Month")], ["quarter", _("Quarter")], ["year", _("Year")]])

    def wtype(name, label, sizes, data, options, requires):
        return {"type": PREFIX + name, "label": label, "sizes": sizes, "data": f"{MODULE}.{data}", "icon": ICONS[name],
                "render": f"beeone.desk_widgets.{name}", "options": options, "requires": {"doctype": requires}}

    result = {
        "types": [
            wtype("sales_kpi", _("Sales and gross profit KPI"), ["l", "m"], "sales.kpi", [day_month, line, org], "Sales Register"),
            wtype("sales_dynamics", _("Sales and profit dynamics"), ["xl", "l"], "sales.dynamics", [day_month, line, org], "Sales Register"),
            wtype("sales_by_line", _("Sales by business line"), ["l"], "sales.by_business_line", [day_month, org], "Sales Register"),
            wtype("gross_margin", _("Gross margin, %"), ["s", "m"], "sales.margin", [day_month, line, org], "Sales Register"),
            wtype("budget", _("Budget: plan and actual"), ["xl", "l"], "budget.budget", [budget_period, line, org], "Budget Register"),
            wtype("payment_plan", _("Payment plan"), ["xl", "l"], "payments.payment_plan", [org], "Payment Calendar"),
            wtype("debts", _("Receivables and payables"), ["xl", "l"], "debts.debts", [line, org], "Customer Settlements"),
            # T-2779: the overdue stages of the payment schedules (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md, А9)
            wtype("overdue_payments", _("Overdue payments"), ["l", "m"], "overdue.overdue_payments", [option_direction(), org], "Payment Calendar"),
        ],
    }
    for name, label, sizes, data, requires in FOP_WIDGETS:
        result["types"].append(wtype(name, _(label), sizes, data, [], requires))
    from beeone_app.company.fop_mode import is_fop_mode

    if is_fop_mode():
        layout = [{"type": PREFIX + name, "size": sizes[0]} for name, _label, sizes, _data, _req in FOP_WIDGETS]
        result["defaults"] = {role: [dict(widget) for widget in layout] for role in FOP_ROLES}
    return result
