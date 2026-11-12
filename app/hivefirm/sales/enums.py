# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «Продажі» (PRD-001).

Усі перерахування підсистеми «Продажі» визначені в цьому модулі.
Ідентифікатори та українські назви відповідають документації docs/продажі/перерахування.md
та специфікації tasks/продажі/PRD-001-перерахування-продажів.md.
"""

from typing import Any, Mapping, Optional, Sequence, Union

# 1. Види операцій замовлення покупця
CUSTOMER_ORDER_OPERATION_KIND: dict[str, str] = {
    "sale": "Замовлення на продаж",
    "work_order": "Замовлення-наряд",
}

# 2. Група стану замовлення
ORDER_STATE_GROUP: dict[str, str] = {
    "open": "Відкрите",
    "in_progress": "В роботі",
    "completed": "Завершене",
    "canceled": "Скасоване",
}

# 3. Види операцій видаткової накладної
SALES_SHIPMENT_OPERATION_KIND: dict[str, str] = {
    "sale": "Продаж",
    "commission_transfer": "Передача на комісію",
    "processing_transfer": "Передача в переробку",
}

# 4. Види операцій повернення від покупця
CUSTOMER_RETURN_OPERATION_KIND: dict[str, str] = {
    "from_customer": "Повернення від покупця",
    "from_commission_agent": "Повернення від комісіонера",
}

# 5. Джерело матеріалу
WORK_MATERIAL_SOURCE: dict[str, str] = {
    "own": "Матеріали виконавця",
    "customer": "Матеріали замовника",
}

# Константи за замовчуванням
DEFAULTS: dict[str, str] = {
    "customer_order_operation_kind": "sale",
    "sales_shipment_operation_kind": "sale",
    "customer_return_operation_kind": "from_customer",
}


def select_options(enum_obj: Union[Mapping[str, Any], Sequence[Any]]) -> str:
    """Повертає значення для поля Select (ідентифікатори через новий рядок)."""
    if isinstance(enum_obj, Mapping):
        return "\n".join(str(k) for k in enum_obj.keys())
    if isinstance(enum_obj, (list, tuple)):
        items = []
        for item in enum_obj:
            if isinstance(item, (list, tuple)) and len(item) >= 1:
                items.append(str(item[0]))
            elif isinstance(item, str):
                items.append(item)
            else:
                items.append(str(item))
        return "\n".join(items)
    raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")


def available_shipment_kinds(options: Optional[Mapping[str, Any]] = None) -> list[str]:
    """Фільтр доступності видів операцій видаткової накладної.

    Без use_commission_out: приховано commission_transfer.
    Без use_production: приховано processing_transfer.
    За замовчуванням доступний лише 'sale'.
    """
    opts = options or {}
    kinds = ["sale"]
    if opts.get("use_commission_out"):
        kinds.append("commission_transfer")
    if opts.get("use_production"):
        kinds.append("processing_transfer")
    return kinds


def available_order_kinds(options: Optional[Mapping[str, Any]] = None) -> list[str]:
    """Фільтр доступності видів операцій замовлення покупця.

    Без use_work_orders: лише 'sale'.
    При use_work_orders: ['sale', 'work_order'].
    """
    opts = options or {}
    kinds = ["sale"]
    if opts.get("use_work_orders"):
        kinds.append("work_order")
    return kinds


def available_return_kinds(options: Optional[Mapping[str, Any]] = None) -> list[str]:
    """Фільтр доступності видів операцій повернення від покупця.

    Без use_commission_out: лише 'from_customer'.
    При use_commission_out: ['from_customer', 'from_commission_agent'].
    """
    opts = options or {}
    kinds = ["from_customer"]
    if opts.get("use_commission_out"):
        kinds.append("from_commission_agent")
    return kinds
