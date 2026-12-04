# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «ціноутворення» (CIN-001).

Усі перерахування підсистеми існують як одне джерело істини:
поля Select інших задач беруть варіанти звідси, значення зберігаються
ідентифікаторами, підписи — українські переклади.
"""

from typing import Optional

# 16 переліків підсистеми «ціноутворення»
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Спосіб округлення
    "rounding_method": [
        ("step_0_01", "До 0,01"),
        ("step_0_05", "До 0,05"),
        ("step_0_10", "До 0,10"),
        ("step_0_50", "До 0,50"),
        ("step_1", "До 1"),
        ("step_5", "До 5"),
        ("step_10", "До 10"),
        ("step_50", "До 50"),
        ("step_100", "До 100"),
    ],
    # 2. Види операцій встановлення цін
    "price_setting_kind": [
        ("own_prices", "Ціни номенклатури"),
        ("counterparty_prices", "Ціни контрагента"),
    ],
    # 3. Вид знижки / націнки
    "discount_nature": [
        ("discount", "Знижка"),
        ("markup", "Націнка"),
    ],
    # 4. Спосіб призначення знижки
    "discount_assignment": [
        ("percent", "Відсоток"),
        ("amount", "Сума"),
    ],
    # 5. Спосіб застосування знижок
    "discount_apply_method": [
        ("max", "Максимальна"),
        ("sum", "Сума"),
        ("sequential", "Послідовно"),
    ],
    # 6. Область дії автоматичної знижки
    "discount_scope_kind": [
        ("all_items", "Усі товари"),
        ("listed_items", "Перелічені товари"),
    ],
    # 7. Вид умови автоматичної знижки
    "discount_condition_kind": [
        ("document_amount", "Сума документа"),
        ("item_quantity", "Кількість товару"),
        ("counterparty_segment", "Сегмент контрагента"),
        ("card_type", "Вид дисконтної картки"),
    ],
    # 8. Вид порівняння
    "comparison_kind": [
        ("ge", "Не менше"),
        ("gt", "Більше"),
        ("eq", "Дорівнює"),
        ("le", "Не більше"),
        ("lt", "Менше"),
    ],
    # 9. День тижня
    "weekday": [
        ("mon", "Понеділок"),
        ("tue", "Вівторок"),
        ("wed", "Середа"),
        ("thu", "Четвер"),
        ("fri", "П'ятниця"),
        ("sat", "Субота"),
        ("sun", "Неділя"),
    ],
    # 10. Вид дисконтної картки
    "discount_card_kind": [
        ("fixed", "Фіксована"),
        ("accumulative", "Накопичувальна"),
    ],
    # 11. Період накопичення
    "accumulation_period": [
        ("all_time", "За весь час"),
        ("year", "За рік"),
        ("quarter", "За квартал"),
        ("month", "За місяць"),
    ],
    # 12. Вид коду картки
    "card_code_kind": [
        ("barcode", "Штрихкод"),
        ("magnetic", "Магнітний код"),
    ],
    # 13. Метод зміни цін
    "price_change_method": [
        ("from_price_type", "Від іншого виду цін"),
        ("by_percent", "Змінити на відсоток"),
        ("by_amount", "Змінити на суму"),
        ("from_counterparty_price", "Від ціни контрагента"),
    ],
    # 14. Режим заповнення цін
    "price_fill_mode": [
        ("only_missing", "Лише відсутні"),
        ("overwrite", "Перезаписати"),
    ],
    # 15. Види розрахунку цін
    "price_calculation_method": [
        ("manual", "Вручну"),
        ("markup_percent", "Націнка на базовий вид"),
        ("formula", "За формулою"),
    ],
    # 16. Статус дисконтної картки
    "discount_card_status": [
        ("active", "Діє"),
        ("blocked", "Заблокована"),
        ("expired", "Прострочена"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "rounding_method": "step_0_01",
    "price_setting_kind": "own_prices",
    "discount_nature": "discount",
    "discount_assignment": "percent",
    "discount_apply_method": "max",
    "discount_scope_kind": "all_items",
    "discount_condition_kind": "document_amount",
    "comparison_kind": "ge",
    "discount_card_kind": "fixed",
    "accumulation_period": "all_time",
    "card_code_kind": "barcode",
    "price_change_method": "from_price_type",
    "price_fill_mode": "only_missing",
    "price_calculation_method": "manual",
    "discount_card_status": "active",
}


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    if name not in ENUMS:
        raise KeyError(f"Unknown enumeration '{name}'")
    return ENUMS[name]


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, id_: str) -> str:
    """Повертає український підпис для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    for ident, lbl in enum_list:
        if ident == id_:
            return lbl
    raise KeyError(f"Unknown id '{id_}' for enumeration '{name}'")


def default(name: str) -> Optional[str]:
    """Повертає значення за замовчуванням для переліку або None."""
    _get_enum_list(name)
    return _DEFAULTS.get(name)
