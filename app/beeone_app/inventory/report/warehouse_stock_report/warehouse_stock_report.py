# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-082 report structure: Warehouse Stock Report (1C: «Запаси на складах»).

Source of truth: docs/склад/звіт-запаси-на-складах.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping dimensions and the server checks (SKL-082); the
measures, variants, drill-down, layout and self-check are SKL-083. The report shows quantities only, no cost.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from beeone_app.administration.report import registrar_level
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Warehouse Stock Report"
STORAGE_TYPES = ("warehouse", "retail_store")
DISPLAY_UOM_BASE = "Базова"
DISPLAY_UOM_STORAGE = "Одиниця зберігання"
DISPLAY_UOM_VALUES = (DISPLAY_UOM_BASE, DISPLAY_UOM_STORAGE)

# Grouping dimensions (docs "Групування"): the order is the user's.
GROUP_DIMENSIONS = ("organization", "warehouse", "bin", "category", "item", "item_variant", "batch", "registrar")
DEFAULT_GROUPING = ("warehouse", "bin", "item", "item_variant", "batch")
SORT_ORDER = ("warehouse", "bin", "item")

MESSAGE_DATE_REQUIRED = "Вкажіть дату звіту"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_BATCH = "Партія доступна, лише якщо вибрано одну номенклатуру"
MESSAGE_DISPLAY_UOM = "Невірне значення «Одиниця показу»"
MESSAGE_GROUPING_DIMENSION = "Групування: недоступний вимір"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [part for part in (p.strip() for p in value.replace("\n", ",").split(",")) if part]
    return list(value)


def _option(name):
    from beeone_app.company.settings import is_enabled

    return is_enabled(name)


def storage_bins_enabled():
    return _option("use_storage_bins")


def order_scheme_enabled():
    return _option("use_order_scheme")


def get_default_filters():
    """Defaults: today, only non-zero rows, base unit; the bins are shown when the option is on."""
    return {
        "date": getdate(today()),
        "show_bins": 1 if storage_bins_enabled() else 0,
        "show_pending": 0,
        "only_nonzero": 1,
        "display_uom": DISPLAY_UOM_BASE,
    }


@on_create(DOCTYPE)
def on_create_warehouse_stock_report(doc):
    for key, value in get_default_filters().items():
        if _get(doc, key) in (None, ""):
            _set(doc, key, value)


def bins_of_warehouses(bins, warehouses):
    """The bins that belong to the selected warehouses; with no warehouse selected all stay."""
    bins, warehouses = _as_list(bins), _as_list(warehouses)
    if not bins or not warehouses:
        return bins
    owned = set(
        frappe.get_all("Storage Bin", filters={"name": ["in", bins], "warehouse": ["in", warehouses]}, pluck="name")
    )
    return [name for name in bins if name in owned]


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """A bin that does not belong to the selected warehouses is cleared."""
    bins = _as_list(_get(doc, "bin"))
    if bins:
        kept = bins_of_warehouses(bins, _get(doc, "warehouse"))
        if kept != bins:
            _set(doc, "bin", kept)


@on_change(DOCTYPE, "item")
def on_change_item(doc, row=None):
    """The batch belongs to a single item: it is cleared otherwise."""
    if len(_as_list(_get(doc, "item"))) != 1:
        _set(doc, "batch", None)


def expand_items(items):
    """Item groups expand to their elements (the whole subtree); elements stay as they are."""
    result = []
    for name in _as_list(items):
        if frappe.db.get_value("Item", name, "is_group"):
            lft, rgt = frappe.db.get_value("Item", name, ["lft", "rgt"])
            result.extend(
                frappe.get_all("Item", filters={"lft": [">", lft], "rgt": ["<", rgt], "is_group": 0}, pluck="name")
            )
        else:
            result.append(name)
    return list(dict.fromkeys(result))


