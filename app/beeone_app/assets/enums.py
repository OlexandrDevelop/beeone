# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «майно» (MAI-001).

Усі перерахування підсистеми «майно» визначені в одному місці,
їхні ідентифікатори й українські мітки збігаються з документацією,
їх використовують поля Select усіх DocType підсистеми.
"""

from typing import List, Tuple

# Групи ОЗ за ПКУ ст. 138.3.3: (id, назва, мінімальний строк, міс. — None: не встановлено, поріг вартості, грн).
# Групи 3 і 4 розділені за видами: будівлі 20, споруди 15, передавальні пристрої 10 років; комп'ютери, телефони тощо
# вартістю понад поріг — 2 роки. Це початкові значення реєстру «Asset Group Norm» (діють, поки в реєстрі немає запису).
FIXED_ASSET_TAX_THRESHOLD = 20000
TAX_FIXED_GROUPS: list[tuple[str, str, int | None, int | None]] = [
    ("pku_1", "1. Земельні ділянки", None, None),
    ("pku_2", "2. Капітальні витрати на поліпшення земель", 180, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_3_buildings", "3. Будівлі", 240, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_3_structures", "3. Споруди", 180, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_3_transmission", "3. Передавальні пристрої", 120, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_4_machinery", "4. Машини та обладнання", 60, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_4_computers", "4. Комп'ютери, телефони, інформаційні системи", 24, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_5", "5. Транспортні засоби", 60, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_6", "6. Інструменти, прилади, інвентар (меблі)", 48, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_7", "7. Тварини", 72, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_8", "8. Багаторічні насадження", 120, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_9", "9. Інші основні засоби", 144, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_10", "10. Бібліотечні фонди", None, None),
    ("pku_11", "11. Малоцінні необоротні матеріальні активи", None, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_12", "12. Тимчасові (нетитульні) споруди", 60, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_13", "13. Природні ресурси", None, None),
    ("pku_14", "14. Інвентарна тара", 72, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_15", "15. Предмети прокату", 60, FIXED_ASSET_TAX_THRESHOLD),
    ("pku_16", "16. Довгострокові біологічні активи", 84, FIXED_ASSET_TAX_THRESHOLD),
]
TAX_FIXED_GROUP_MIN_MONTHS: dict[str, int | None] = {ident: months for ident, _n, months, _t in TAX_FIXED_GROUPS}
# групи ПКУ, які допускає група обліку (перша — за замовчуванням); для НМА групу ПКУ задає intangible_tax_group
ASSET_GROUP_TAX_GROUPS: dict[str, tuple[str, ...]] = {
    "land": ("pku_1",),
    "land_improvements": ("pku_2",),
    "buildings": ("pku_3_buildings", "pku_3_structures", "pku_3_transmission"),
    "machinery": ("pku_4_machinery", "pku_4_computers"),
    "vehicles": ("pku_5",),
    "tools_furniture": ("pku_6",),
    "animals": ("pku_7", "pku_16"),
    "perennials": ("pku_8", "pku_16"),
    "other_fixed": ("pku_9",),
    "library": ("pku_10",),
    "low_value": ("pku_11",),
    "temporary_structures": ("pku_12",),
    "natural_resources_tangible": ("pku_13",),
    "returnable_containers": ("pku_14",),
    "rental_items": ("pku_15",),
    "other_tangible": ("pku_9",),
}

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
        # T-2828: the rest of the groups of the accounts 10, 11 (docs/майно/необоротні-активи.md › А4)
        ("land_improvements", "Капітальні витрати на поліпшення земель"),
        ("animals", "Робоча й продуктивна худоба"),
        ("perennials", "Багаторічні насадження"),
        ("library", "Бібліотечні фонди"),
        ("temporary_structures", "Тимчасові (нетитульні) споруди"),
        ("natural_resources_tangible", "Природні ресурси"),
        ("returnable_containers", "Інвентарна тара"),
        ("rental_items", "Предмети прокату"),
        ("other_tangible", "Інші необоротні матеріальні активи"),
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
    # 9. Група основних засобів за ПКУ (ст. 138.3.3), T-2828
    "tax_fixed_group": [(ident, name) for ident, name, _months, _threshold in TAX_FIXED_GROUPS],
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
    "tax_fixed_group": "pku_4_machinery",
}

# Мінімальний строк групи НМА за ПКУ ст. 138.3.4, міс.; None — за правовстановлювальним документом
INTANGIBLE_TAX_GROUP_MIN_MONTHS: dict[str, int | None] = {
    "natural_resources": None,
    "property_use": None,
    "trademarks": None,
    "industrial_property": 60,  # ПКУ 138.3.4: не менше 5 років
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


def default_tax_group(asset_group: str) -> str | None:
    """Група ОЗ за ПКУ за замовчуванням для групи обліку (None — для НМА)."""
    groups = ASSET_GROUP_TAX_GROUPS.get(asset_group)
    return groups[0] if groups else None
