"""Повний інвентар об'єктів демо: порожні бізнес-об'єкти завжди видимі у звіті."""

import json
from pathlib import Path

import frappe

# Налаштування, облікові записи, журнали інтеграцій і технічні лічильники
# не заповнюються вигаданими відправленнями або справжніми ключами.
SERVICE = {
    "Numbering Counter": "лічильники створює нумератор", "User Default": "персональні налаштування користувача",
    "Currency Rate Import": "журнал реальних завантажень курсів", "Bank Exchange Run": "журнал реального банківського обміну",
    "OneC Sync Packet": "журнал реального обміну з 1С", "OneC Sync Issue": "помилки реального обміну",
    "OneC Ledger Check": "звірка з зовнішньою базою", "Exchange Rule": "правила зовнішньої інтеграції",
    "Change Log View": "службове представлення журналу змін", "Signed Document": "лише справжній підпис КЕП",
    "MEDoc Document State": "реальні квитанції зовнішнього сервісу", "MEDoc Export Log": "журнал реального експорту",
    "Reporting Setting": "ключі та доступ до зовнішніх сервісів", "Fiscal Device Setting": "лише безпечний емулятор",
    "Mailing Channel Setting": "налаштування зовнішньої розсилки", "Campaign Mailing": "відправлення розсилки заблоковано",
    "Payslip Mailing": "відправлення зарплатних листків заблоковано", "Payroll Bank Export": "банківський експорт заблоковано",
    "POS Agent": "підключене фізичне обладнання", "POS Event Log": "справжній журнал дій касира",
    "Access Profile": "профіль Демо створює setup-demo", "Access Group": "групу Демо створює setup-demo",
    "BeeOne Settings": "єдині налаштування демосайту", "Print Form Setting": "персональні налаштування друку",
    "MEDoc Form Map": "калібрування форм M.E.Doc виконується із реальним сервісом, у демо заблоковано",
}

# Сценарій неможливий у застосунку без зміни продукту (не маскується порожнім записом)
UNAVAILABLE = {}

# Регістри, які за дизайном не ведуться для демонстраційної організації (ТОВ із бухобліком на загальній системі)
REGISTER_NOT_KEPT = {
    "Budget Settlement": "ведеться лише для організації без бухобліку (проводки замінюють регістр)",
    "POS Cash Register": "рухи пишуть лише фіскалізовані чеки (фіскалізація в демо не виконується, навіть в емуляторі)",
    "Tax Book Entry": "книга обліку доходів і витрат — лише для ФОП (єдиний податок або загальна система)",
}


def inventory():
    root = Path(__file__).resolve().parents[2]
    result = []
    registers = set(frappe.get_all("Register", pluck="name", limit_page_length=0))
    for path in sorted(root.glob("*/doctype/*/*.json")):
        meta = json.loads(path.read_text())
        if meta.get("istable"):
            continue
        name = meta["name"]
        count = (1 if meta.get("issingle") else (0 if meta.get("is_virtual") else frappe.db.count(name)))
        reason = "службове віртуальне представлення" if meta.get("is_virtual") else SERVICE.get(name)
        if name in registers:
            reason = REGISTER_NOT_KEPT.get(name, "регістр: заповнюється рухами документів, не прямим введенням")
        if name in UNAVAILABLE:
            reason = UNAVAILABLE[name]
        result.append({"module": path.parts[-4], "doctype": name, "count": count,
            "status": "data" if count else ("unavailable" if name in UNAVAILABLE else ("derived" if name in registers else ("service" if reason else "missing"))), "reason": reason})
    return result


# T-2788: експрес-накладні демо у всіх станах (docs/доставка/емулятор-нової-пошти.md, «Демо-дані»): стан → мінімум ЕН
DELIVERY_STATES = {"draft": 2, "created": 3, "in_transit": 3, "arrived": 2, "received": 4, "refused": 1, "returned": 1, "cancelled": 1}


def delivery():
    """Експрес-накладні, реєстри й виписки демо за станами: лише емулятор, борг НП і прострочений переказ."""
    if not frappe.db.exists("DocType", "Express Waybill"):
        return {"states": {}, "missing_states": list(DELIVERY_STATES), "registries": 0, "real_settings": 0}
    states = {state: frappe.db.count("Express Waybill", {"state": state}) for state in DELIVERY_STATES}
    return {
        "states": states,
        "missing_states": [state for state, minimum in DELIVERY_STATES.items() if states[state] < minimum],
        "registries": frappe.db.count("Delivery Registry"),
        # у демо працює лише емулятор: налаштування з реальним режимом тут бути не може
        "real_settings": frappe.db.count("Delivery Service Setting", {"mode": "live"}),
        "cod_debt": frappe.db.sql("select coalesce(sum(amount), 0) from `tabDelivery Settlements`")[0][0],
        "emulated": frappe.db.count("Express Waybill", {"emulated": 1}),
    }


def cash_forecast():
    """T-2790: регулярні платежі, налаштування прогнозу й перший касовий розрив демо (звіт «Платіжний календар»)."""
    from frappe.utils import add_days, getdate, nowdate

    from beeone_app.money.cash_forecast import summary
    from beeone_app.money.cash_forecast.settings import get_settings

    org = frappe.db.get_value("Organization", {}, "name", order_by="creation desc")
    today = getdate(nowdate())
    sources = {key: int(get_settings().get(f"use_{key}") or 0) for key in ("salary", "taxes", "loans", "leases", "recurring")}
    gap = summary.first_gap([org], today, add_days(today, 45)) if org else None
    return {"recurring": frappe.db.count("Recurring Payment", {"is_active": 1}), "sources": sources,
        "gap_days": (getdate(gap["date"]) - today).days if gap else None, "gap": gap}


def lead_capture():
    """T-2796: прийом заявок — форми, ліди з UTM, повторна заявка, ліди через емулятор Meta (Lead Capture Form / Log, Meta Lead Ads Settings)."""
    if not frappe.db.exists("DocType", "Lead Capture Log"):
        return {"forms": 0, "utm_leads": 0, "repeats": 0, "meta_leads": 0, "live_meta": 0, "logs": {}}
    logs = dict(frappe.db.sql("select result, count(*) from `tabLead Capture Log` group by result"))
    return {"forms": frappe.db.count("Lead Capture Form"), "logs": logs,
        "utm_leads": frappe.db.count("Lead", {"capture_channel": ["is", "set"], "utm_source": ["is", "set"]}),
        "repeats": frappe.db.count("CRM Event", {"subject": "Повторна заявка"}),
        "meta_leads": frappe.db.count("Lead", {"capture_channel": "meta"}),
        "existing_client": frappe.db.count("Lead", {"capture_channel": ["is", "set"], "existing_client": 1}),
        # у демо працює лише емулятор: підключення до справжньої Meta тут бути не може
        "live_meta": frappe.db.count("Meta Lead Ads Settings", {"mode": "live"})}


def report():
    rows = inventory()
    return {"objects": rows, "missing": [r["doctype"] for r in rows if r["status"] == "missing"],
        "empty_registers": [r["doctype"] for r in rows if r["status"] == "derived"],
        "unavailable": [r["doctype"] for r in rows if r["status"] == "unavailable"], "delivery": delivery(), "cash_forecast": cash_forecast(),
        "lead_capture": lead_capture()}
