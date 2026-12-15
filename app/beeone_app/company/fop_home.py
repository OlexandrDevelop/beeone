# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The home screen «Мій ФОП» of the simple mode: one call with every figure the screen shows.

The figures are the ones of the desktop widgets (`desk_widgets/fop.py`), so the home screen, the widgets and the mobile
screen never disagree; a part the user may not read or that fails is `None`, the rest still shows.
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.company import fop_mode
from beeone_app.desk_widgets import fop

INVOICE = "Sales Invoice for Payment"
INVOICES = 5
GROUPS = {"simplified_1": "1 група", "simplified_2": "2 група", "simplified_3": "3 група"}


def _safe(fn):
    try:
        data = fn()
    except Exception:
        frappe.clear_last_message()
        return None
    return None if not data or data.get("empty") else data


def _organization(org):
    from beeone_app.company.policy import policy_on_date

    title = frappe.db.get_value("Organization", org, "title") or org
    policy = policy_on_date(org, nowdate()) or {}
    group = GROUPS.get(policy.get("tax_system"))
    rate = flt(policy.get("single_tax_rate"))
    parts = [p for p in (group, f"{rate:g} %" if rate else None) if p]
    return {"name": org, "title": title, "regime": " · ".join(parts)}


def _pending(org):
    """Bank receipts the user still has to answer «дохід чи ні» (the yellow rows of «Доходи»), this year."""
    from beeone_app.money import fop_income

    today = getdate(nowdate())
    return len(fop_income._line_rows(org, today.replace(month=1, day=1), today))


def _invoices(org, limit=INVOICES):
    from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_status as status

    frappe.has_permission(INVOICE, "read", throw=True)
    rows = frappe.get_list(
        INVOICE, filters={"organization": org, "deletion_mark": 0},
        fields=["name", "number", "posting_date", "counterparty", "document_amount", "currency", "docstatus"],
        order_by="posting_date desc, creation desc", limit_page_length=limit)
    states = status.list_statuses([r.name for r in rows]) if rows else {}
    names = dict(frappe.get_all("Counterparty", filters={"name": ["in", [r.counterparty for r in rows] or [""]]},
                                fields=["name", "counterparty_name"], as_list=True))
    return [{"name": r.name, "number": r.number or r.name, "date": str(r.posting_date), "client": names.get(r.counterparty) or "",
             "amount": flt(r.document_amount, 2), "currency": r.currency,
             "status": (states.get(r.name) or {}).get("status") or ""} for r in rows]


def _declarations(org):
    """The declarations to do: ready, signed or rejected, of this year or of the last one (IV quarter in January)."""
    from beeone_app.tax_reporting import fop_declaration

    today = getdate(nowdate())
    rows = []
    for year in (today.year - 1, today.year):
        rows += [r for r in fop_declaration.reports(org, year) if r["wizard"]]
    return [r for r in rows if r["state"] in ("ready", "signed", "rejected")]


ROMAN = ("", "I", "II", "III", "IV")


def _plural(n, one, few, many):
    word = one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many
    return f"{n} {word}"


def _period(row):
    """«I кв. 2026» instead of «2026/1»."""
    if row.get("periodicity") == "quarter" and 1 <= (row.get("period_number") or 0) <= 4:
        return f"{ROMAN[row['period_number']]} кв. {row['year']}"
    return row.get("period_label") or ""


def _profile_missing(org):
    values = frappe.db.get_value("Organization", org, ["edrpou", "rnokpp"], as_dict=True) or {}
    missing = [] if values.get("rnokpp") or values.get("edrpou") else ["РНОКПП"]
    if not frappe.db.get_value("Reporting Setting", {"organization": org, "disabled": 0}, "tax_office_code"):
        missing.append("код ДПС")
    return missing


