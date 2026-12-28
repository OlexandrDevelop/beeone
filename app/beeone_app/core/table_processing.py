# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Обробка табличної частини» (T-2936, like 1С): actions over a copy of the rows of a goods/services table.

Source of truth: docs/платформа-обробка-табличної-частини.md.
The window of the form (public/js/beeone_table_processing.js) keeps a copy of the rows; every action is one call of
`process`, that returns the changed copy. The amounts and VAT of a row are NOT counted here: after the price, the
discount, the VAT rate, the unit or the amount is changed, the same «При зміні» handlers run that the form runs
(`core.forms.registry`, e.g. `inventory.price` -> `pricing.recalc_row`), then the totals handlers of the document.
Only the arithmetic that has no handler (the distribution of a sum, the change of a price in percent, the rounding, the
order) is here, as pure functions over Decimal rows.
"""

import json
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.core import forms

CENT = Decimal("0.01")
ACTIONS = (
    "add_from_document", "edit_row", "change_percent", "price_type", "distribute_amount", "distribute_qty", "round_price",
    "vat_rate", "discount", "fill_places_uom", "delete_checked", "order_rows", "apply",
)
EDIT_FIELDS = ("qty", "price", "discount_percent", "vat_rate", "uom")  # the cells of the window that can be typed in
ORDER_KEYS = ("item_name", "item", "qty", "price", "amount")
ROW_SKIP = ("name", "parent", "parenttype", "parentfield", "doctype", "idx", "owner", "creation", "modified", "modified_by",
            "docstatus", "__islocal", "__unsaved")


def dec(value) -> Decimal:
    return Decimal(str(value or 0))


def round2(value) -> Decimal:
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- pure functions (no database)


def distribute(weights, total) -> list:
    """Split `total` between the rows in proportion to `weights` in cents; the last row with a weight takes the
    rounding remainder, so the parts always add up to `total`. Equal parts if all the weights are zero."""
    total = round2(total)
    weights = [dec(w) for w in weights]
    if not weights:
        return []
    if sum(weights) == 0:
        weights = [Decimal(1)] * len(weights)
    whole = sum(weights)
    parts = [round2(total * w / whole) for w in weights]
    last = max(i for i, w in enumerate(weights) if w)
    parts[last] += total - sum(parts)
    return parts


def distribute_by_amount(amounts, total) -> list:
    """The new amounts of the rows: `total` in proportion to the current amounts."""
    return distribute(amounts, total)


def distribute_by_qty(qtys, total) -> list:
    """The new amounts of the rows: `total` in proportion to the quantities."""
    return distribute(qtys, total)


def change_price_percent(price, percent) -> Decimal:
    """The price changed by `percent` (+10 raises it by a tenth, -5 lowers it), rounded to cents."""
    return round2(dec(price) * (100 + dec(percent)) / 100)


def round_price_to(price, step) -> Decimal:
    """The price rounded half-up to the `step` (0.05, 1, 10 ...)."""
    step = dec(step)
    if step <= 0:
        frappe.throw(_("Крок округлення має бути більшим за нуль"))
    return (dec(price) / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step


def order_rows(rows, key="item_name", descending=False, titles=None) -> list:
    """The rows ordered by a key; the order of equal rows is kept (stable), the text ignores the case.
    `titles` — the names of the items (`item` -> name) for the key `item_name`."""
    if key not in ORDER_KEYS:
        frappe.throw(_("Невідомий ключ упорядкування: {0}").format(key))

    def sort_key(row):
        value = (titles or {}).get(row.get("item"), row.get("item")) if key == "item_name" else row.get(key)
        return (str(value or "").casefold(),) if key in ("item_name", "item") else (dec(value),)

    return sorted(rows, key=sort_key, reverse=bool(descending))


# ---------------------------------------------------------------- the document and the handlers


def _json(value, default):
    if value in (None, ""):
        return default
    return json.loads(value) if isinstance(value, str) else value


def table_meta(doctype, table):
    df = frappe.get_meta(doctype).get_field(table)
    if not df or df.fieldtype != "Table":
        frappe.throw(_("{0} не є табличною частиною {1}").format(table, doctype))
    return frappe.get_meta(df.options)


def has_goods_columns(child_meta) -> bool:
    """A table of goods or services: an item, a quantity and a price."""
    return all(child_meta.has_field(f) for f in ("item", "qty", "price"))


def tables_of(doctype) -> list:
    """The tables of the DocType that the window can process."""
    return [df.fieldname for df in frappe.get_meta(doctype).get("fields", {"fieldtype": "Table"})
            if has_goods_columns(frappe.get_meta(df.options))]


def _run(doc, table, row, field):
    """The «При зміні» of `field` of the row, as the form runs it (handlers of `table.field`)."""
    for handler in forms.registry.get_on_change(doc.doctype, f"{table}.{field}"):
        handler(doc, row=row)


def _recalc_row(doc, table, row, field):
    _run(doc, table, row, field)


def _totals(doc):
    forms.recalculate_totals(doc)


def _renumber(doc, table):
    for idx, row in enumerate(doc.get(table) or [], start=1):
        row.idx = idx


def _build(doctype, table, doc, rows):
    data = dict(_json(doc, {}))
    data["doctype"] = doctype
    data[table] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    built = frappe.get_doc(data)
    built.flags.in_field_change = True
    return built


def _targets(rows, selected):
    """The rows an action works on: the checked ones, all of them when nothing is checked."""
    chosen = set(int(i) for i in selected or [])
    return [r for i, r in enumerate(rows) if not chosen or i in chosen]


def _column(child_meta, field):
    if not child_meta.has_field(field):
        frappe.throw(_("У цій таблиці немає колонки «{0}»").format(field))


def source_table(source_doctype, table):
    """The table of the source that the rows of `table` come from: the one with the same name (goods -> goods,
    services -> services); a source with a single table of goods or services gives that one."""
    tables = tables_of(source_doctype)
    if table in tables:
        return table
    return tables[0] if len(tables) == 1 else None


def source_doctypes(table):
    """The kinds of documents «Додати з документа» can take rows from: the documents that have a table of goods or
    services that matches `table`, with the name of the field of the counterparty (for the filter), if there is one."""
    out = []
    for name in frappe.get_all("DocType", filters={"istable": 0, "issingle": 0, "is_submittable": 1}, pluck="name"):
        try:
            if not frappe.has_permission(name, "read") or not source_table(name, table):
                continue
        except Exception:
            continue
        out.append({"name": name, "label": _(name), "counterparty": "counterparty" if frappe.get_meta(name).has_field("counterparty") else ""})
    return sorted(out, key=lambda d: d["label"])


def _edit_row(doc, table, rows, params, child_meta):
    """One cell typed in the window: the field of the row is set, the same «При зміні» handlers recount the row."""
    field = params.get("field")
    if field not in EDIT_FIELDS or not child_meta.has_field(field):
        frappe.throw(_("Колонку «{0}» не можна редагувати").format(field))
    index = int(params.get("index", -1))
    if not 0 <= index < len(rows):
        frappe.throw(_("Немає рядка {0}").format(index + 1))
    row, value = rows[index], params.get("value")
    if field in ("qty", "price", "discount_percent"):
        value = float(dec(value))
        if value < 0 or (field == "discount_percent" and value > 100):
            frappe.throw(_("Значення «{0}» поза допустимими межами").format(child_meta.get_label(field)))
    elif field == "vat_rate" and not (value and frappe.db.exists("VAT Rate", value)):
        frappe.throw(_("Вкажіть ставку ПДВ"))
    setattr(row, field, value)
    _recalc_row(doc, table, row, field)


def _add_from_document(doc, table, params, child_meta):
    source_doctype, source_name = params.get("source_doctype") or doc.doctype, params.get("source_name")
    if not source_name:
        frappe.throw(_("Вкажіть документ, з якого додати рядки"))
    if not frappe.has_permission(source_doctype, "read", source_name):
        frappe.throw(_("Немає права читати {0}").format(source_name), frappe.PermissionError)
    source = frappe.get_doc(source_doctype, source_name)
    src_table = source_table(source_doctype, table)
    if not src_table:
        frappe.throw(_("У документі {0} немає таблиці, що відповідає таблиці {1}").format(source_name, table))
    keep = [f.fieldname for f in child_meta.fields if f.fieldtype not in ("Table", "Section Break", "Column Break")
            and f.fieldname not in ROW_SKIP]
    added = []
    for src in source.get(src_table) or []:
        values = {f: src.get(f) for f in keep if src.get(f) is not None and src.meta.has_field(f)}
        row = doc.append(table, values)
        if not dec(row.get("price")):  # no price in the source: the price of the current document (the «item» handler)
            _run(doc, table, row, "item")
        _recalc_row(doc, table, row, "price")
        added.append(row)
    return len(added), []


def _price_type(doc, table, rows, params):
    from beeone_app.inventory import picker

    price_type = params.get("price_type")
    if not price_type:
        frappe.throw(_("Вкажіть вид цін"))
    when = str(doc.get("posting_date") or frappe.utils.today())[:10]
    missing = []
    for row in rows:
        price = picker.price_of(row.item, {"price_type": price_type, "date": when}, row.get("item_variant"),
                                row.get("conversion_factor") or 1.0)
        if price is None:
            missing.append(row.item)
            continue
        row.price = float(round2(price))
        _recalc_row(doc, table, row, "price")
    return [_("Не встановлено ціну виду «{0}» для: {1}").format(price_type, ", ".join(missing))] if missing else []


def _distribute(doc, table, rows, params, by):
    total = params.get("amount")
    if total in (None, ""):
        frappe.throw(_("Вкажіть суму для розподілу"))
    weights = [r.get("amount") for r in rows] if by == "amount" else [r.get("qty") for r in rows]
    parts = distribute(weights, total)
    for row, part in zip(rows, parts):
        row.amount = float(part)
        _recalc_row(doc, table, row, "amount")


def _fill_places_uom(doc, table, rows, params, child_meta):
    """The packaging unit of the item («місце») in the unit column; the price follows the unit (the «uom» handler)."""
    skipped = []
    for row in rows:
        filters = {"item": row.item, "disabled": 0}
        if params.get("uom"):
            filters["uom"] = params["uom"]
        packaging = frappe.db.get_value("Item UOM", filters, ["name", "uom", "conversion_factor"], as_dict=True, order_by="creation")
        if not packaging:
            skipped.append(row.item)
            continue
        if child_meta.has_field("uom_doctype"):
            row.uom_doctype = "Item UOM"
            row.uom = packaging.name
        else:
            row.uom = packaging.uom
        _recalc_row(doc, table, row, "uom")  # the handler scales the price by the old factor of the row
        row.conversion_factor = packaging.conversion_factor or 1
    return [_("Немає упаковки для: {0}").format(", ".join(skipped))] if skipped else []


def run_action(doc, table, action, rows, selected, params, child_meta) -> list:
    """Apply `action` to the rows of `doc.<table>`; returns the warnings. `rows` are the Document rows of the table."""
    params = params or {}
    targets = _targets(rows, selected)
    warnings = []
    if action == "add_from_document":
        _, warnings = _add_from_document(doc, table, params, child_meta)
    elif action == "edit_row":
        _edit_row(doc, table, rows, params, child_meta)
    elif action == "change_percent":
        percent = params.get("percent")
        if percent in (None, ""):
            frappe.throw(_("Вкажіть відсоток"))
        for row in targets:
            row.price = float(change_price_percent(row.get("price"), percent))
            _recalc_row(doc, table, row, "price")
    elif action == "price_type":
        warnings = _price_type(doc, table, targets, params)
    elif action in ("distribute_amount", "distribute_qty"):
        _distribute(doc, table, targets, params, "amount" if action == "distribute_amount" else "qty")
    elif action == "round_price":
        for row in targets:
            row.price = float(round_price_to(row.get("price"), params.get("step")))
            _recalc_row(doc, table, row, "price")
    elif action == "vat_rate":
        if not params.get("vat_rate") or not frappe.db.exists("VAT Rate", params["vat_rate"]):
            frappe.throw(_("Вкажіть ставку ПДВ"))
        for row in targets:
            row.vat_rate = params["vat_rate"]
            _recalc_row(doc, table, row, "vat_rate")
    elif action == "discount":
        _column(child_meta, "discount_percent")
        percent = dec(params.get("percent"))
        if not 0 <= percent <= 100:
            frappe.throw(_("Знижка має бути від 0 до 100 %"))
        for row in targets:
            row.discount_percent = float(percent)
            _recalc_row(doc, table, row, "discount_percent")
    elif action == "fill_places_uom":
        _column(child_meta, "uom")
        warnings = _fill_places_uom(doc, table, targets, params, child_meta)
    elif action == "delete_checked":
        if not selected:
            frappe.throw(_("Відмітьте рядки, які треба видалити"))
        kept = [r for r in rows if r not in targets]
        doc.set(table, kept)
    elif action == "order_rows":
        titles = dict(frappe.get_all("Item", filters={"name": ["in", [r.item for r in rows if r.item]]},
                                     fields=["name", "item_name"], as_list=True))
        doc.set(table, order_rows(rows, params.get("key") or "item_name", params.get("descending"), titles))
    elif action != "apply":
        frappe.throw(_("Невідома дія: {0}").format(action))
    return warnings


HEADER_NUMBERS = ("document_amount", "vat_amount", "discount_amount")


@frappe.whitelist()
def process(doctype, table, action, doc=None, rows=None, selected=None, params=None, only_checked=0):
    """One action of the window over the copy `rows` of the table; returns the changed rows and the totals of the document.

    `selected` — the indexes of the checked rows. `apply` (the OK of the window) does no action: with `only_checked`
    it drops the unchecked rows and counts the totals of what stays.
    """
    if action not in ACTIONS:
        frappe.throw(_("Невідома дія: {0}").format(action))
    if not frappe.has_permission(doctype, "write") and not frappe.has_permission(doctype, "create"):
        frappe.throw(_("Немає права змінювати {0}").format(doctype), frappe.PermissionError)
    child_meta = table_meta(doctype, table)
    if not has_goods_columns(child_meta):
        frappe.throw(_("Обробка не застосовується до таблиці {0}").format(table))
    selected = [int(i) for i in _json(selected, [])]
    document = _build(doctype, table, doc, _json(rows, []))
    if action == "apply" and int(only_checked or 0):
        document.set(table, [r for i, r in enumerate(document.get(table) or []) if i in selected])
        selected = []
    warnings = run_action(document, table, action, list(document.get(table) or []), selected, _json(params, {}), child_meta)
    _renumber(document, table)
    _totals(document)
    frappe.clear_messages()
    out = [{k: v for k, v in r.as_dict().items() if k not in ("creation", "modified", "modified_by", "owner")}
           for r in document.get(table) or []]
    titles = dict(frappe.get_all("Item", filters={"name": ["in", [r.get("item") for r in out if r.get("item")]]},
                                 fields=["name", "item_name"], as_list=True))
    for r in out:
        r["_item_title"] = titles.get(r.get("item")) or r.get("item")
    return {"rows": out, "warnings": warnings,
            "totals": {f: document.get(f) for f in HEADER_NUMBERS if document.meta.has_field(f)}}


@frappe.whitelist()
def context(doctype, table):
    """What the window needs: the columns of the table, the VAT rates and the price types."""
    child_meta = table_meta(doctype, table)
    if not has_goods_columns(child_meta):
        return {"supported": False}
    columns = [f for f in ("item", "qty", "uom", "conversion_factor", "price", "discount_percent", "amount", "vat_rate",
                           "vat_amount", "total") if child_meta.has_field(f)]
    return {
        "supported": True,
        "columns": [{"fieldname": f, "label": _(child_meta.get_label(f)), "fieldtype": child_meta.get_field(f).fieldtype,
                     "options": child_meta.get_field(f).options} for f in columns],
        "vat_rates": frappe.get_all("VAT Rate", fields=["name", "vat_name", "rate"], filters={"disabled": 0}, order_by="rate desc") if frappe.db.exists("DocType", "VAT Rate") else [],
        "price_types": frappe.get_all("Price Type", filters={"disabled": 0}, fields=["name", "title"], order_by="title"),
        "order_keys": list(ORDER_KEYS),
        "edit_fields": [f for f in EDIT_FIELDS if child_meta.has_field(f)],
        "source_doctypes": source_doctypes(table),
    }
