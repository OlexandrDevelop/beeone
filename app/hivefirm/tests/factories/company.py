# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «компанія»."""

from typing import Optional
from hivefirm.company.enums import ENUMS


def make_enum_value(name: str, value: Optional[str] = None) -> str:
    """Повертає ідентифікатор значення для переліку підсистеми компанія.

    Якщо value не вказано, повертає перше значення переліку.
    Якщо value вказано, перевіряє його належність переліку і повертає його.
    Якщо name не існує в ENUMS, викликає KeyError.
    Якщо value вказано, але відсутнє в переліку, викликає ValueError.
    """
    if name not in ENUMS:
        raise KeyError(f"Unknown enum '{name}'")

    valid_ids = [ident for ident, _ in ENUMS[name]]
    if value is None:
        return valid_ids[0]

    if value not in valid_ids:
        raise ValueError(f"Invalid value '{value}' for enum '{name}'. Valid values: {valid_ids}")

    return value
