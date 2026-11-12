# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «компанія» (KOM-001).

Усі перерахування підсистеми «компанія» визначені в одному місці,
їхні ідентифікатори й українські мітки збігаються з документацією,
їх використовують поля Select усіх DocType підсистеми.
"""

from typing import Optional

# 15 переліків підсистеми «компанія» згідно з docs/компанія/перерахування.md
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид особи організації
    "legal_entity_kind": [
        ("legal_entity", "Юридична особа"),
        ("individual_entrepreneur", "ФОП"),
    ],
    # 2. Тип структурної одиниці
    "unit_type": [
        ("warehouse", "Склад"),
        ("retail_store", "Роздрібний магазин"),
        ("department", "Підрозділ"),
    ],
    # 3. Тип торгової точки
    "retail_point_kind": [
        ("automated", "Автоматизована"),
        ("non_automated", "Неавтоматизована"),
    ],
    # 4. Тип власника банківського рахунку
    "bank_account_owner_type": [
        ("organization", "Організація"),
        ("counterparty", "Контрагент"),
    ],
    # 5. Система оподаткування
    "tax_system": [
        ("general", "Загальна система"),
        ("simplified_1", "Єдиний податок, 1 група"),
        ("simplified_2", "Єдиний податок, 2 група"),
        ("simplified_3", "Єдиний податок, 3 група"),
        ("simplified_4", "Єдиний податок, 4 група"),
    ],
    # 6. Метод собівартості
    "cost_method": [
        ("average_month", "Середня за місяць"),
        ("fifo", "FIFO"),
    ],
    # 7. Рід
    "gender": [
        ("masculine", "Чоловічий"),
        ("feminine", "Жіночий"),
        ("neuter", "Середній"),
    ],
    # 8. Спосіб встановлення курсу валюти
    "rate_method": [
        ("manual", "Ручне введення"),
        ("nbu_download", "Завантаження з НБУ"),
        ("calculated", "Розрахунок від іншої валюти"),
    ],
    # 9. Джерело курсу
    "rate_source": [
        ("manual", "Введено вручну"),
        ("nbu", "Завантажено з НБУ"),
    ],
    # 10. Вид відповідальної особи
    "responsible_kind": [
        ("head", "Керівник"),
        ("chief_accountant", "Головний бухгалтер"),
        ("cashier", "Касир"),
        ("storekeeper", "Комірник"),
        ("vat_authorized", "Уповноважена особа ПДВ"),
    ],
    # 11. Види операцій введення залишків
    "opening_balance_kind": [
        ("inventory", "Запаси"),
        ("cash", "Гроші"),
        ("customer_settlements", "Розрахунки з покупцями"),
        ("supplier_settlements", "Розрахунки з постачальниками"),
        ("advance_holders", "Підзвітні особи"),
        ("payroll_settlements", "Розрахунки з персоналом"),
        ("commission_out", "Запаси на комісії, передані"),
        ("commission_in", "Запаси на комісії, прийняті"),
        ("fixed_assets", "Майно"),
    ],
    # 12. Період нумерації
    "numbering_reset": [
        ("never", "Не скидати"),
        ("yearly", "Щороку"),
        ("monthly", "Щомісяця"),
    ],
    # 13. Періодичність
    "periodicity": [
        ("day", "День"),
        ("week", "Тиждень"),
        ("month", "Місяць"),
        ("quarter", "Квартал"),
        ("year", "Рік"),
    ],
    # 14. Область застосування додаткового реквізиту
    "attribute_scope": [
        ("item", "Номенклатура"),
        ("item_variant", "Характеристика"),
        ("counterparty", "Контрагент"),
        ("contract", "Договір контрагента"),
        ("organization", "Організація"),
        ("document", "Документ"),
    ],
    # 15. Періодичність декларації з ПДВ
    "vat_return_periodicity": [
        ("month", "Місяць"),
        ("quarter", "Квартал"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "cost_method": "average_month",
    "periodicity": "month",
    "numbering_reset": "yearly",
    "vat_return_periodicity": "month",
    "rate_method": "manual",
    "rate_source": "manual",
}


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    if name not in ENUMS:
        raise KeyError(f"Unknown enumeration '{name}'")
    return ENUMS[name]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    enum_list = _get_enum_list(name)
    return "\n".join(ident for ident, _ in enum_list)


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    for ident, lbl in enum_list:
        if ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку:

    явне з _DEFAULTS або перше значення зі списку переліку.
    """
    enum_list = _get_enum_list(name)
    if name in _DEFAULTS:
        return _DEFAULTS[name]
    return enum_list[0][0]
