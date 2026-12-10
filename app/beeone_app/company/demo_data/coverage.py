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
UNAVAILABLE = {
    "Processor Report": "у «Видатковій накладній» немає поля «Склад переробника», яке читає проводка ВН-6: сировини в переробці немає",
    "Toller Report": "у «Прибутковій накладній» немає виду «Прийом у переробку» (processing_receipt): сировини давальця (022) немає",
}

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


def report():
    rows = inventory()
    return {"objects": rows, "missing": [r["doctype"] for r in rows if r["status"] == "missing"],
        "empty_registers": [r["doctype"] for r in rows if r["status"] == "derived"],
        "unavailable": [r["doctype"] for r in rows if r["status"] == "unavailable"]}
