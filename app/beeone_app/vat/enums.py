# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «пдв» (PDV-001).

Усі перерахування підсистеми «пдв» визначені в одному місці,
їхні ідентифікатори й українські мітки збігаються з документацією docs/пдв/перерахування.md
та специфікацією tasks/пдв/PDV-001-перерахування-пдв-структура.md.
"""

from typing import List, Tuple

# Переліки підсистеми ПДВ згідно з docs/пдв/перерахування.md та вимогами PDV-001
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид податкової накладної
    "tax_invoice_kind": [
        ("ordinary", "Звичайна"),
        ("summary", "Зведена"),
    ],
    # 2. Вид операції податкової накладної
    "tax_invoice_operation": [
        ("shipment", "За відвантаженням"),
        ("prepayment", "За оплатою (аванс)"),
        ("summary_month", "Зведена за місяць"),
    ],
    # 3. Перша подія
    "first_event_kind": [
        ("goods_shipment", "Відвантаження товарів"),
        ("service_document", "Оформлення документа про послуги"),
        ("payment", "Оплата"),
        ("return", "Повернення"),
    ],
    # 4. Напрям
    "vat_direction": [
        ("issued", "Видані (зобов'язання)"),
        ("received", "Отримані (кредит)"),
    ],
    # 5. Тип причини невидачі податкової накладної
    "no_invoice_reason": [
        ("none", "Немає (ПН складається)"),
        ("buyer_not_payer", "Покупець — неплатник ПДВ / фізична особа"),
        ("below_threshold", "Покупець не вимагає ПН (розрахунок до 200 грн)"),
        ("retail_fiscal", "Роздрібний продаж через РРО/ПРРО"),
        ("own_nonproduction", "На себе: передача у підрозділ невиробничого призначення (тип причини 04)"),
        ("asset_liquidation", "На себе: ліквідація основних засобів (тип причини 05)"),
        ("free_supply", "На себе: безоплатна передача за звичайною ціною (тип причини 12)"),
        ("non_business_use", "На себе: використання не в господарській діяльності, нестача, списання (тип причини 13)"),
        ("below_purchase_price", "На себе: перевищення ціни придбання над ціною постачання (тип причини 15)"),
        ("below_residual_value", "На себе: перевищення залишкової вартості активів над ціною постачання (тип причини 16)"),
        ("non_object_operations", "На себе: придбання для операцій поза об'єктом оподаткування (тип причини 08)"),
        ("exempt_operations", "На себе: придбання для звільнених від оподаткування операцій (тип причини 09)"),
        ("other", "Інше"),
    ],
    # 6. Статус реєстрації в ЄРПН
    "erpn_status": [
        ("not_registered", "Не зареєстровано"),
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("registered", "Зареєстровано"),
        ("rejected", "Відхилено"),
        ("suspended", "Реєстрацію зупинено"),
    ],
    # 7. Причина коригування
    "adjustment_reason": [
        ("return", "Повернення товарів / послуг"),
        ("price_change", "Зміна ціни"),
        ("qty_change", "Зміна кількості"),
        ("cancellation", "Скасування операції"),
        ("rate_correction", "Зміна ставки / помилка"),
        ("other", "Інше"),
    ],
    # 8. Тип кредиту
    "credit_kind": [
        ("full", "Повний кредит"),
        ("none", "Без права на кредит"),
        ("pro_rata", "Пропорційно (змішане використання)"),
    ],
    # 9. Типи операцій ПДВ
    "vat_operation_type": [
        ("taxable_20", "Оподатковується за ставкою 20 %"),
        ("taxable_7", "Оподатковується за ставкою 7 %"),
        ("taxable_14", "Оподатковується за ставкою 14 %"),
        ("export_0", "Нульова ставка: експорт"),
        ("exempt", "Звільнені від оподаткування"),
        ("non_taxable", "Не є об'єктом оподаткування"),
    ],
}

# Аліаси назв перерахувань для гнучкості
_ENUM_ALIASES: dict[str, str] = {
    "tax_invoice_kinds": "tax_invoice_kind",
    "invoice_kind": "tax_invoice_kind",
    "invoice_kinds": "tax_invoice_kind",
    "tax_invoice_operations": "tax_invoice_operation",
    "invoice_operation": "tax_invoice_operation",
    "invoice_operations": "tax_invoice_operation",
    "first_event_kinds": "first_event_kind",
    "first_event": "first_event_kind",
    "first_events": "first_event_kind",
    "vat_directions": "vat_direction",
    "direction": "vat_direction",
    "directions": "vat_direction",
    "no_invoice_reasons": "no_invoice_reason",
    "erpn_statuses": "erpn_status",
    "erpn_state": "erpn_status",
    "erpn_states": "erpn_status",
    "adjustment_reasons": "adjustment_reason",
    "credit_kinds": "credit_kind",
    "vat_operation_types": "vat_operation_type",
    "vat_operation_class": "vat_operation_type",
    "vat_operation_classes": "vat_operation_type",
    "vat_operations": "vat_operation_type",
    "vat_operation": "vat_operation_type",
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "tax_invoice_kind": "ordinary",
    "tax_invoice_operation": "shipment",
    "first_event_kind": "goods_shipment",
    "vat_direction": "issued",
    "no_invoice_reason": "none",
    "erpn_status": "not_registered",
    "adjustment_reason": "return",
    "credit_kind": "full",
    "vat_operation_type": "taxable_20",
}

# Аліаси ідентифікаторів
_VALUE_ALIASES: dict[str, str] = {
    "prepared": "not_registered",
    "draft": "not_registered",
    "quantity_change": "qty_change",
    "rate_change": "rate_correction",
    "goods_return": "return",
    "taxable_main": "taxable_20",
    "taxable_other": "taxable_7",
    "zero_export": "export_0",
    "not_object": "non_taxable",
}


def _resolve_enum_name(name: str) -> str:
    name_str = str(name).strip()
    if name_str in ENUMS:
        return name_str
    name_lower = name_str.lower()
    if name_lower in ENUMS:
        return name_lower
    if name_lower in _ENUM_ALIASES:
        return _ENUM_ALIASES[name_lower]
    raise KeyError(f"Unknown enumeration '{name}'")


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    resolved_name = _resolve_enum_name(name)
    return ENUMS[resolved_name]


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    val = _VALUE_ALIASES.get(value, value)
    for ident, lbl in enum_list:
        if ident == val or ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку."""
    resolved_name = _resolve_enum_name(name)
    if resolved_name in _DEFAULTS:
        return _DEFAULTS[resolved_name]
    return ENUMS[resolved_name][0][0]


# Види операції вхідної ПН (`Incoming Tax Invoice.operation_kind`, docs/пдв/вхідна-податкова-накладна.md, «Види операцій»);
# окремо від ENUMS: це не перерахування платформи, а Select документа
INCOMING_TAX_INVOICE_OPERATIONS: list[tuple[str, str]] = [
    ("invoice", "Податкова накладна"),
    ("adjustment", "Розрахунок коригування, отриманий"),
    ("import", "Імпорт (митна декларація)"),
]
INCOMING_OPERATION_IMPORT = "import"
