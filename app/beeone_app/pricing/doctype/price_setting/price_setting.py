# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Price Setting (CIN-006): the HiveFirm document «Встановлення цін».

Numbering, author, row numbers and the row counter (CIN-006); the current price of a row, its unit conversion and
the price calculation (CIN-013, docs/ціноутворення/встановлення-цін.md А1, А2); write and posting checks and the
later-records warning (CIN-014, «Перевірки при записі і проведенні», А3); the register movements and their unposting
and reposting (CIN-015, «Рухи по регістрах»).
"""

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import get_datetime

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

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
TABLE_TITLES = {"own_prices": "Ціни", "counterparty_prices": "Ціни контрагента"}
KIND_TITLES = {"own_prices": "Ціни номенклатури", "counterparty_prices": "Ціни контрагента"}
REGISTERS = {
    "own_prices": ("Item Price", "price_type"),
    "counterparty_prices": ("Counterparty Item Price", "counterparty_price_type"),
}
MOVEMENT_REGISTERS = ["Item Price", "Counterparty Item Price"]


def ensure_movement_registers():
    """CIN-015: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Price Setting")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Price Setting", wanted)


def on_doctype_update():
    ensure_movement_registers()


FIELD_LABELS = {
    "operation_kind": "Вид операції",
    "posting_date": "Дата",
    "counterparty": "Контрагент",
    "counterparty_price_type": "Вид цін контрагента",
}


def _label(field) -> str:
    return FIELD_LABELS[field]


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _get(obj, key, default=None):
    value = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return default if value is None else value


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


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
        _get(row, "item"),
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
    _set(row, "old_price", calc_old_price(doc, row))
    if _get(doc, "operation_kind") == "own_prices":
        pt = _get(row, "price_type")
        _set(row, "currency", frappe.db.get_value("Price Type", pt, "currency") if pt else None)


