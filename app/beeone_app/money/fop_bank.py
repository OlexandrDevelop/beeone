# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Майстер «Підключити банк» режиму ФОП (docs/фоп/режим-фоп.md, макет 3-bank.png).

Крок 1: monobank, ПриватБанк або «Інший банк — завантажу файл» (сторінка bank_exchange).
Крок 2: токен перевіряється тестовим запитом за 1 день, потім створюється або оновлюється Exchange Rule
(`handler = bank_exchange`, розклад Hourly — у кожному тарифі з 2026-12-15); токен лежить зашифрованим (`settings.set_secret`).
Перший імпорт за 90 днів іде фоновою чергою періодами не довшими за ліміт банку з інтервалом ≥ 60 с.
"""

from __future__ import annotations

import json
import time

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

from beeone_app.money.bank_exchange import rate_limit, settings
from beeone_app.money.bank_exchange.parsers import monobank, privat24

MONOBANK, PRIVAT, FILE = "monobank", "privat", "file"
FORMAT = {MONOBANK: "monobank", PRIVAT: "privat24"}
BANKS = [
    {"value": MONOBANK, "label": "monobank"},
    {"value": PRIVAT, "label": "ПриватБанк"},
    {"value": FILE, "label": "Інший банк — завантажу файл"},
]
FILE_PAGE = "bank_exchange"
FILE_FORMATS = ("ibank2", "generic")
REJECTED = "Банк відхилив токен"
HISTORY_DAYS = 90
MONOBANK_MAX_DAYS = 31
ROLES = {"Бухгалтер-обліковець", "Керівник", "Адміністратор", "System Manager"}


def check_access(user=None):
    user = user or frappe.session.user
    if user != "Administrator" and not ROLES.intersection(frappe.get_roles(user)):
        frappe.throw(_("Недостатньо прав для підключення банку"), frappe.PermissionError)


def choose_bank(bank) -> dict:
    """Крок 1: що відкрити далі — крок з токеном чи сторінку завантаження файлу."""
    if bank == FILE:
        return {"page": FILE_PAGE, "formats": list(FILE_FORMATS)}
    if bank not in FORMAT:
        frappe.throw(_("Невідомий банк"))
    return {"step": "token", "needs_client_id": bank == PRIVAT}


def organization_of(organization=None):
    from beeone_app.company.fop_mode import _organization

    org = _organization(organization)
    if not org:
        frappe.throw(_("Вкажіть організацію"))
    return org


def main_account(organization, iban=None):
    """Основний рахунок організації; якщо його немає — рахунок із переданого IBAN."""
    main = frappe.db.get_value("Organization", organization, "main_bank_account")
    if main and not frappe.db.get_value("Bank Account", main, "is_closed"):
        return main
    if iban:
        existing = frappe.db.get_value("Bank Account", {"iban": iban, "owner": organization})
        return existing or _create_account(organization, iban)
    first = frappe.get_all("Bank Account", filters={"owner": organization, "owner_type": "organization", "is_closed": 0}, pluck="name", limit=1)
    if first:
        return first[0]
    frappe.throw(_("Вкажіть IBAN рахунку"))


def _create_account(organization, iban):
    iban = str(iban).replace(" ", "").upper()
    bank = frappe.db.get_value("Bank", {"mfo": iban[4:10]})
    if not bank:
        frappe.throw(_("Банк із МФО {0} не знайдено в довіднику").format(iban[4:10]))
    account = frappe.get_doc(
        {
            "doctype": "Bank Account",
            "owner_type": "organization",
            "owner": organization,
            "iban": iban,
            "bank": bank,
            "currency": frappe.db.get_value("Bank", bank, "currency") or "UAH",
            "title": f"{iban}",
        }
    ).insert()
    if not frappe.db.get_value("Organization", organization, "main_bank_account"):
        frappe.db.set_value("Organization", organization, "main_bank_account", account.name)
    return account.name


def check_token(bank, token, bank_account=None, client_id=None):
    """Тестовий запит за 1 день. Відмова банку — «Банк відхилив токен» без токена в тексті."""
    if not token:
        frappe.throw(_(REJECTED))
    day = getdate(add_days(today(), -1))
    try:
        if bank == MONOBANK:
            # the token is checked with the default account of the token (account_id "0")
            url = f"{monobank.API}/0/{monobank._unix(day)}/{monobank._unix(day, end=True)}"
            data = monobank.get_json(url, headers={"X-Token": token})
            ok = isinstance(data, list)
            if bank_account:
                rate_limit.touch_monobank(bank_account)
        else:
            iban = frappe.db.get_value("Bank Account", bank_account, "iban")
            headers = {"token": token, "Content-Type": "application/json;charset=cp1251"}
            if client_id:
                headers["id"] = client_id
            params = {"acc": iban, "startDate": day.strftime("%d-%m-%Y"), "endDate": day.strftime("%d-%m-%Y"), "limit": 1}
            data = privat24.get_json(f"{privat24.API}/statements/transactions", headers=headers, params=params)
            ok = isinstance(data, dict) and data.get("status", "SUCCESS") == "SUCCESS"
    except Exception:
        # the text of the bank error is dropped on purpose: it can echo the token; nothing goes to Error Log
        ok = False
    if not ok:
        frappe.throw(_(REJECTED))


def save_rule(bank, token, organization, bank_account, client_id=None) -> str:
    """Створює або оновлює правило обміну банку; повертає його назву."""
    from beeone_app.company.fop_mode import fop_premium

    fmt = FORMAT[bank]
    rule_name = f"{'monobank' if bank == MONOBANK else 'ПриватБанк'} — {organization}"
    name = frappe.db.get_value(settings.RULE, {"rule_name": rule_name, "handler": settings.HANDLER})
    options = {"bank_account": bank_account, "statement_format": fmt, "auto_post": 1, "account_id": "0"}
    if client_id:
        options["client_id"] = client_id
    values = {
        "rule_name": rule_name,
        "handler": settings.HANDLER,
        "direction": "Import",
        "enabled": 1,
        "schedule": "Hourly" if fop_premium() else "Manual",
    }
    if name:
        rule = frappe.get_doc(settings.RULE, name)
        rule.update(values)
        rule.options = json.dumps({**settings._options(rule), **options}, ensure_ascii=False)
        rule.save(ignore_permissions=True)
    else:
        rule = frappe.get_doc({"doctype": settings.RULE, **values, "options": json.dumps(options, ensure_ascii=False)}).insert(ignore_permissions=True)
    settings.set_secret(rule.name, "access_token", token)
    return rule.name


def connect(bank, token, organization=None, iban=None, client_id=None, start_import=True) -> dict:
    """Крок 2: перевірка токена, правило обміну й перший імпорт у фоні."""
    check_access()
    if bank == FILE:
        return choose_bank(bank)
    if bank not in FORMAT:
        frappe.throw(_("Невідомий банк"))
    if bank == PRIVAT and not client_id:
        frappe.throw(_("Вкажіть ID і токен ПриватБанку"))
    organization = organization_of(organization)
    account = main_account(organization, iban)
    check_token(bank, token, account, client_id)
    rule = save_rule(bank, token, organization, account, client_id)
    result = {"rule": rule, "bank_account": account, "schedule": frappe.db.get_value(settings.RULE, rule, "schedule")}
    if start_import:
        enqueue_first_import(rule)
        result["import_started"] = 1
    return result


def periods(fmt, days=HISTORY_DAYS, on=None):
    """Періоди імпорту за `days` днів, що закінчуються вчора-сьогодні; кожен не довший за ліміт формату."""
    from beeone_app.money.data.bank_exchange_formats import create_bank_exchange_formats, get_format

    create_bank_exchange_formats()
    limit = get_format(fmt).get("period_max_days") or days
    if fmt == "monobank":
        limit = min(limit, MONOBANK_MAX_DAYS)
    end = getdate(on or today())
    start = add_days(end, -(days - 1))
    result = []
    current = getdate(start)
    while current <= end:
        last = min(getdate(add_days(current, limit - 1)), end)
        result.append((current, last))
        current = getdate(add_days(last, 1))
    return result


def enqueue_first_import(rule):
    frappe.enqueue(
        "beeone_app.money.fop_bank.import_history",
        queue="long",
        timeout=3600,
        enqueue_after_commit=True,
        rule=rule,
        user=frappe.session.user,
    )


def import_history(rule, days=HISTORY_DAYS, user=None) -> dict:
    """Фонове завдання: виписка за `days` днів періодами; між запитами monobank — не менше 60 с."""
    if user:
        frappe.set_user(user)
    options = settings._options(rule)
    account = options["bank_account"]
    fmt = options["statement_format"]
    organization = frappe.db.get_value("Bank Account", account, "owner")
    summary = {"runs": [], "loaded": 0, "created_documents": 0, "errors": 0}
    for start, end in periods(fmt, days):
        run = frappe.get_doc(
            {
                "doctype": "Bank Exchange Run",
                "mode": "import_statement",
                "organization": organization,
                "bank_account": account,
                "statement_format": fmt,
                "exchange_rule": rule,
                "period_from": start,
                "period_to": end,
                "auto_post": options.get("auto_post", 1),
                "matched_only": 1,
            }
        ).insert(ignore_permissions=True)
        result = _run_with_interval(run, account, fmt)
        frappe.db.commit()
        summary["runs"].append({"run": run.name, "period_from": str(start), "period_to": str(end), "status": result.get("status")})
        for key in ("loaded", "created_documents", "errors"):
            summary[key] += result.get(key) or 0
    return summary


def _run_with_interval(run, account, fmt):
    from beeone_app.money.bank_exchange.recognize import recognize_lines

    for _attempt in range(3):
        if fmt == "monobank":
            wait = rate_limit.wait_seconds(account)
            if wait:
                time.sleep(wait)
        result = run.run()
        if not result.get("postponed"):
            break
    # lines left in state `new` by the rate limit or by an earlier import
    recognize_lines(bank_account=account)
    return result