def _user_permitted(doctype):
    """Names of the doctype the session user is restricted to (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(doctype)
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_grouping(grouping):
    """Each level is one of the available dimensions, no repeats; the default order when empty."""
    levels = _as_list(grouping)
    if any(level not in GROUP_DIMENSIONS for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters; returns them with the effective show_bins / show_pending."""
    filters = frappe._dict(filters or {})
    if not filters.get("date"):
        frappe.throw(MESSAGE_DATE_REQUIRED)

    warehouses = _as_list(filters.get("warehouse"))
    if warehouses:
        allowed = _user_permitted("Business Unit")
        if allowed is not None and any(name not in allowed for name in warehouses):
            frappe.throw(MESSAGE_WAREHOUSE)
        types = dict(
            frappe.db.get_all("Business Unit", filters={"name": ["in", warehouses]}, fields=["name", "unit_type"], as_list=True)
        )
        if any(types.get(name) not in STORAGE_TYPES for name in warehouses):
            frappe.throw(MESSAGE_WAREHOUSE)
    elif _user_permitted("Business Unit") is not None:
        # RLS: with no warehouse chosen the report covers the permitted ones only.
        filters.warehouse = _user_permitted("Business Unit")
        warehouses = filters.warehouse

    # The server ignores the bins of other warehouses.
    if filters.get("bin"):
        filters.bin = bins_of_warehouses(filters.bin, warehouses)

    if filters.get("item"):
        filters.item = expand_items(filters.item)
    if filters.get("batch") and len(filters.get("item") or []) != 1:
        frappe.throw(MESSAGE_BATCH)

    filters.display_uom = filters.get("display_uom") or DISPLAY_UOM_BASE
    if filters.display_uom not in DISPLAY_UOM_VALUES:
        frappe.throw(MESSAGE_DISPLAY_UOM)

    # Without the options the bins are not shown (sums by warehouse) and no pending columns.
    show_bins = filters.get("show_bins")
    filters.show_bins = 1 if (storage_bins_enabled() and (1 if show_bins is None else show_bins)) else 0
    filters.show_pending = 1 if filters.get("show_pending") and order_scheme_enabled() else 0
    if not filters.show_bins:
        filters.bin = []
    filters.only_nonzero = 1 if filters.get("only_nonzero", 1) else 0
    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


# ---- SKL-083: measures, variants, drill-down, layout, self-check ----

PRECISION = 3
BIN_REGISTER = "Stock In Warehouses"
RECEIVE_REGISTER = "Stock To Receive"
SHIP_REGISTER = "Stock To Ship"
NO_VALUE = "—"
NO_BASIS = "Без документа-підстави"

# Report variants (docs "Варіанти звіту"): name → grouping, whether the parameter «Показувати очікуване» is needed.
VARIANTS = {
    "За складами": {"grouping": ("warehouse", "item"), "needs_pending": 0},
    "За комірками": {"grouping": ("warehouse", "bin", "item"), "needs_pending": 0},
    "Де лежить товар": {"grouping": ("item", "warehouse", "bin"), "needs_pending": 0},
    "Очікуване": {"grouping": ("warehouse", "basis_document"), "needs_pending": 1},
}
DEFAULT_VARIANT = "За комірками"
LEAF_DIMENSIONS = (
    "organization", "warehouse", "bin", "category", "item", "item_variant", "batch", "basis_document", "registrar",
)
MEASURES = ("qty", "pending_receipt", "pending_issue")

MESSAGE_VARIANT = "Невідомий варіант звіту"
MESSAGE_VARIANT_PENDING = "Варіант «Очікуване» доступний при «Показувати очікуване» та ордерній схемі"
MESSAGE_SELF_BINS = "Склад {0}: Σ залишків за комірками ({1}) не дорівнює залишку регістру «Запаси на складах» ({2})"
MESSAGE_SELF_BALANCE = "Позиція {0}: Σ залишків за складами ({1}) не дорівнює кінцевому залишку у звіті «Залишки запасів» ({2})"


def get_variants():
    return [
        {"name": name, "grouping": list(v["grouping"]), "needs_pending": v["needs_pending"]}
        for name, v in VARIANTS.items()
    ]


@frappe.whitelist()
def get_variant_list():
    return get_variants()