def source_price(doc, row, source_type, at, kind="own_prices"):
    """The price per base unit of the source key at `at`, or None."""
    found = register_slice(kind, source_type, _get(row, "item"), _get(row, "item_variant"), at)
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

    def before_validate(self):
        # the text of the docs instead of the platform «mandatory» message
        for field in ("operation_kind", "posting_date"):
            if not self.get(field):
                frappe.throw(f"Не заповнено поле „{_label(field)}“")
        if self.operation_kind == "counterparty_prices":
            for field in ("counterparty", "counterparty_price_type"):
                if not self.get(field):
                    frappe.throw(f"Не заповнено поле „{_label(field)}“")

    def validate(self):
        self.number_rows()
        self.recount()
        self.check_header()
        self.check_tables()
        self.check_rows()
        self.refresh_old_prices()

    def before_submit(self):
        ensure_movement_registers()
        self.check_posting()
        self.warn_later_records()

    def active_rows(self):
        table = TABLES.get(self.operation_kind)
        return list(self.get(table) or []) if table else []

    def check_header(self):
        if self.operation_kind != "counterparty_prices":
            return
        found = frappe.db.get_value("Counterparty", self.counterparty, ["is_supplier", "counterparty_name"])
        supplier, name = found or (0, self.counterparty)
        if not supplier:
            frappe.throw(f"Контрагент „{name}“ не є постачальником")
        owner, title = frappe.db.get_value(
            "Counterparty Price Type", self.counterparty_price_type, ["counterparty", "title"]
        ) or (None, self.counterparty_price_type)
        if owner != self.counterparty:
            frappe.throw(f"Вид цін „{title}“ не належить контрагенту „{name}“")

    def check_tables(self):
        """Only the table of the operation kind may be filled."""
        active = self.operation_kind
        for kind, table in TABLES.items():
            if kind != active and self.get(table):
                frappe.throw(
                    f"Для виду операції „{KIND_TITLES[active]}“ має бути заповнена ТЧ „{TABLE_TITLES[active]}“, "
                    f"а ТЧ „{TABLE_TITLES[kind]}“ має бути порожньою"
                )

    def check_rows(self):
        kind = self.operation_kind
        first = {}
        for no, row in enumerate(self.active_rows(), start=1):
            if kind == "own_prices" and row.get("price_type"):
                dynamic, disabled, title = frappe.db.get_value(
                    "Price Type", row.price_type, ["is_dynamic", "disabled", "title"]
                ) or (0, 0, row.price_type)
                if dynamic:
                    frappe.throw(
                        f"Вид цін „{title}“ розраховується автоматично; встановити для нього ціну неможливо (рядок {no})"
                    )
                if disabled:
                    frappe.throw(f"Вид цін „{title}“ (рядок {no}) позначено на видалення")
            if row.get("item"):
                self.check_item_row(row, no)
            if row.get("price") is not None and _d(row.price) < 0:
                frappe.throw(f"Ціна не може бути від'ємною (рядок {no})")
            key = (row.get("price_type") if kind == "own_prices" else None, row.get("item"), row.get("item_variant"))
            if row.get("item") and key in first:
                frappe.throw(f"Рядки {first[key]} і {no} задають ціну для того самого вибору")
            first.setdefault(key, no)

    def check_item_row(self, row, no):
        fields = ["item_name", "is_group", "disabled", "stock_uom", "category"]
        item = frappe.db.get_value("Item", row.item, fields, as_dict=True)
        if not item:
            return
        if item.is_group:
            frappe.throw(f"Не можна вибрати групу „{item.item_name}“ (рядок {no})")
        if item.disabled:
            frappe.throw(f"Номенклатуру „{item.item_name}“ (рядок {no}) позначено на видалення")
        if row.get("item_variant"):
            fields = ["item", "item_category", "variant_name", "disabled"]
            values = frappe.db.get_value("Item Variant", row.item_variant, fields, as_dict=True)
            if values:
                if values["item"]:
                    fits = values["item"] == row.item
                else:
                    fits = bool(values.item_category) and values.item_category == item.category
                if not fits:
                    frappe.throw(
                        f"Характеристика „{values.variant_name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})"
                    )
                if values.disabled:
                    frappe.throw(f"Характеристику „{values.variant_name}“ (рядок {no}) позначено на видалення")
        if row.get("uom") and row.uom != item.stock_uom:
            if not frappe.db.exists("Item UOM", {"item": row.item, "uom": row.uom}):
                frappe.throw(f"Одиниця „{row.uom}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
        # the factor is rewritten from the reference, whatever the caller sent
        row.conversion_factor = float(unit_factor(row.item, row.uom)) if row.get("uom") else 1

    def check_posting(self):
        title = TABLE_TITLES[self.operation_kind]
        rows = self.active_rows()
        if not rows:
            frappe.throw(f"Не заповнено список „{title}“")
        for no, row in enumerate(rows, start=1):
            if not row.get("item"):
                frappe.throw(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „{title}“")
            if row.get("price") is None:
                frappe.throw(f"Не заповнено колонку „Нова ціна“ у рядку {no} списку „{title}“")
            if not row.get("item_variant") and frappe.db.get_value("Item", row.item, "use_variants"):
                frappe.throw(f"Не заповнено колонку „Характеристика“ у рядку {no} списку „{title}“")
        for no, row in enumerate(rows, start=1):
            if not _d(row.price):
                frappe.msgprint(f"У рядку {no} ціна дорівнює нулю", indicator="orange")

    def warn_later_records(self):
        """А3: a later record of the same key is not an error, only a warning with the list of the keys."""
        register, type_field = REGISTERS[self.operation_kind]
        at = moment(self.posting_date, self.get("posting_time"))
        later = []
        for no, row in enumerate(self.active_rows(), start=1):
            price_type = row.get("price_type") if self.operation_kind == "own_prices" else self.counterparty_price_type
            filters = {
                type_field: price_type,
                "item": row.item,
                "item_variant": row.get("item_variant") or ["is", "not set"],
                "period": [">", at],
            }
            if self.name:
                filters["registrar"] = ["!=", self.name]
            if frappe.db.exists(register, filters):
                name = frappe.db.get_value("Item", row.item, "item_name") or row.item
                variant = row.get("item_variant")
                later.append(f"{no}. {name}" + (f" ({variant})" if variant else ""))
        if later:
            frappe.msgprint(
                "Для позицій є записи цін пізніше за момент документа; нові ціни не будуть чинними після цього "
                "пізнішого запису:<br>" + "<br>".join(later),
                indicator="orange",
            )

    def refresh_old_prices(self):
        """old_price is always calculated on the server (А1), whatever the caller sent.

        Editing a posted document (repost) does not update it: the value saved in the row stays («Рухи по регістрах»).
        """
        before = self.get_doc_before_save()
        if before is not None and before.docstatus == 1:
            return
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

    def _collect_movements(self):
        """Every row is written, also a zero or an unchanged price: the history records the confirmation of the price.

        The base filter of zero resource rows is not used: the unit resource is a link, not a number.
        """
        return self.make_movements()

    def make_movements(self, movements=None):
        """Один запис на рядок ТЧ виду операції; period = posting_date + posting_time; тільки відповідний регістр."""
        at = moment(self.posting_date, self.get("posting_time"))
        rows = []
        for row in self.active_rows():
            values = {
                "period": at,
                "item": row.item,
                "item_variant": row.get("item_variant"),
                "price": row.price,
                "uom": row.get("uom"),
                "conversion_factor": row.get("conversion_factor") or 1,
            }
            if self.operation_kind == "own_prices":
                values["price_type"] = row.price_type
            else:
                values.update(
                    counterparty=self.counterparty,
                    counterparty_price_type=self.counterparty_price_type,
                    supplier_sku=row.get("supplier_sku"),
                )
            rows.append(values)
        register = REGISTERS[self.operation_kind][0]
        return {name: (rows if name == register else []) for name in MOVEMENT_REGISTERS}
