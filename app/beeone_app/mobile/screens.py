"""Screens of the mobile interface of the manager (`/m`, T-2791; docs/компанія/мобільний-застосунок-керівника.md).

A screen is `data(params) -> {"blocks": [...]}` for the shell of the core (`frappe.beeone.mobile`), which draws the blocks.
The figures are not counted here: every number comes from the function of the desktop widget or of the report that shows
it on the desk (the same rights, the same organization restrictions), so the phone and the desk agree. A part the user
may not read becomes a `locked` block; a part without data is an empty state, never made-up figures.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.company.dashboard import params as dashboard_params
from beeone_app.company.dashboard import widgets_money, widgets_sales
from beeone_app.company import fop_mode
from beeone_app.desk_widgets import common, debts, payments, sales
from beeone_app.desk_widgets import fop as fop_widgets

REQUEST = "Payment Request"
SALES_PERIODS = ("day", "week", "month")
TOP_CLIENTS = 5
DEBT_ROWS = 10
PAYMENT_ROWS = 8


def screens() -> list:
    """The hook `beeone_mobile_screens`: the screens of the app (the tab, the DocType whose read right opens the screen)."""
    prefix = "beeone_app.mobile.screens."
    fop = [{"id": "fop", "label": "Мій ФОП", "tab": "today", "data": prefix + "fop_screen", "requires": "Tax Book Entry"}] \
        if fop_mode.is_fop_mode() else []
    return [
        *fop,
        {"id": "today", "label": _("Сьогодні"), "tab": "today", "data": prefix + "today", "requires": "Cash Balance"},
        {"id": "money", "label": _("Гроші"), "tab": "money", "data": prefix + "money", "requires": "Cash Balance"},
        {"id": "sales", "label": _("Продажі"), "tab": "sales", "data": prefix + "sales_screen", "requires": "Sales Register"},
        {"id": "approvals", "label": _("Погодження"), "tab": "approvals", "data": prefix + "approvals", "requires": REQUEST},
        {"id": "debts", "label": _("Борги"), "tab": "more", "data": prefix + "debts_screen", "requires": "Customer Settlements"},
    ]


# --------------------------------------------------------------------------- helpers


def _locked(title=None) -> dict:
    return {"type": "locked", "text": (title + ": " if title else "") + _("немає права на перегляд")}


def _guard(title, fn, *args):
    """The blocks of `fn`, or the lock when the user has no right to its source."""
    try:
        return fn(*args)
    except frappe.PermissionError:
        return [_locked(title)]


def _tone(value):
    return "bad" if value < 0 else None


def _slug_href(doctype, name):
    if not (doctype and name and frappe.db.exists("DocType", doctype)):
        return None
    return f"/desk/{frappe.scrub(doctype).replace('_', '-')}/{name}"


def cash_figures() -> dict | None:
    """The cash of the accounts and cash desks as the widget «Гроші» of the monitor (None without the right)."""
    data = widgets_money.compute_cash({})
    if data is None:
        raise frappe.PermissionError
    return data


def _cash_block(data: dict) -> dict:
    total = float(data.get("value") or 0)
    return {"type": "kpi", "label": _("Гроші на рахунках і в касах"), "value": total, "currency": common.currency(),
            "hint": data.get("caption") or ""}


def _cash_rows(data: dict) -> list:
    rows = data.get("rows") or []
    names = {"bank": common.titles("Bank Account", [r["cash_account"] for r in rows if r["cash_kind"] == "bank"], "title"),
             "cash": common.titles("Cash Box", [r["cash_account"] for r in rows if r["cash_kind"] != "bank"], "title")}
    return [{"title": names["bank" if r["cash_kind"] == "bank" else "cash"].get(r["cash_account"]) or r["cash_account"],
             "subtitle": _("Рахунок") if r["cash_kind"] == "bank" else _("Каса"), "value": float(r["amount_currency"]),
             "currency": r["currency"]} for r in rows]


def _plan(days: int) -> dict:
    return payments.payment_plan({"days": days})


def _gap_block(plan: dict, days: int) -> dict:
    gap = plan.get("first_gap")
    if not gap:
        return {"type": "kpi", "label": _("Касовий розрив"), "text": _("Розривів немає"), "tone": "ok",
                "hint": _("прогноз на {0} днів").format(payments.GAP_HORIZON_DAYS)}
    return {"type": "kpi", "label": _("Перший касовий розрив: {0}").format(frappe.utils.formatdate(gap["date"])),
            "value": flt(gap["shortfall"], 2), "currency": plan["currency"], "tone": "bad",
            "hint": _("не вистачає; розривів: {0}").format(gap["gaps"])}


# --------------------------------------------------------------------------- Мій ФОП

PAY_HREF = "/app/fop-taxes"


def fop_screen(params=None) -> dict:
    """The screen «Мій ФОП» (T-2900): the figures of the desktop widgets of `desk_widgets/fop.py`, nothing counted here."""
    blocks = []

    def income_part():
        data = fop_widgets.income()
        if data.get("empty"):
            return []
        cur = data["currency"]
        return [{"type": "kpis", "items": [
            {"label": "Дохід: " + data["quarter_label"], "value": data["quarter"], "currency": cur},
            {"label": "Дохід: " + data["year_label"], "value": data["year"], "currency": cur}]}]

    def limit_part():
        data = fop_widgets.limit()
        if data.get("empty"):
            return []
        tone = {"danger": "bad", "warning": "warn"}.get(data["level"])
        return [{"type": "kpi", "label": "Ліміт доходу, " + data["year_label"], "text": f"{data['share']:g}%", "tone": tone,
                 "hint": f"Залишок: {data['left']:,.2f} {data['currency']}".replace(",", " ")}]

    def due_part():
        data = fop_widgets.due()
        if data.get("empty"):
            return [{"type": "list", "title": "До сплати", "items": [], "empty": "Платежів до сплати немає"}]
        items = [{"title": i["label"], "subtitle": f"{i['period']} · до {frappe.utils.formatdate(i['deadline'])}",
                  "value": i["amount"], "currency": data["currency"], "tone": "bad" if i["overdue"] else None,
                  "href": PAY_HREF} for i in data["items"]]
        items.append({"title": "Сплатити", "subtitle": "Квитанція з QR-кодом", "value": data["total"],
                      "currency": data["currency"], "href": PAY_HREF})
        return [{"type": "list", "title": "До сплати", "items": items, "empty": ""}]

    def reports_part():
        data = fop_widgets.reports()
        if data.get("empty"):
            return []
        return [{"type": "kpi", "label": data["title"] or "Звіт", "text": data["state_label"],
                 "hint": f"{data['period']} · до {frappe.utils.formatdate(data['deadline'])}".strip(" ·")}]

    for title, part in (("Дохід", income_part), ("Ліміт", limit_part), ("До сплати", due_part), ("Звіти", reports_part)):
        blocks += _guard(title, part)
    return {"blocks": blocks}


# --------------------------------------------------------------------------- Сьогодні


def today(params=None) -> dict:
    blocks = []

    def money_part():
        data = cash_figures()
        out = [_cash_block(data)]
        plan = _plan(payments.DAYS)
        return [*out, _gap_block(plan, payments.DAYS)]

    blocks += _guard(_("Гроші"), money_part)

    def sales_part():
        sales._check()
        day = sales.totals({}, common.today(), common.today())
        return [{"type": "kpi", "label": _("Продажі за день"), "value": day["revenue"], "currency": common.currency(), "size": "m"}]

    def orders_part():
        data = widgets_sales.compute_orders({})
        if data is None:
            raise frappe.PermissionError
        new = frappe.get_list("Customer Order", filters={"posting_date": str(common.today()), "deletion_mark": 0, "docstatus": 1},
                              fields=[{"COUNT": "name", "as": "n"}], limit_page_length=0, order_by=None)
        return [{"type": "kpi", "label": _("Відкриті замовлення"),
                 "text": str(int(data.get("open_orders") or 0)), "size": "m",
                 "hint": _("нових сьогодні: {0}").format(int((new[0].n if new else 0) or 0))}]

    cards = [*_guard(_("Продажі"), sales_part), *_guard(_("Замовлення"), orders_part)]
    blocks.append({"type": "kpis", "items": [c for c in cards if c["type"] == "kpi"]})
    blocks += [c for c in cards if c["type"] != "kpi"]
    return {"blocks": blocks}


# --------------------------------------------------------------------------- Гроші


def money(params=None) -> dict:
    days = payments.GAP_HORIZON_DAYS
    blocks = []

    def part():
        data = cash_figures()
        plan = _plan(days)
        out = [_cash_block(data), _gap_block(plan, days)]
        out.append({"type": "chart", "kind": "line", "title": _("Прогноз залишку на {0} днів").format(days),
                    "labels": [frappe.utils.formatdate(d, "dd.MM") for d in plan["days"]],
                    "series": [{"values": plan["forecast"]}], "footer": _("Не вистачає — лінія нижче нуля") if plan["gap"] else ""})
        out.append({"type": "kpis", "items": [
            {"label": _("Надходження"), "value": plan["receipts"], "currency": plan["currency"]},
            {"label": _("Платежі"), "value": plan["planned"], "currency": plan["currency"]}]})
        out.append({"type": "list", "title": _("Рахунки й каси"), "items": _cash_rows(data), "empty": _("Немає залишків")})
        out.append({"type": "list", "title": _("Ближчі платежі"), "items": _payment_items(plan), "empty": _("Платежів немає")})
        return out

    blocks += _guard(_("Гроші"), part)
    return {"blocks": blocks}


def _payment_items(plan: dict) -> list:
    items = []
    for row in plan["calendar"]:
        if row["status"] == "paid":
            continue
        items.append({
            "title": row["counterparty_label"], "subtitle": f"{frappe.utils.formatdate(row['date'])} · {row['document_label']}".strip(" ·"),
            "value": row["amount"], "currency": plan["currency"], "tone": "bad" if row["overdue"] else None,
            "detail": [[_("Дата"), frappe.utils.formatdate(row["date"])], [_("Документ"), row["document_label"]],
                       [_("Контрагент"), row["counterparty_label"]]],
            "href": _slug_href(row["doctype"], row["document"]),
        })
    return items[:PAYMENT_ROWS]


# --------------------------------------------------------------------------- Продажі


def _sales_range(period: str):
    end = common.today()
    if period == "day":
        return end, end
    return dashboard_params.period_range(period, end)


def sales_screen(params=None) -> dict:
    period = (params or {}).get("period")
    period = period if period in SALES_PERIODS else "month"
    blocks = [{"type": "switch", "param": "period", "value": period,
               "options": [["day", _("День")], ["week", _("Тиждень")], ["month", _("Місяць")]]}]

    def part():
        sales._check()
        start, end = _sales_range(period)
        total = sales.totals({}, start, end)
        cur = common.currency()
        out = [{"type": "kpi", "label": _("Виручка"), "value": total["revenue"], "currency": cur},
               {"type": "kpis", "items": [
                   {"label": _("Валовий прибуток"), "value": total["gross_profit"], "currency": cur, "tone": _tone(total["gross_profit"])},
                   {"label": _("Маржа"), "text": f"{total['margin']}%" if total["margin"] is not None else "—"}]}]
        chart_start = start if period != "day" else frappe.utils.add_days(end, -6)
        by_day = {str(r.posting_date): flt(r.amount, 2) for r in sales._sums({}, chart_start, end, "posting_date")}
        days, day = [], getdate(chart_start)
        while day <= getdate(end):
            days.append(str(day))
            day = frappe.utils.add_days(day, 1)
        out.append({"type": "chart", "kind": "bars", "title": _("Виручка по днях"), "labels": [frappe.utils.formatdate(d, "dd.MM") for d in days],
                    "series": [{"values": [by_day.get(d, 0.0) for d in days]}]})
        out.append({"type": "list", "title": _("Топ клієнтів"), "items": _top_clients(start, end, cur), "empty": _("Продажів немає")})
        return out

    return {"blocks": blocks + _guard(_("Продажі"), part)}


def _top_clients(start, end, currency) -> list:
    rows = [r for r in sales._sums({}, start, end, "counterparty") if flt(r.amount, 2)]
    rows.sort(key=lambda r: -flt(r.amount))
    rows = rows[:TOP_CLIENTS]
    names = common.titles("Counterparty", [r.counterparty for r in rows], field="counterparty_name")
    return [{"title": names.get(r.counterparty) or _("Без контрагента"), "value": flt(r.amount, 2), "currency": currency} for r in rows]


# --------------------------------------------------------------------------- Борги


def _overdue_items(register: str, today_date, title_prefix: str, currency: str) -> list:
    docs = [d for d in debts.open_documents(register, today_date) if d["due_date"] < today_date]
    docs.sort(key=lambda d: -d["balance"])
    docs = docs[:DEBT_ROWS]
    names = common.titles("Counterparty", [d["counterparty"] for d in docs], field="counterparty_name")
    items = []
    for d in docs:
        days = (today_date - d["due_date"]).days
        label = f"{_(d['doctype'])} {d['document']}" if d["doctype"] else (d["document"] or "")
        items.append({
            "title": names.get(d["counterparty"]) or _("Без контрагента"),
            "subtitle": _("прострочено {0} дн. · {1}").format(days, label), "value": flt(d["balance"], 2), "currency": currency, "tone": "bad",
            "detail": [[_("Документ"), label], [_("Строк оплати"), frappe.utils.formatdate(d["due_date"])], [_("Прострочено, дн."), str(days)],
                       [_("Залишок боргу"), f"{flt(d['balance'], 2):,.2f}".replace(",", " ")]],
            "href": _slug_href(d["doctype"], d["document"]),
        })
    return items


def debts_screen(params=None) -> dict:
    def part():
        data = debts.debts({})
        cur, now = data["currency"], common.today()
        recv = data["receivables"]
        out = [{"type": "kpis", "items": [
            {"label": _("Нам винні"), "value": recv["total"], "currency": cur},
            {"label": _("З них прострочено"), "value": recv["overdue"], "currency": cur, "tone": "bad" if recv["overdue"] else None}]}]
        pay = data.get("payables")
        if pay:
            out.append({"type": "kpis", "items": [
                {"label": _("Ми винні"), "value": pay["total"], "currency": cur},
                {"label": _("З них прострочено"), "value": pay["overdue"], "currency": cur, "tone": "bad" if pay["overdue"] else None}]})
        out.append({"type": "list", "title": _("Прострочені покупці"), "items": _overdue_items(debts.CUSTOMERS, now, "", cur), "empty": _("Прострочення немає")})
        if pay:
            out.append({"type": "list", "title": _("Прострочено постачальникам"), "items": _overdue_items(debts.SUPPLIERS, now, "", cur),
                        "empty": _("Прострочення немає")})
        return out

    return {"blocks": _guard(_("Борги"), part)}


# --------------------------------------------------------------------------- Погодження


def can_decide(user=None) -> bool:
    from beeone_app.money.doctype.payment_request import payment_request

    roles = set(frappe.get_roles(user or frappe.session.user))
    return bool(roles & set(payment_request._transitions()[("pending", "approved")]["roles"]))


def pending_requests() -> list:
    return frappe.get_list(
        REQUEST, filters={"approval_state": "pending", "deletion_mark": 0},
        fields=["name", "number", "counterparty", "document_amount", "currency", "payment_date", "payment_purpose", "organization", "requester", "comment"],
        order_by="payment_date asc, creation asc", limit_page_length=100,
    )


def approvals(params=None) -> dict:
    rows = pending_requests()
    names = common.titles("Counterparty", [r.counterparty for r in rows], field="counterparty_name")
    items = []
    for r in rows:
        title = names.get(r.counterparty) or _("Без контрагента")
        items.append({
            "name": r.name, "number": r.number or r.name, "title": title, "subtitle": r.payment_purpose or "", "amount": flt(r.document_amount, 2),
            "currency": r.currency, "date": frappe.utils.formatdate(r.payment_date) if r.payment_date else "",
            "detail": [[_("Контрагент"), title], [_("Сума"), f"{flt(r.document_amount, 2):,.2f} {r.currency or ''}".replace(",", " ")],
                       [_("Дата платежу"), frappe.utils.formatdate(r.payment_date) if r.payment_date else ""],
                       [_("Призначення"), r.payment_purpose or ""], [_("Організація"), r.organization or ""]],
            "href": _slug_href(REQUEST, r.name),
        })
    return {"blocks": [{"type": "approvals", "items": items, "can_decide": can_decide(), "empty": _("Заявок на погодження немає"),
                        "approve": "beeone_app.mobile.screens.approve", "reject": "beeone_app.mobile.screens.reject"}]}


def _decide(name: str, command: str, comment: str | None):
    from beeone_app.money.doctype.payment_request import payment_request

    frappe.has_permission(REQUEST, "read", name, throw=True)
    comment = (comment or "").strip()
    state = getattr(payment_request, command)(name, comment) if command == "reject" else payment_request.approve(name)
    if comment:
        frappe.get_doc(REQUEST, name).add_comment("Comment", comment)
    return state


@frappe.whitelist(methods=["POST"])
def approve(name: str, comment: str | None = None) -> dict:
    """Approve the request from the phone: the rights and the state machine are those of the document (only «Керівник»)."""
    return {"name": name, "approval_state": _decide(name, "approve", comment)}


@frappe.whitelist(methods=["POST"])
def reject(name: str, comment: str | None = None) -> dict:
    """Reject the request from the phone: the comment is the reason (required)."""
    return {"name": name, "approval_state": _decide(name, "reject", comment)}
