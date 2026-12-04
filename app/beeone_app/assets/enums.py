# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «майно» (MAI-001).

Усі перерахування підсистеми «майно» визначені в одному місці,
їхні ідентифікатори й українські мітки збігаються з документацією,
їх використовують поля Select усіх DocType підсистеми.
"""

from typing import List, Tuple

# 5 переліків підсистеми «майно» згідно з docs/майно/перерахування.md
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Група необоротних активів
    "asset_group": [
        ("land", "Земельні ділянки"),
        ("buildings", "Будинки та споруди"),
        ("machinery", "Машини та обладнання"),
        ("vehicles", "Транспортні засоби"),
        ("tools_furniture", "Інструменти, прилади, інвентар (меблі)"),
        ("other_fixed", "Інші основні засоби"),
        ("low_value", "Малоцінні необоротні матеріальні активи"),
        ("intangible", "Нематеріальні активи"),
    ],
    # 2. Метод амортизації
    "depreciation_method": [
        ("straight_line", "Прямолінійний"),
        ("reducing_balance", "Зменшення залишкової вартості"),
        ("accelerated_reducing", "Прискореного зменшення залишкової вартості"),
        ("cumulative", "Кумулятивний"),
        ("production", "Виробничий"),
        ("none", "Без амортизації"),
        ("once_100", "100 % при введенні"),
        ("once_50_50", "50 % + 50 %"),
    ],
    # 3. Стан майна
    "asset_state": [
        ("not_accepted", "Не прийнято до обліку"),
        ("in_use", "В експлуатації"),
        ("disposed", "Вибуло"),
    ],
    # 4. Вид вибуття
    "disposal_kind": [
        ("write_off", "Списання (ліквідація)"),
        ("sale", "Продаж"),
        ("shortage", "Нестача при інвентаризації"),
        ("free_transfer", "Безоплатна передача"),
    ],
    # 5. Вид прийняття до обліку
    "acquisition_kind": [
        ("from_inventory", "Із запасів"),
        ("from_investments", "Із капітальних інвестицій"),
        ("surplus", "Оприбуткування лишку"),
    ],
    # 6. Вид оренди
    "lease_kind": [
        ("operating", "Операційна оренда"),
        ("finance", "Фінансова оренда"),
    ],
    # 7. Метод списання спецодягу
    "special_wear_writeoff_method": [
        ("at_once", "100 % при передачі"),
        ("half", "50 % + 50 %"),
        ("even", "Рівномірно за строк корисного використання"),
    ],
    # 8. Група НМА за ПКУ (ст. 138.3.4)
    "intangible_tax_group": [
        ("natural_resources", "1. Права користування природними ресурсами"),
        ("property_use", "2. Права користування майном"),
        ("trademarks", "3. Права на комерційні позначення"),
        ("industrial_property", "4. Права на об'єкти промислової власності"),
        ("copyright", "5. Авторське право та суміжні з ним права"),
        ("other_intangible", "6. Інші нематеріальні активи"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "asset_group": "machinery",
    "depreciation_method": "straight_line",
    "asset_state": "not_accepted",
    "disposal_kind": "write_off",
    "acquisition_kind": "from_inventory",
    "lease_kind": "operating",
    "special_wear_writeoff_method": "at_once",
    "intangible_tax_group": "natural_resources",
}

# Мінімальний строк групи НМА за ПКУ ст. 138.3.4, міс.; None — за правовстановлювальним документом
INTANGIBLE_TAX_GROUP_MIN_MONTHS: dict[str, int | None] = {
    "natural_resources": None,
    "property_use": None,
    "trademarks": None,
    "industrial_property": 60,
    "copyright": 24,
    "other_intangible": 24,
}

# Аліаси для підтримки альтернативних назв
_ALIASES: dict[str, str] = {
    "linear": "straight_line",
    "declining_balance": "reducing_balance",
    "units_of_production": "production",
    "accepted": "in_use",
    "depreciating": "in_use",
    "written_off": "disposed",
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


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    val = _ALIASES.get(value, value)
    for ident, lbl in enum_list:
        if ident == val or ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку."""
    if name not in ENUMS:
        raise KeyError(f"Unknown enumeration '{name}'")
    if name in _DEFAULTS:
        return _DEFAULTS[name]
    return ENUMS[name][0][0]
