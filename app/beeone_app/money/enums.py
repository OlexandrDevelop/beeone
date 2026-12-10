# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «гроші» (GRO-001).

Усі закриті переліки підсистеми «гроші» визначені в цьому модулі
з ідентифікаторами, українськими підписами й Select-рядками для DocType.
"""

from typing import Any, List, Optional, Tuple, Union

# 1. Вид операції надходження в касу
CASH_RECEIPT_KIND: list[tuple[str, str]] = [
    ("customer_payment", "Оплата від покупця"),
    ("supplier_refund", "Повернення від постачальника"),
    ("advance_holder_return", "Від підзвітної особи"),
    ("from_bank", "З банку"),
    ("other", "Інше"),
    ("other_settlements", "Інші розрахунки з контрагентами"),
]

# 2. Вид операції видатку з каси
CASH_PAYMENT_KIND: list[tuple[str, str]] = [
    ("supplier_payment", "Оплата постачальнику"),
    ("customer_refund", "Повернення покупцю"),
    ("advance_issue", "Видача під звіт"),
    ("payroll", "Виплата зарплати"),
    ("to_bank", "Здача в банк"),
    ("other", "Інше"),
    ("other_settlements", "Інші розрахунки з контрагентами"),
]

# 3. Вид операції надходження на рахунок
BANK_RECEIPT_KIND: list[tuple[str, str]] = [
    ("customer_payment", "Оплата від покупця"),
    ("supplier_refund", "Повернення від постачальника"),
    ("from_acquirer", "Від еквайрера"),
    ("from_delivery_service", "Від служби доставки"),
    ("collection", "Інкасація"),
    ("loan_received", "Отримання кредиту"),
    ("currency_sale", "Продаж валюти"),
    ("pfu_reimbursement", "Відшкодування від ПФУ"),
    ("other", "Інше"),
    ("other_settlements", "Інші розрахунки з контрагентами"),
]

# 4. Вид операції списання з рахунку
BANK_PAYMENT_KIND: list[tuple[str, str]] = [
    ("supplier_payment", "Оплата постачальнику"),
    ("customer_refund", "Повернення покупцю"),
    ("tax_payment", "Сплата податків"),
    ("payroll", "Виплата зарплати"),
    ("cash_withdrawal", "Зняття готівки"),
    ("currency_exchange", "Купівля або продаж валюти"),
    ("loan_repayment", "Погашення кредиту"),
    ("other", "Комісія банку, інше"),
    ("other_settlements", "Інші розрахунки з контрагентами"),
]

# 5. Операція з валютою
CURRENCY_DEAL_KIND: list[tuple[str, str]] = [
    ("buy", "Купівля"),
    ("sell", "Продаж"),
]

# 6. Вид операції з платіжною карткою
CARD_OPERATION_KIND: list[tuple[str, str]] = [
    ("customer_payment", "Оплата від покупця"),
    ("customer_refund", "Повернення покупцю"),
]

# 7. Вид операції платіжного доручення (підмножина bank_payment_kind, будується на його основі)
_PAYMENT_ORDER_KIND_IDS = {
    "supplier_payment",
    "customer_refund",
    "tax_payment",
    "payroll",
    "loan_repayment",
    "other",
}
PAYMENT_ORDER_KIND: list[tuple[str, str]] = [
    item for item in BANK_PAYMENT_KIND if item[0] in _PAYMENT_ORDER_KIND_IDS
]

# 8. Стан платіжного доручення
PAYMENT_ORDER_STATE: list[tuple[str, str]] = [
    ("prepared", "Підготовлено"),
    ("sent", "Передано в банк"),
    ("paid", "Оплачено"),
    ("rejected", "Відхилено банком"),
]

# 9. Черговість платежу (1..6)
PAYMENT_PRIORITY: list[tuple[str, str]] = [
    ("1", "1"),
    ("2", "2"),
    ("3", "3"),
    ("4", "4"),
    ("5", "5"),
    ("6", "6"),
]

# 10. Тип грошових коштів
CASH_KIND: list[tuple[str, str]] = [
    ("cash", "Готівка"),
    ("bank", "Безготівкові"),
]

# 11. Тип розрахунків з підзвітною особою
ADVANCE_EXPENSE_KIND: list[tuple[str, str]] = [
    ("inventory", "Запаси"),
    ("expenses", "Витрати"),
    ("supplier_payments", "Оплати постачальникам"),
]

# 12. Стан заявки на витрачання коштів
PAYMENT_REQUEST_STATE: list[tuple[str, str]] = [
    ("draft", "Чернетка"),
    ("pending", "На погодженні"),
    ("approved", "Погоджено"),
    ("rejected", "Відхилено"),
    ("paid", "Оплачено"),
]

# 13. Напрям платежу
PAYMENT_DIRECTION: list[tuple[str, str]] = [
    ("receipt", "Надходження"),
    ("payment", "Виплата"),
]

# 14. Вид діяльності руху грошей
CASH_FLOW_ACTIVITY: list[tuple[str, str]] = [
    ("operating", "Операційна"),
    ("investing", "Інвестиційна"),
    ("financing", "Фінансова"),
]

# 15. Формат банківської виписки
BANK_STATEMENT_FORMAT: list[tuple[str, str]] = [
    ("ibank2", "iBank2"),
    ("privat24", "Приват24"),
    ("monobank", "Монобанк API"),
    ("generic", "Загальний формат"),
]

# 16. Стан рядка банківської виписки
STATEMENT_LINE_STATE: list[tuple[str, str]] = [
    ("new", "Нова"),
    ("matched", "Розпізнана"),
    ("posted", "Створено документ"),
    ("skipped", "Пропущена"),
]

# 17. Вид кредиту (GRO-330, docs/гроші/перерахування.md)
LOAN_KIND: list[tuple[str, str]] = [
    ("bank_credit", "Кредит банку"),
    ("loan", "Позика"),
    ("repayable_aid", "Поворотна фінансова допомога"),
]

# 18. Строк кредиту (GRO-330, docs/гроші/перерахування.md)
LOAN_TERM: list[tuple[str, str]] = [
    ("short_term", "Короткостроковий"),
    ("long_term", "Довгостроковий"),
]

LoanKind = LOAN_KIND
LoanTerm = LOAN_TERM

# Словник усіх перерахувань
ENUMS: dict[str, list[tuple[str, str]]] = {
    "cash_receipt_kind": CASH_RECEIPT_KIND,
    "cash_payment_kind": CASH_PAYMENT_KIND,
    "bank_receipt_kind": BANK_RECEIPT_KIND,
    "bank_payment_kind": BANK_PAYMENT_KIND,
    "currency_deal_kind": CURRENCY_DEAL_KIND,
    "card_operation_kind": CARD_OPERATION_KIND,
    "payment_order_kind": PAYMENT_ORDER_KIND,
    "payment_order_state": PAYMENT_ORDER_STATE,
    "payment_priority": PAYMENT_PRIORITY,
    "cash_kind": CASH_KIND,
    "advance_expense_kind": ADVANCE_EXPENSE_KIND,
    "payment_request_state": PAYMENT_REQUEST_STATE,
    "payment_direction": PAYMENT_DIRECTION,
    "cash_flow_activity": CASH_FLOW_ACTIVITY,
    "bank_statement_format": BANK_STATEMENT_FORMAT,
    "statement_line_state": STATEMENT_LINE_STATE,
}

# Перерахування кредитів (GRO-330) поза реєстром GRO-001, склад якого фіксований; їх теж знаходять за іменем.
LOAN_ENUMS: dict[str, list[tuple[str, str]]] = {
    "loan_kind": LOAN_KIND,
    "loan_term": LOAN_TERM,
}


def _resolve_enum(enum: Union[str, list[tuple[str, str]], tuple[tuple[str, str], ...]]) -> list[tuple[str, str]]:
    if isinstance(enum, (list, tuple)):
        return list(enum)
    norm = str(enum).lower().strip()
    if norm in ENUMS:
        return ENUMS[norm]
    if norm in LOAN_ENUMS:
        return LOAN_ENUMS[norm]
    raise KeyError(f"Unknown enumeration '{enum}'")


def ids(enum: Union[str, list[tuple[str, str]], tuple[tuple[str, str], ...]]) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _resolve_enum(enum)]


def options(enum: Union[str, list[tuple[str, str]], tuple[tuple[str, str], ...]]) -> str:
    """Повертає рядок опцій для поля Select (ідентифікатори через новий рядок, без початкового порожнього рядка)."""
    return "\n".join(ids(enum))


def label(enum: Union[str, list[tuple[str, str]], tuple[tuple[str, str], ...]], value: str) -> str:
    """Повертає український підпис для ідентифікатора переліку."""
    enum_list = _resolve_enum(enum)
    for ident, lbl in enum_list:
        if ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration")


def is_valid(enum: Union[str, list[tuple[str, str]], tuple[tuple[str, str], ...]], value: str) -> bool:
    """Перевіряє, чи належить значення переліку."""
    try:
        enum_list = _resolve_enum(enum)
    except KeyError:
        return False
    return any(ident == value for ident, _ in enum_list)


def default_priority(kind: str) -> str:
    """Повертає черговість платежу за замовчуванням для виду платежу:

    '3' для tax_payment, '2' для payroll, інакше '5'.
    """
    if kind == "tax_payment":
        return "3"
    if kind == "payroll":
        return "2"
    return "5"
