# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Price Setting (CIN-006): the HiveFirm document «Встановлення цін».

Numbering, author, row numbers and the row counter (CIN-006); the current price of a row, its unit conversion and
the price calculation (CIN-013, docs/ціноутворення/встановлення-цін.md А1, А2). Write and posting checks (CIN-014)
and the register movements (CIN-015) are separate tasks.
"""

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import get_datetime

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВЦ"
TABLES = {"own_prices": "prices", "counterparty_prices": "counterparty_prices"}
CENT = Decimal("0.01")
ROUNDING_STEPS = {
    "step_0_01": CENT,
    "step_0_05": Decimal("0.05"),
    "step_0_10": Decimal("0.1"),
    "step_0_50": Decimal("0.5"),
    "step_1": Decimal(1),
    "step_5": Decimal(5),
    "step_10": Decimal(10),
    "step_50": Decimal(50),
    "step_100": Decimal(100),
}
REGISTERS = {
    "own_prices": ("Item Price", "price_type"),
    "counterparty_prices": ("Counterparty Item Price", "counterparty_price_type"),
}


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _get(obj, key, default=None):
    value = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return default if value is None else value


def _round2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def moment(posting_date, posting_time=None):
    """The moment the prices start to act: posting_date + posting_time."""
    return get_datetime(f"{str(posting_date)[:10]} {posting_time or '00:00:00'}")


def unit_factor(item, uom) -> Decimal:
    """The factor of the unit of the item: 1 for the main unit, the Item UOM factor otherwise."""
    if not item or not uom:
        return Decimal(1)
    found = frappe.db.get_value("Item UOM", {"item": item, "uom": uom}, "conversion_factor")
    return _d(found) or Decimal(1)


def register_slice(kind, price_type, item, item_variant, at, registrar=None):
    """А1 steps 1-2: the last record of the key strictly before `at` as (price, k_reg), or None.

    The records of the document itself (`registrar`) are ignored; a variant without its own price falls back
    to the empty variant. The price is not touched by the unit or the currency of the row.
    """
    register, type_field = REGISTERS[kind]
    for variant in (item_variant, None) if item_variant else (None,):
        filters = {
            type_field: price_type,
            "item": item,
            "item_variant": variant or ["is", "not set"],
            "period": ["<", at],
        }
        if registrar:
            filters["registrar"] = ["!=", registrar]
        found = frappe.get_all(
            register,
            filters=filters,
            fields=["price", "conversion_factor"],
            order_by="period desc, creation desc",
            limit=1,
        )
        if found:
            return _d(found[0].price), (_d(found[0].conversion_factor) or Decimal(1))
    return None


def calc_old_price(doc, row):
    """А1: the current price of the row in the unit of the row, or None («ціни ще немає»)."""
    kind = _get(doc, "operation_kind")
    price_type = _get(row, "price_type") if kind == "own_prices" else _get(doc, "counterparty_price_type")
    if kind not in REGISTERS or not price_type or not _get(row, "item"):
        return None
    found = register_slice(
        kind,
        price_type,
        row.item,
        _get(row, "item_variant"),
        moment(_get(doc, "posting_date") or frappe.utils.today(), _get(doc, "posting_time")),
        registrar=_get(doc, "name"),
    )
    if not found:
        return None
    price, k_reg = found
    return float(_round2(price / k_reg * (_d(_get(row, "conversion_factor", 1)) or Decimal(1))))


def refresh_old_price(doc, row):
    """Set old_price (and the currency of a «Ціни» row) from the register; the new price is never touched."""
    row.old_price = calc_old_price(doc, row)
    if _get(doc, "operation_kind") == "own_prices":
        row.currency = frappe.db.get_value("Price Type", row.price_type, "currency") if row.price_type else None


def source_price(doc, row, source_type, at, kind="own_prices"):
    """The price per base unit of the source key at `at`, or None."""
    found = register_slice(kind, source_type, row.item, _get(row, "item_variant"), at)
    return None if not found else found[0] / found[1]


def calc_new_price(method, base, percent=0, amount=0, rounding_method="step_0_01", round_up=False):
    """А2 steps 3 and 5: the new price from the base price (source price or old_price), rounded, not below 0."""
    base = _d(base)
    if method in ("from_price_type", "from_counterparty_price"):
        price = base * (1 + _d(percent) / 100)
    elif method == "by_percent":
        price = base * (1 + _d(percent) / 100)
    elif method == "by_amount":
        price = base + _d(amount)
    else:
        frappe.throw(f"Невідомий метод зміни цін: {method}")
    step = ROUNDING_STEPS.get(rounding_method or "step_0_01", CENT)
    rounding = ROUND_CEILING if round_up else ROUND_HALF_UP
    return float(max((price / step).quantize(Decimal(1), rounding=rounding) * step, Decimal(0)))


class PriceSetting(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.number_rows()
        self.recount()
        self.refresh_old_prices()

    def refresh_old_prices(self):
        """old_price is always calculated on the server (А1), whatever the caller sent."""
        table = TABLES.get(self.operation_kind)
        for row in (self.get(table) or []) if table else []:
            refresh_old_price(self, row)

    def number_rows(self):
        for table in TABLES.values():
            for index, row in enumerate(self.get(table) or [], start=1):
                row.idx = index

    def recount(self):
        """rows_count = rows of the table of the operation kind."""
        table = TABLES.get(self.operation_kind)
        self.rows_count = len(self.get(table) or []) if table else 0
