# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «взаєморозрахунки» (VZR-001).

Усі перерахування підсистеми взаєморозрахунків визначені в цьому модулі.
Ідентифікатори та українські назви відповідають документації docs/взаєморозрахунки/перерахування.md
та специфікації tasks/взаєморозрахунки/VZR-001-перерахування-взаєморозрахунків.md.
"""

from typing import Any, Mapping, Sequence, Union


# 1. Тип розрахунків (settlement_type)
class SettlementType:
    DEBT = "debt"
    ADVANCE = "advance"

    OPTIONS = (DEBT, ADVANCE)

    LABELS = {
        DEBT: "Борг",
        ADVANCE: "Аванс",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


settlement_type = SettlementType


# 2. Вид операції взаємозаліку (debt_offset_kind)
class DebtOffsetKind:
    COUNTER_CLAIMS = "counter_claims"
    DEBT_TRANSFER = "debt_transfer"
    ADVANCE_OFFSET = "advance_offset"
    INTER_ORGANIZATION = "inter_organization"

    OPTIONS = (
        COUNTER_CLAIMS,
        DEBT_TRANSFER,
        ADVANCE_OFFSET,
        INTER_ORGANIZATION,
    )

    LABELS = {
        COUNTER_CLAIMS: "Залік зустрічних вимог",
        DEBT_TRANSFER: "Перенесення боргу",
        ADVANCE_OFFSET: "Зарахування авансу",
        INTER_ORGANIZATION: "Між організаціями",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


debt_offset_kind = DebtOffsetKind


# 3. Вид коригування боргу (debt_adjustment_kind)
class DebtAdjustmentKind:
    WRITE_OFF_RECEIVABLE = "write_off_receivable"
    WRITE_OFF_PAYABLE = "write_off_payable"
    MANUAL = "manual"

    OPTIONS = (
        WRITE_OFF_RECEIVABLE,
        WRITE_OFF_PAYABLE,
        MANUAL,
    )

    LABELS = {
        WRITE_OFF_RECEIVABLE: "Списання дебіторської заборгованості",
        WRITE_OFF_PAYABLE: "Списання кредиторської заборгованості",
        MANUAL: "Ручне коригування",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


debt_adjustment_kind = DebtAdjustmentKind


# 4. Напрям коригування (adjustment_direction)
class AdjustmentDirection:
    INCREASE = "increase"
    DECREASE = "decrease"

    OPTIONS = (INCREASE, DECREASE)

    LABELS = {
        INCREASE: "Збільшити борг",
        DECREASE: "Зменшити борг",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


adjustment_direction = AdjustmentDirection


# 5. Стан акта звірки (reconciliation_state)
class ReconciliationState:
    DRAFT = "draft"
    SENT = "sent"
    AGREED = "agreed"
    DISPUTED = "disputed"

    OPTIONS = (
        DRAFT,
        SENT,
        AGREED,
        DISPUTED,
    )

    LABELS = {
        DRAFT: "Чернетка",
        SENT: "Надіслано контрагенту",
        AGREED: "Погоджено",
        DISPUTED: "Є розбіжності",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


reconciliation_state = ReconciliationState


# 6. База розрахунку прострочення (aging_basis)
class AgingBasis:
    DUE_DATE = "due_date"
    DOCUMENT_DATE = "document_date"

    OPTIONS = (DUE_DATE, DOCUMENT_DATE)

    LABELS = {
        DUE_DATE: "За строком оплати",
        DOCUMENT_DATE: "За датою документа",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


aging_basis = AgingBasis


# 7. Напрям зворотної тари (packaging_direction, VZR-031)
class PackagingDirection:
    OURS_AT_COUNTERPARTY = "ours_at_counterparty"
    COUNTERPARTY_AT_US = "counterparty_at_us"

    OPTIONS = (OURS_AT_COUNTERPARTY, COUNTERPARTY_AT_US)

    LABELS = {
        OURS_AT_COUNTERPARTY: "Наша тара в контрагента",
        COUNTERPARTY_AT_US: "Тара контрагента в нас",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


packaging_direction = PackagingDirection


# 8. Вид повернення тари (packaging_return_kind, VZR-031)
class PackagingReturnKind:
    TO_SUPPLIER = "to_supplier"
    FROM_CUSTOMER = "from_customer"

    OPTIONS = (TO_SUPPLIER, FROM_CUSTOMER)

    LABELS = {
        TO_SUPPLIER: "Постачальнику",
        FROM_CUSTOMER: "Від покупця",
    }

    @classmethod
    def label(cls, val: str) -> str:
        return cls.LABELS.get(val, val)


packaging_return_kind = PackagingReturnKind


# Додаткова константа підсистеми
LEDGER_KINDS: tuple[str, str] = ("customer", "supplier")

LEDGER_KIND_LABELS: dict[str, str] = {
    "customer": "Покупці",
    "supplier": "Постачальники",
}


def label(enum_obj: Any, ident: str | None = None) -> str:
    """Повертає український підпис для ідентифікатора перерахування."""
    if ident is None and isinstance(enum_obj, str):
        # Виклик виду label("debt")
        ident = enum_obj
        for cls in (
            SettlementType,
            DebtOffsetKind,
            DebtAdjustmentKind,
            AdjustmentDirection,
            ReconciliationState,
            AgingBasis,
            PackagingDirection,
            PackagingReturnKind,
        ):
            if ident in cls.LABELS:
                return cls.LABELS[ident]
        if ident in LEDGER_KIND_LABELS:
            return LEDGER_KIND_LABELS[ident]
        return ident

    if hasattr(enum_obj, "label") and callable(getattr(enum_obj, "label")):
        return enum_obj.label(ident)

    if hasattr(enum_obj, "LABELS") and isinstance(enum_obj.LABELS, dict):
        return enum_obj.LABELS.get(ident, ident)

    return str(ident)


def select_options(enum_obj: Union[Any, Mapping[str, Any], Sequence[Any]]) -> str:
    """Повертає значення для поля Select (ідентифікатори через новий рядок)."""
    if hasattr(enum_obj, "OPTIONS"):
        opts = getattr(enum_obj, "OPTIONS")
        return "\n".join(str(opt) for opt in opts)

    if isinstance(enum_obj, Mapping):
        return "\n".join(str(k) for k in enum_obj.keys())

    if isinstance(enum_obj, (list, tuple)):
        items = []
        for item in enum_obj:
            if isinstance(item, (list, tuple)) and len(item) >= 1:
                items.append(str(item[0]))
            else:
                items.append(str(item))
        return "\n".join(items)

    return ""
