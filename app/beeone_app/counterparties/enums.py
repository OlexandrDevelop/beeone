# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «контрагенти» (KNT-001).

Усі перерахування підсистеми існують як одне джерело істини:
поля Select інших задач беруть варіанти звідси, значення зберігаються
ідентифікаторами, підписи — українські переклади.
"""

from typing import Any, List, Optional, Tuple, Union

# 12 переліків підсистеми «контрагенти»
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид контрагента
    "counterparty_kind": [
        ("legal_entity", "Юридична особа"),
        ("individual", "Фізична особа"),
        ("sole_proprietor", "Фізична особа — підприємець"),
    ],
    # 2. Вид договору
    "contract_kind": [
        ("with_customer", "З покупцем"),
        ("with_supplier", "З постачальником"),
        ("with_commission_agent", "З комісіонером"),
        ("with_consignor", "З комітентом"),
        ("other", "Інше"),
    ],
    # 3. Ведення взаєморозрахунків
    "settlement_mode": [
        ("by_contract", "За договором"),
        ("by_documents", "За розрахунковими документами"),
    ],
    # 4. Роль контактної особи
    "contact_role": [
        ("director", "Керівник"),
        ("chief_accountant", "Головний бухгалтер"),
        ("purchasing_manager", "Менеджер із закупівель"),
        ("sales_manager", "Менеджер з продажу"),
        ("logistician", "Логіст / склад"),
        ("other", "Інше"),
    ],
    # 5. Вид сегмента
    "segment_kind": [
        ("dynamic", "Динамічний"),
        ("static", "Статичний"),
    ],
    # 6. Поєднання умов сегмента
    "segment_combine_mode": [
        ("all", "І"),
        ("any", "АБО"),
    ],
    # 7. Порівняння умови сегмента
    "segment_comparison": [
        ("eq", "Дорівнює"),
        ("ne", "Не дорівнює"),
        ("in", "В списку"),
        ("not_in", "Не в списку"),
        ("in_group", "В групі"),
        ("not_in_group", "Не в групі"),
        ("contains", "Містить"),
        ("filled", "Заповнено"),
        ("not_filled", "Не заповнено"),
    ],
    # 8. Тип власника контактної інформації
    "contact_info_owner_type": [
        ("counterparty", "Контрагент"),
        ("contact_person", "Контактна особа"),
        ("organization", "Організація"),
        ("business_unit", "Структурна одиниця"),
        ("individual", "Фізична особа"),
        ("lead", "Лід"),
    ],
    # 9. Тип контактної інформації
    "contact_info_type": [
        ("address", "Адреса"),
        ("phone", "Телефон"),
        ("email", "Електронна пошта"),
        ("web", "Веб-сторінка"),
        ("other", "Інше"),
    ],
    # 10. Вид контактної інформації
    "contact_info_kind": [
        ("legal_address", "Юридична адреса"),
        ("actual_address", "Фактична адреса"),
        ("postal_address", "Поштова адреса"),
        ("delivery_address", "Адреса доставки"),
        ("work_phone", "Телефон робочий"),
        ("mobile_phone", "Телефон мобільний"),
        ("fax", "Факс"),
        ("email", "Електронна пошта"),
        ("website", "Веб-сторінка"),
        ("other", "Інше"),
    ],
    # 11. Розділ досьє
    "dossier_section": [
        ("general", "Загальні відомості"),
        ("settlements", "Взаєморозрахунки"),
        ("sales", "Продажі"),
        ("purchases", "Закупівлі"),
        ("open_orders", "Незавершені замовлення"),
        ("payments", "Оплати"),
        ("crm", "Взаємодія"),
        ("contracts", "Договори"),
        ("contacts", "Контактні особи"),
        ("segments", "Сегменти"),
    ],
    # 12. Валюта показників досьє
    "dossier_currency_mode": [
        ("accounting", "Валюта обліку"),
        ("contract", "Валюта договору"),
    ],
}

# Відповідність виду контактної інформації його типу
CONTACT_INFO_KIND_TYPE: dict[str, str] = {
    "legal_address": "address",
    "actual_address": "address",
    "postal_address": "address",
    "delivery_address": "address",
    "work_phone": "phone",
    "mobile_phone": "phone",
    "fax": "phone",
    "email": "email",
    "website": "web",
    "other": "other",
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "counterparty_kind": "legal_entity",
    "settlement_mode": "by_contract",
    "segment_kind": "dynamic",
    "segment_combine_mode": "all",
    "dossier_currency_mode": "accounting",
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