def apply_variant(filters):
    """A chosen variant sets the grouping; «Очікуване» is not available without `show_pending`."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(MESSAGE_VARIANT)
    spec = VARIANTS[variant]
    if spec["needs_pending"] and not filters.show_pending:
        frappe.throw(MESSAGE_VARIANT_PENDING)
    filters.grouping = list(spec["grouping"])
    return filters


def _grouping(filters):
    """The effective levels: the bin level only with `show_bins`, the basis level only with `show_pending`."""
    levels = [d for d in filters.grouping if (filters.show_bins or d != "bin") and (filters.show_pending or d != "basis_document")]
    return levels or ["warehouse"]


def get_columns(filters=None):
    filters = frappe._dict(filters or {})

    def number(fieldname, label):
        return {"fieldname": fieldname, "label": _(label), "fieldtype": "Float", "precision": PRECISION, "width": 120}

    columns = [
        {"fieldname": "group", "label": _("Group"), "fieldtype": "Data", "width": 260},
        number("qty", "Balance"),
    ]
    if filters.get("show_pending"):
        columns += [number("pending_receipt", "To Receive"), number("pending_issue", "To Ship")]
    columns.append(number("expected_qty", "Expected Balance"))
    columns.append({"fieldname": "uom", "label": _("Unit"), "fieldtype": "Data", "width": 100})
    return columns


def _scope(filters, register, alias, values, with_bin):
    """WHERE over a register: date, parameters and the row rights of the user."""
    from frappe.beeone.registers.rights import query_conditions

    values["date"] = getdate(filters.date)
    conditions = [f"{alias}.`posting_date` <= %(date)s"]
    keys = ["organization", "warehouse", "item"] + (["bin"] if with_bin else [])
    for key in keys:
        selected = _as_list(filters.get(key))
        if selected:
            values[key] = tuple(selected)
            conditions.append(f"{alias}.`{key}` in %({key})s")
    if filters.get("batch"):
        values["batch"] = filters.batch
        conditions.append(f"{alias}.`batch` = %(batch)s")
    if filters.get("category"):
        values["category"] = filters.category
        conditions.append("i.`category` = %(category)s")
    rights = query_conditions(register)
    if rights:
        conditions.append(rights.replace(f"`tab{register}`.", f"{alias}."))
    return " and ".join(conditions)


def _by_registrar(filters):
    """«Документ-реєстратор» among the levels: the balance on the date by the documents whose movements made it
    (registrar_level; the report has no period, so there is no row «Залишок на початок»)."""
    return registrar_level.KEY in (filters.get("grouping") or [])


def _balance_rows(filters, register, bin_level, with_basis):
    """The balances on the date by the platform (the totals tables of the register, as 1C; its row level rights),
    in the shape of the SQL below; None when the user may not read the register (the SQL keeps its old rights)."""
    from frappe.beeone.registers import query as register_query

    if not frappe.has_permission(register, "read"):
        return None
    keys = ["organization", "warehouse", "item"] + (["bin"] if bin_level else [])
    flt_ = {key: _as_list(filters.get(key)) for key in keys if _as_list(filters.get(key))}
    if filters.get("batch"):
        flt_["batch"] = filters.batch
    group_by = ["organization", "warehouse"] + (["bin"] if bin_level else []) + (
        ["basis_document_type", "basis_document"] if with_basis else []) + ["item", "item_variant", "batch"]
    rows = register_query.balance(register, at=getdate(filters.date), filters=flt_, group_by=group_by, resources=["qty"])
    items = {
        i.name: i
        for i in frappe.get_all(
            "Item", filters={"name": ["in", list({r["item"] for r in rows if r.get("item")}) or [""]]},
            fields=["name", "category", "item_name"], limit_page_length=0,
        )
    }
    out = []
    for r in rows:
        item = items.get(r.get("item"))
        if filters.get("category") and (not item or item.category != filters.category):
            continue
        row = frappe._dict(r)
        row.bin = r.get("bin") if bin_level else None
        row.category = item.category if item else None
        row.item_name = item.item_name if item else None
        out.append(row)
    return out


def _query(filters, register, bin_level, with_basis=False):
    if not _by_registrar(filters):
        rows = _balance_rows(filters, register, bin_level, with_basis)
        if rows is not None:
            return rows
    values = {"receipt": "receipt"}
    where = _scope(filters, register, "s", values, bin_level)
    bin_field = "s.`bin`" if bin_level else "null"
    basis = ", s.`basis_document_type`, s.`basis_document`" if with_basis else ""  # only the registers of the pending receipt / issue have them
    bin_group = f"{bin_field}, " if bin_level else ""  # a constant is not allowed in GROUP BY
    registrar_select = registrar_group = ""
    if _by_registrar(filters):
        key = f"concat(s.`registrar_type`, '{registrar_level.SEP}', s.`registrar`)"
        registrar_select = (f", {key} as `{registrar_level.KEY}`, min(s.`posting_date`) as `_reg_date`, "
                            "min(s.`posting_time`) as `_reg_time`")
        registrar_group = f", {key}"
    sql = f"""
        select s.`organization`, s.`warehouse`, {bin_field} as bin, s.`item`, s.`item_variant`, s.`batch`,
            i.`category` as category, i.`item_name` as item_name{basis},
            coalesce(sum(s.`qty`), 0) as qty{registrar_select}
        from `tab{register}` s left join `tabItem` i on i.`name` = s.`item`
        where {where}
        group by s.`organization`, s.`warehouse`, {bin_group}s.`item`, s.`item_variant`, s.`batch`, i.`category`, i.`item_name`{basis}{registrar_group}
    """
    return frappe.db.sql(sql, values, as_dict=True)


def _storage_units(items):
    """Base units in one storage unit and its name (the first enabled «Одиниця виміру» of the item)."""
    units = {}
    if not items:
        return units
    for row in frappe.get_all(
        "Item UOM",
        filters={"item": ["in", list(items)], "disabled": 0},
        fields=["item", "conversion_factor", "uom_name", "uom"],
        order_by="creation asc, name asc",
        limit_page_length=0,
    ):
        if row.item not in units and row.conversion_factor:
            units[row.item] = (float(row.conversion_factor), row.uom_name or row.uom)
    return units


def _clock(value):
    """A posting time as "HH:MM:SS" (a TIME column comes as a timedelta, "9:05:00" would sort after "10:00:00")."""
    if value is None or value == "":
        return value
    seconds = int(value.total_seconds()) if hasattr(value, "total_seconds") else None
    if seconds is None:
        return str(value).zfill(8)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def build_records(filters):
    """Leaf records: warehouse / bin / item / variant / batch (stock) and warehouse / basis document (pending)."""
    records = {}

    def record(row, basis_type=None, basis=None):
        registrar = row.get(registrar_level.KEY) or ""
        key = (row.organization, row.warehouse, row.get("bin"), row.item, row.item_variant, row.batch, basis_type, basis,
               registrar)
        if key not in records:
            records[key] = {
                "organization": row.organization, "warehouse": row.warehouse, "bin": row.get("bin"),
                "category": row.category, "item": row.item, "item_name": row.item_name,
                "item_variant": row.item_variant, "batch": row.batch,
                "basis_document_type": basis_type, "basis_document": basis,
                "qty": 0.0, "pending_receipt": 0.0, "pending_issue": 0.0,
                registrar_level.KEY: registrar, "_reg_date": row.get("_reg_date"), "_reg_time": _clock(row.get("_reg_time")),
            }
        return records[key]

    for row in _query(filters, BIN_REGISTER, bool(filters.show_bins)):
        record(row)["qty"] += flt(row.qty)
    if filters.show_pending:
        for register, measure in ((RECEIVE_REGISTER, "pending_receipt"), (SHIP_REGISTER, "pending_issue")):
            for row in _query(filters, register, False, with_basis=True):
                record(row, row.basis_document_type, row.basis_document)[measure] += flt(row.qty)

    units = _storage_units({r["item"] for r in records.values()}) if filters.display_uom == DISPLAY_UOM_STORAGE else {}
    # by the documents a position is shown or hidden by its whole balance, as without them (the key without the registrar)
    positions = {}
    for key, rec in records.items():
        totals = positions.setdefault(key[:-1], dict.fromkeys(MEASURES, 0.0))
        for name in MEASURES:
            totals[name] += rec[name]
    result = []
    stock_uoms = dict(
        frappe.get_all(
            "Item", filters={"name": ["in", list({r["item"] for r in records.values()}) or [""]]},
            fields=["name", "stock_uom"], as_list=True, limit_page_length=0,
        )
    )  # one query, not one per row
    for key, rec in records.items():
        factor, uom = units.get(rec["item"], (1.0, None))
        if filters.display_uom != DISPLAY_UOM_STORAGE or not uom:
            factor, uom = 1.0, stock_uoms.get(rec["item"])
        for name in MEASURES:
            rec[name] = flt(rec[name] / factor, PRECISION)
        rec["uom"] = uom
        empty = not any(flt(positions[key[:-1]][name] / factor, PRECISION) for name in MEASURES)
        # a bin with a zero balance is never shown; other zero rows go with «Тільки з залишком»
        if empty and (rec["bin"] or filters.only_nonzero):
            continue
        if rec[registrar_level.KEY] and not any(rec[name] for name in MEASURES):
            continue  # a document whose movements of the position cancel out
        result.append(rec)
    return result


def _basis_label(rec):
    if not rec.get("basis_document"):
        return _(NO_BASIS)
    return f"{_(rec['basis_document_type'])} {rec['basis_document']}"


def _sort_key(dimension, names):
    def key(rec):
        value = rec.get(dimension)
        if dimension == "basis_document":
            return (value is None, str(rec.get("basis_document_type") or ""), str(value or ""))
        if dimension == registrar_level.KEY:
            return registrar_level.moment([rec])
        return (value is None, (names.get((dimension, value)) or str(value or "")).lower())

    return key


def _display_names(records, levels):
    names = {}
    if registrar_level.KEY in levels:
        found = registrar_level.titles({r.get(registrar_level.KEY) or "" for r in records})
        names.update({(registrar_level.KEY, k): v for k, v in found.items()})
    for dimension, doctype in (("item", "Item"), ("warehouse", "Business Unit"), ("organization", "Organization"),
                               ("category", "Item Category"), ("bin", "Storage Bin")):
        if dimension not in levels:
            continue
        values = {r[dimension] for r in records if r.get(dimension)}
        if not values:
            continue
        title = frappe.get_meta(doctype).title_field or "name"
        for row in frappe.get_all(doctype, filters={"name": ["in", list(values)]}, fields=["name", title], limit_page_length=0):
            names[(dimension, row.name)] = row.get(title) or row.name
    return names


def _summarise(recs):
    row = {name: flt(sum(r[name] for r in recs), PRECISION) for name in MEASURES}
    row["expected_qty"] = flt(row["qty"] + row["pending_receipt"] - row["pending_issue"], PRECISION)
    uoms = {r["uom"] for r in recs}
    row["uom"] = uoms.pop() if len(uoms) == 1 else None
    row["tone"] = "tone-danger" if row["qty"] < 0 else None
    return row


def build_rows(filters, records):
    """The tree of groups by the effective grouping: a group row carries the sums of its children."""
    levels = _grouping(filters)
    names = _display_names(records, levels)
    rows = []

    def label(dimension, rec):
        if dimension == "basis_document":
            return _basis_label(rec)
        value = rec.get(dimension)
        return names.get((dimension, value)) or value or NO_VALUE

    def walk(recs, depth, path):
        dimension = levels[depth]
        groups = {}
        for rec in sorted(recs, key=_sort_key(dimension, names)):
            groups.setdefault(rec.get(dimension), []).append(rec)
        for members in groups.values():
            row = _summarise(members)
            row.update({"group": label(dimension, members[0]), "indent": depth, "has_value": 1})
            current = {**path, dimension: members[0].get(dimension)}
            if dimension == "basis_document":
                current["basis_document_type"] = members[0].get("basis_document_type")
            if dimension == registrar_level.KEY:
                row["bo_document"] = registrar_level.document(members[0].get(dimension), row["group"])
            row.update({f"drill_{k}": v for k, v in current.items() if v and k != registrar_level.KEY})
            row["drill_date"] = str(getdate(filters.date))
            rows.append(row)
            if depth + 1 < len(levels):
                walk(members, depth + 1, current)

    if records:
        walk(records, 0, {})
    return rows


def _report_message(filters):
    """Header of the report: the date, the warehouses and the selections."""
    parts = [_("Date") + f": {getdate(filters.date).strftime('%d.%m.%Y')}"]
    for key, label in (("warehouse", "Warehouse"), ("bin", "Storage Bin"), ("item", "Item")):
        if filters.get(key):
            parts.append(_(label) + ": " + ", ".join(_as_list(filters.get(key))))
    for key, label in (("category", "Item Category"), ("batch", "Batch")):
        if filters.get(key):
            parts.append(_(label) + f": {filters.get(key)}")
    return "; ".join(parts)


# ---- drill-down (docs "Розшифровка") ----

def _drill_conditions(values, **params):
    conditions = ["s.`posting_date` <= %(date)s"]
    values["date"] = getdate(params.get("date") or today())
    for key in ("organization", "warehouse", "bin", "item", "item_variant", "batch"):
        if params.get(key):
            values[key] = params[key]
            conditions.append(f"s.`{key}` = %({key})s")
    return conditions


@frappe.whitelist()
def get_turnovers(warehouse=None, bin=None, item=None, item_variant=None, batch=None, date=None, organization=None):
    """Drill-down of «Залишок»: the movements of the position in the bin with their registrar documents."""
    filters = {"warehouse": warehouse, "bin": bin, "item": item, "item_variant": item_variant, "batch": batch, "organization": organization}
    filters = {k: v for k, v in filters.items() if v}
    if date:
        filters["posting_date"] = ["<=", getdate(date)]
    return frappe.get_list(
        BIN_REGISTER,
        filters=filters,
        fields=["registrar_type", "registrar", "posting_date", "warehouse", "bin", "item", "item_variant", "direction", "qty"],
        order_by="posting_date asc, posting_time asc",
        limit_page_length=0,
    )


@frappe.whitelist()
def get_pending_basis(kind, warehouse=None, item=None, item_variant=None, batch=None, date=None,
                      organization=None, basis_document_type=None, basis_document=None):
    """Drill-down of «До отримання» (kind receipt) / «До відвантаження» (kind issue): the basis documents with
    their open balance; the order created on a basis is `Warehouse Receipt Order` / `Warehouse Issue Order`."""
    register, order = (RECEIVE_REGISTER, "Warehouse Receipt Order") if kind == "receipt" else (SHIP_REGISTER, "Warehouse Issue Order")
    if kind not in ("receipt", "issue"):
        frappe.throw(_(MESSAGE_VARIANT))
    values = {"receipt": "receipt"}
    conditions = _drill_conditions(values, warehouse=warehouse, item=item, item_variant=item_variant, batch=batch,
                                   date=date, organization=organization)
    for key, value in (("basis_document_type", basis_document_type), ("basis_document", basis_document)):
        if value:
            values[key] = value
            conditions.append(f"s.`{key}` = %({key})s")
    rows = frappe.db.sql(
        f"""
        select s.`basis_document_type`, s.`basis_document`, s.`warehouse`,
            coalesce(sum(s.`qty`), 0) as qty
        from `tab{register}` s where {" and ".join(conditions)}
        group by s.`basis_document_type`, s.`basis_document`, s.`warehouse`
        """,
        values,
        as_dict=True,
    )
    return [{**row, "order_doctype": order} for row in rows if flt(row.qty, PRECISION)]


# ---- self-check (docs "Перевірка правильності") ----

def self_check(filters):
    """Violations of the report against the registers; an empty list is a pass."""
    filters = frappe._dict(filters or {})
    if "grouping" not in filters:
        filters = validate_filters(filters)
    base = frappe._dict({**filters, "show_pending": 0, "show_bins": 1 if storage_bins_enabled() else 0,
                         "display_uom": DISPLAY_UOM_BASE, "only_nonzero": 0,
                         "grouping": [d for d in filters.grouping if d != registrar_level.KEY]})
    records = build_records(base)
    violations = []

    # Σ qty by the bins of a warehouse = the balance of the register by the warehouse
    by_warehouse = {}
    for rec in records:
        by_warehouse[rec["warehouse"]] = by_warehouse.get(rec["warehouse"], 0.0) + rec["qty"]
    values = {"receipt": "receipt"}
    where = _scope(base, BIN_REGISTER, "s", values, bool(base.show_bins))
    register = frappe.db.sql(
        f"""select s.`warehouse`, coalesce(sum(s.`qty`), 0) as qty
        from `tab{BIN_REGISTER}` s left join `tabItem` i on i.`name` = s.`item` where {where} group by s.`warehouse`""",
        values, as_dict=True,
    )
    totals = {row.warehouse: flt(row.qty, PRECISION) for row in register}
    for warehouse in sorted(set(by_warehouse) | set(totals)):
        shown, expected = flt(by_warehouse.get(warehouse, 0.0), PRECISION), totals.get(warehouse, 0.0)
        if shown != expected:
            violations.append(_(MESSAGE_SELF_BINS).format(warehouse, shown, expected))

    # Σ qty by the warehouses of an item = the closing balance of the item in «Залишки запасів»
    from beeone_app.inventory.report.stock_balance_report import stock_balance_report

    by_item = {}
    for rec in records:
        by_item[rec["item"]] = by_item.get(rec["item"], 0.0) + rec["qty"]
    balance_filters = {"date_from": getdate(base.date), "date_to": getdate(base.date), "grouping": ["item"],
                       "show_cost": 0, "show_reserve": 0, "only_nonzero": 0}
    for key in ("organization", "warehouse", "item", "category", "batch"):
        if base.get(key):
            balance_filters[key] = base.get(key)
    closing = {}
    for row in stock_balance_report.get_data(stock_balance_report.validate_filters(balance_filters)):
        closing[row["group"]] = flt(row["closing_qty"], PRECISION)
    item_names = {r["item"]: r["item_name"] or r["item"] for r in records}
    for item, qty in sorted(by_item.items()):
        name = item_names.get(item, item)
        if name in closing and flt(qty, PRECISION) != closing[name]:
            violations.append(_(MESSAGE_SELF_BALANCE).format(name, flt(qty, PRECISION), closing[name]))
    return violations


REPORT = "Warehouse Stock Report"
DIMENSION_LABELS = {
    "organization": "Organization",
    "warehouse": "Warehouse",
    "bin": "Bin",
    "category": "Item Category",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Batch",
    "basis_document": "Basis Document",
    "registrar": registrar_level.LABEL,
}


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions (the basis document as in the variant
    «Очікуване»; the default Warehouse → Bin → Item → Variant → Batch) and the resources balance / expected balance
    and to receive / to ship."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[(k, DIMENSION_LABELS[k]) for k in LEAF_DIMENSIONS],
        default=list(DEFAULT_GROUPING),
        resources=[
            ("balance", "Balance", ("qty", "Balance"), ("expected_qty", "Expected Balance")),
            ("pending", "Expected", ("pending_receipt", "To Receive"), ("pending_issue", "To Ship")),
        ],
    )


def execute(filters=None):
    """Columns and rows of the chosen variant; the self-check violations go to the message of the report. The levels
    of the tab «Структура» replace the grouping of the variant unless the filters give a grouping."""
    from beeone_app.administration.report import report_structure

    given = bool(_as_list((filters or {}).get("grouping")))
    filters = validate_filters(filters)
    filters = apply_variant(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    levels = report_structure.chosen_levels(structure, user_settings)
    if levels and not given:
        filters.grouping = levels
    records = build_records(filters)
    rows = build_rows(filters, records)
    # the control relations of the docs («Перевірка правильності») build the report a second time and «Залишки
    # запасів» besides: they run on demand (filter self_check, or site config beeone_report_self_check), not on
    # every opening of the report by every user
    violations = self_check(filters) if (filters.get("self_check") or frappe.conf.get("beeone_report_self_check")) else []
    message = _report_message(filters)
    if violations:
        message += "<br>" + "<br>".join(violations)
    columns, rows = report_structure.stack(get_columns(filters), rows, structure, user_settings)
    return columns, rows, message
