# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Tools and context of the AI assistant for mode «ФОП» (hooks beeone_ai_tools / beeone_ai_context, T-2901).

Active only when the site has `use_fop_mode` (every plan since 2026-12-15, `fop_premium()`); otherwise `tools()` is `[]`
and `context()` is empty. Every figure comes from the registers the sections of mode «ФОП» use (`fop_taxes`,
`limits`, `fop_income.classify`): the model only chooses a tool and explains the result. The model itself is called by
the core agent alone. Nothing here writes: the invoice of `fop_prepare_invoice` is a draft in the cache, which the page
«Виставити рахунок» takes (`take_draft`) and the user saves.
"""

import calendar

import frappe
from frappe import _
from frappe.beeone.ai.tools import link_of
from frappe.utils import cint, flt, getdate, nowdate

from beeone_app.ai.tools import DATE, ORG, _need_read, _organization, _schema

LIMIT_BASIS = "ПКУ п. 291.4; наслідки — п. 293.4, пп. 298.2.3"
MAX_CANDIDATES = 5
MAX_ROWS = 30
LEVELS = {"ok": "below 80 %", "warning": "80–95 %", "danger": "above 95 %"}
NOT_INCOME = "loan, the owner's own money, a refund from a supplier, a transfer between own accounts, a sale of currency"


def _active():
    from beeone_app.company.fop_mode import fop_premium, is_fop_mode

    return bool(is_fop_mode() and fop_premium())


# ------------------------------------------------------------------ context


def context(_context):
    if not _active():
        return ""
    from beeone_app.company.policy import last_values
    from beeone_app.company.tax_parameters import ep_rate_for
    from beeone_app.desk_widgets import fop as widgets
    from beeone_app.finance.report.income_expense_cash_report import limits
    from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _main_organization

    lines = ["The site is in mode «ФОП»: the user is a sole proprietor (ФОП) on the single tax."]
    org = widgets.organization() or _main_organization()
    today = getdate(nowdate())
    policy = last_values(org, today) if org else None
    group = {"simplified_1": 1, "simplified_2": 2, "simplified_3": 3}.get(policy.tax_system) if policy else None
    if group:
        rate = ep_rate_for(policy.tax_system, policy.vat_payer, org, today)
        text = f"Single tax group {group}"
        if rate is not None:
            text += f", rate {flt(rate):g} %" + (" of the income" if group == 3 else " of the base of the month")
        limit = limits.get_income_limit(org, today)
        if limit:
            used = widgets._sum(widgets._incomes(org, today.replace(month=1, day=1), today), today.replace(month=1, day=1), today)
            text += f"; the income limit of {today.year} is {flt(limit, 2):,.2f} UAH, the income so far {used:,.2f} UAH ({limits.limit_share(used, limit):g} % of the limit)"
        lines.append(text + ".")
    lines.append("Taxes, the limit and the income: take them only from the tools fop_*, never count them yourself; give the amounts and the dates together with the explanation (`explain`) the tool returns.")
    lines.append(f"Not an income of a sole proprietor: {NOT_INCOME}. To check a receipt use fop_is_income.")
    lines.append("An invoice for a client: fop_prepare_invoice only prepares a draft and gives a link; the user opens it, checks and saves it himself.")
    return "\n".join(lines)


# ------------------------------------------------------------------ tools


def _day(value):
    return getdate(value) if value else getdate(nowdate())


def fop_taxes_due(year=None, on_date=None, organization=None):
    from beeone_app.tax_reporting import fop_taxes

    _need_read("Budget Settlement")
    organization = _organization(organization)
    if cint(year):
        year = cint(year)
        on = getdate(f"{year}-12-31")
    else:
        on = _day(on_date)
        year = on.year
    rows = [r for r in fop_taxes.obligations(organization, year, on) if r["due"] > 0]
    rows.sort(key=lambda r: (r["deadline"], r["charge_kind"]))
    items = [
        {
            "kind": fop_taxes.LABELS.get(r["charge_kind"], r["charge_kind"]),
            "period": r["period_label"],
            "amount": r["amount"],
            "paid": r["paid"],
            "due": r["due"],
            "deadline": str(r["deadline"]),
            "explain": fop_taxes.explain(r),
        }
        for r in rows
    ]
    return {
        "organization": organization,
        "year": year,
        "on_date": str(on),
        "rows": items,
        "total_due": flt(sum(r["due"] for r in rows), 2),
        "summary": _("До сплати: {0} грн").format(flt(sum(r["due"] for r in rows), 2)) if rows else _("Несплачених податків немає"),
        "_link": "/app/fop-taxes",
    }


def fop_limit_forecast(on_date=None, organization=None):
    from beeone_app.desk_widgets import fop as widgets
    from beeone_app.finance.report.income_expense_cash_report import limits

    _need_read("Tax Book Entry")
    organization = _organization(organization)
    day = _day(on_date)
    limit = limits.get_income_limit(organization, day)
    if not limit:
        return {"organization": organization, "limit": None, "message": _("Для цієї групи оподаткування ліміту доходу немає")}
    first = day.replace(month=1, day=1)
    income = widgets._sum(widgets._incomes(organization, first, day), first, day)
    share = limits.limit_share(income, limit)
    day_of_year = day.timetuple().tm_yday
    days_in_year = 366 if calendar.isleap(day.year) else 365
    forecast = round(income / day_of_year * days_in_year, 2)
    will_exceed = forecast > limit
    level = widgets.level(share)
    message = _("Прогноз доходу за рік {0} грн, ліміт {1} грн").format(forecast, flt(limit, 2))
    if will_exceed:
        message += ". " + _("Ліміт буде перевищено: норма — {0}").format(LIMIT_BASIS)
    return {
        "organization": organization,
        "on_date": str(day),
        "income_ytd": income,
        "limit": flt(limit, 2),
        "share": share,
        "level": level,
        "level_hint": LEVELS.get(level),
        "remaining": flt(limit - income, 2),
        "forecast": forecast,
        "will_exceed": will_exceed,
        "basis": LIMIT_BASIS,
        "message": message,
        "_link": "/app/fop-income",
    }


def fop_is_income(statement_line=None, doctype=None, name=None):
    from beeone_app.money import fop_income

    if statement_line:
        doctype, name = fop_income.LINE, statement_line
    if not doctype or not name:
        frappe.throw(_("Вкажіть рядок виписки або документ надходження"))
    if doctype not in (fop_income.LINE, *fop_income.RECEIPTS):
        frappe.throw(_("Це не надходження: потрібен рядок виписки, банківське або касове надходження"))
    frappe.has_permission(doctype, "read", doc=name, throw=True)
    result = fop_income.classify(doctype, name)
    return {**result, "doctype": doctype, "name": name, "_link": link_of(doctype, name)}


def _client(text):
    """The counterparties of the user by the code or a part of the name: at most MAX_CANDIDATES."""
    from beeone_app.sales import fop_invoice

    found = fop_invoice.find_counterparties(text) or []
    return [
        {"name": c.name, "counterparty_name": c.counterparty_name, "edrpou": c.edrpou, "itn": c.itn}
        for c in found[:MAX_CANDIDATES]
    ]


def _rows(rows):
    if isinstance(rows, str):
        rows = frappe.parse_json(rows)
    if not rows or not isinstance(rows, list):
        frappe.throw(_("Вкажіть послуги: назву, кількість і ціну"))
    out = []
    for row in rows[:MAX_ROWS]:
        title = (row.get("name") or "").strip()
        qty, price = flt(row.get("qty")), flt(row.get("price"))
        if not title or qty <= 0 or price < 0:
            frappe.throw(_("Рядок рахунку потребує назви, кількості більше нуля і ціни"))
        item = frappe.db.get_value(
            "Item", {"item_name": title, "item_type": ["in", ["service", "work"]], "disabled": 0}, "name")
        out.append({"service": title, "item": item, "qty": qty, "price": price})
    return out


def fop_prepare_invoice(client, rows, currency=None, comment=None):
    from beeone_app.sales.page.fop_invoice.fop_invoice import DRAFT_KEY, DRAFT_TTL

    frappe.has_permission("Sales Invoice for Payment", "create", throw=True)
    client = (client or "").strip()
    if not client:
        frappe.throw(_("Вкажіть клієнта: ЄДРПОУ / РНОКПП або назву"))
    lines = _rows(rows)
    found = _client(client)
    if len(found) > 1:
        return {"candidates": found, "message": _("Знайдено кілька клієнтів: уточніть, якого вибрати (ЄДРПОУ / РНОКПП)")}
    if currency:
        currency = currency.strip().upper()
        if not frappe.db.exists("Currency", currency):
            frappe.throw(_("Немає валюти {0}").format(currency))
    draft = {"currency": currency or None, "rows": lines, "comment": comment or None}
    if found:
        draft["counterparty"] = found[0]["name"]
    else:
        digits = client.isdigit()
        draft["new_counterparty"] = {"name": "" if digits else client, "code": client if digits else "", "email": ""}
    total = flt(sum(r["qty"] * r["price"] for r in lines), 2)
    draft["total"] = total
    key = frappe.generate_hash(length=16)
    frappe.cache.set_value(DRAFT_KEY.format(user=frappe.session.user, key=key), draft, expires_in_sec=DRAFT_TTL)
    return {
        "total": total,
        "currency": currency,
        "rows": len(lines),
        "client": found[0] if found else {"new": True, "counterparty_name": client},
        "message": _("Чернетку підготовлено, її ще не збережено: відкрийте посилання, перевірте і створіть рахунок"),
        "_link": f"/app/fop-invoice?draft={key}",
    }


# ------------------------------------------------------------------ the list for the hook


def tools():
    if not _active():
        return []
    return [
        {
            "name": "fop_taxes_due",
            "description": "Taxes of the sole proprietor still to pay (single tax, military levy, ESV for oneself): kind, period, amount, paid, due, deadline and how it is counted. Without a year: up to the date; with a year: the whole year.",
            "parameters": _schema({"year": {"type": "integer"}, "on_date": DATE, "organization": ORG}),
            "fn": fop_taxes_due,
            "data": True,
            "label": _("Прочитав податки до сплати"),
        },
        {
            "name": "fop_limit_forecast",
            "description": "The income limit of the single tax group: income since the start of the year, the limit, its share and level (80 / 95 %), what remains, and the forecast of the income for the whole year with the flag will_exceed.",
            "parameters": _schema({"on_date": DATE, "organization": ORG}),
            "fn": fop_limit_forecast,
            "data": True,
            "label": _("Прочитав ліміт доходу"),
        },
        {
            "name": "fop_is_income",
            "description": "Whether a receipt is an income of the sole proprietor (goes to the income book): by a bank statement line, or by a Bank Receipt / Cash Receipt. Gives the reason. Writes nothing.",
            "parameters": _schema({
                "statement_line": {"type": "string", "description": "Name of the Bank Statement Line"},
                "doctype": {"type": "string", "enum": ["Bank Receipt", "Cash Receipt"]},
                "name": {"type": "string"},
            }),
            "fn": fop_is_income,
            "data": True,
            "label": _("Перевірив, чи надходження є доходом"),
        },
        {
            "name": "fop_prepare_invoice",
            "description": "Prepare a DRAFT of an invoice for a client from the words of the user: the client by ЄДРПОУ / РНОКПП or name, the services (name, quantity, price). Saves nothing: returns the total and a link where the user checks and creates the invoice.",
            "parameters": _schema(
                {
                    "client": {"type": "string", "description": "ЄДРПОУ / РНОКПП or the name of the client"},
                    "rows": {"type": "array", "items": _schema({"name": {"type": "string"}, "qty": {"type": "number"}, "price": {"type": "number"}}, ["name", "qty", "price"])},
                    "currency": {"type": "string", "description": "Currency code; empty = the default one"},
                    "comment": {"type": "string"},
                },
                ["client", "rows"],
            ),
            "fn": fop_prepare_invoice,
            "data": True,
            "label": _("Підготував чернетку рахунку"),
        },
    ]