def tasks(org, data) -> list[dict]:
    """«Що зробити зараз» (as the checklist of Taxer): the steps in the order a sole proprietor does them; a step is
    `bad` (overdue), `todo` or `done`; the last one is «Усе в порядку», done when nothing else is left."""
    today = nowdate()
    # what fell due before the sole proprietor came to BeeOne may well be paid and filed — BeeOne just does not know it:
    # one calm step «перенести історію» instead of a red «борг»
    started = str(getdate(frappe.db.get_value("Organization", org, "creation")))
    due = (data.get("due") or {}).get("items") or []
    past = [r for r in due if r.get("overdue") and r["deadline"] < started]
    overdue = [r for r in due if r.get("overdue") and r["deadline"] >= started]
    out = []
    declarations = (_safe(lambda: {"items": _declarations(org)}) or {}).get("items") or []
    reports_past = [r for r in declarations if r["deadline"] < started]
    if past:
        out.append({"key": "history_taxes", "state": "todo", "title": "Позначити податки, сплачені до BeeOne",
                    "text": f"{_plural(len(past), 'платіж', 'платежі', 'платежів')} {', '.join(sorted({r['label'] for r in past}))} "
                            "зі строком до початку роботи в BeeOne. "
                            "Сплачені — позначте, інші — сплатіть.", "route": ["fop-taxes"], "cta": "Переглянути"})
    if reports_past:
        out.append({"key": "history_reports", "state": "todo", "title": "Позначити подані декларації",
                    "text": f"Декларації за {', '.join(_period(r) for r in reports_past)} мали бути подані до BeeOne. "
                            "Подані — позначте «Вже подано».", "route": ["fop-reports"], "cta": "Позначити"})
    report = next((r for r in declarations if r["deadline"] >= started), None)
    if overdue:
        out.append({"key": "debt", "state": "bad", "title": "Закрити борг із податків",
                    "text": ", ".join(f"{r['label']} {r['period']}" for r in overdue) + " — сплатіть, щоб не нараховувалась пеня",
                    "route": ["fop-taxes"], "cta": "Сплатити", "deadline": overdue[0]["deadline"]})
    missing = _safe(lambda: {"items": _profile_missing(org)})
    out.append({"key": "profile", "state": "todo" if missing and missing["items"] else "done", "title": "Заповнити дані ФОП",
                "text": ("Не вистачає: " + ", ".join(missing["items"]) + " — без них декларацію не підписати") if missing and missing["items"]
                else "РНОКПП і податкова вказані",
                "route": ["Form", "Organization", org] if missing and "РНОКПП" in missing["items"] else ["fop-reports"], "cta": "Заповнити"})
    connected = (data.get("bank") or {}).get("connected")
    out.append({"key": "bank", "state": "done" if connected else "todo", "title": "Підключити банк",
                "text": "Надходження потрапляють у книгу доходів самі" if connected else "Тоді дохід і податки порахуються без ручного введення",
                "route": ["fop-bank"], "cta": "Підключити"})
    pending = (data.get("pending") or {}).get("count") or 0
    if pending:
        out.append({"key": "answer", "state": "todo", "title": "Розібрати надходження",
                    "text": f"{pending} надходж. з банку: це дохід чи ні?", "route": ["fop-income"], "cta": "Розібрати"})
    if report:
        late = report["deadline"] < today
        out.append({"key": "report", "state": "bad" if late else "todo", "title": "Подати декларацію",
                    "text": f"Декларація ЄП за {_period(report)} — до {frappe.utils.formatdate(report['deadline'], 'dd.MM.yyyy')}",
                    "route": ["fop-reports"], "cta": "Подати", "deadline": report["deadline"]})
    else:
        out.append({"key": "report", "state": "done", "title": "Подати декларацію", "text": "Нових декларацій поки немає",
                    "route": ["fop-reports"]})
    coming = [r for r in due if not r.get("overdue")]
    if coming:
        out.append({"key": "pay", "state": "todo", "title": "Сплатити податки",
                    "text": ", ".join(f"{r['label']} {r['period']}" for r in coming) + f" — до {frappe.utils.formatdate(coming[0]['deadline'], 'dd.MM.yyyy')}",
                    "route": ["fop-taxes"], "cta": "Сплатити", "deadline": coming[0]["deadline"]})
    elif not overdue:
        out.append({"key": "pay", "state": "done", "title": "Сплатити податки", "text": "Нових податків до сплати немає", "route": ["fop-taxes"]})
    left = [t for t in out if t["state"] != "done"]
    out.append({"key": "ok", "state": "done" if not left else "wait", "title": "Усе в порядку!",
                "text": "Можна спокійно працювати — ми нагадаємо про наступний крок" if not left else f"Залишилось кроків: {len(left)}"})
    return out


@frappe.whitelist()
def get_home() -> dict:
    org = fop.organization()
    if not org:
        return {"empty": 1}
    data = {
        "organization": _safe(lambda: _organization(org)),
        "income": _safe(fop.income),
        "limit": _safe(fop.limit),
        "due": _safe(fop.due),
        "report": _safe(fop.reports),
        "receipts": _safe(fop.receipts),
        "invoices": _safe(lambda: {"items": _invoices(org)}),
        "pending": _safe(lambda: {"count": _pending(org)}),
        "bank": _safe(lambda: {"connected": not any(a["key"] == "bank" for a in fop.actions()["items"])}),
        "premium": fop_mode.fop_premium(),
        "today": nowdate(),
    }
    data["tasks"] = tasks(org, data)
    return data


@frappe.whitelist()
def get_invoices() -> list:
    """«Мої рахунки» of the page «Виставити рахунок»: the last 30 invoices with the status."""
    org = fop.organization()
    return _invoices(org, 30) if org else []
