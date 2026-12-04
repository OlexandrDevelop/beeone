# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: behaviour of the «Дата» field and the totals (KOM-191);
the header «Вид операції», «Організація», «Склад» (KOM-192);
the «Запаси» columns №, Номенклатура, Характеристика, Партія, Комірка (KOM-193);
the header «Номер», «Відповідальний», «Автор», «Коментар» (KOM-190);
the «Гроші» columns Тип, Каса, Рахунок, Валюта, Сума, Курс, Кратність (KOM-198);
the «Підзвітні особи» and «Розрахунки з персоналом» columns (KOM-204);
the «Розрахунки з покупцями/постачальниками» columns №, Контрагент, Договір, Тип розрахунків, Документ розрахунків, Замовлення (KOM-200);
the «Серійні номери запасів» columns Рядок запасів, Серійний номер, Комірка (KOM-197).

Source: docs/компанія/введення-початкових-залишків.md (Нумерація і дата; Поведінка полів › Шапка › Дата, Вид операції, Організація, Склад; А2–А4).
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.company.doctype.opening_balance_entry.opening_balance_calc import (
    accounting_amount,
    main_contract,
    rate_on,
    recalc_document_amount,
    recalc_inventory_row,
    reread_rates,
)
from beeone_app.company.doctype.opening_balance_entry.opening_balance_pick import (
    recalc_row,
    renumber,
    unit_of,
)
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Opening Balance Entry"
END_OF_DAY = "23:59:59"


@on_create(DOCTYPE)
def fill_date(doc):
    """The end of the day before accounting_start_date; the current moment when the start date is not set."""
    from beeone_app.company.settings import get_setting

    start = getdate(get_setting("accounting_start_date")) if get_setting("accounting_start_date") else None
    if start and start.year > 1:
        doc.posting_date = add_days(start, -1)
        doc.posting_time = END_OF_DAY
    else:
        now = frappe.utils.now_datetime()
        doc.posting_date = now.date().isoformat()
        doc.posting_time = now.strftime("%H:%M:%S")


@on_change(DOCTYPE, "posting_date")
def on_date_change(doc, row=None):
    reread_rates(doc)
    recalc_document_amount(doc)


@totals(DOCTYPE)
def calc_totals(doc):
    for table in TABLE_LABELS:
        renumber(doc, table)
    recalc_document_amount(doc)


# ---------------------------------------------------------------- number, author, responsible, comment (KOM-190)


def _user_employee():
    return frappe.db.get_value("User", frappe.session.user, "employee") or None


@on_create(DOCTYPE)
def fill_header_person(doc):
    """`owner` is set by Frappe at the first save; the responsible is the employee of the user; the comment is empty."""
    doc.responsible = _user_employee()
    doc.comment = None


@on_copy(DOCTYPE)
def copy_header(doc, source):
    """New number, the current user as the author and the responsible; the comment comes from the original."""
    doc.name = None
    doc.owner = frappe.session.user
    doc.responsible = _user_employee()
    doc.comment = source.get("comment") if hasattr(source, "get") else getattr(source, "comment", None)


@choice(
    DOCTYPE,
    "responsible",
    message="Співробітник «{значення}» звільнений або не належить організації",
)
def responsible_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "state": ["!=", "dismissed"], "deletion_mark": 0}


# ---------------------------------------------------------------- operation kind (KOM-192)

WAREHOUSE_TYPES = ["warehouse", "retail_store"]
WAREHOUSE_KINDS = ("inventory", "commission_out", "commission_in")

# tables visible in each operation kind; the other tables are cleared after confirmation
KIND_TABLES = {
    "inventory": ("inventory", "inventory_serials"),
    "cash": ("cash",),
    "customer_settlements": ("customer_settlements",),
    "supplier_settlements": ("supplier_settlements",),
    "advance_holders": ("advance_holders",),
    "payroll_settlements": ("payroll_settlements",),
    "fixed_assets": ("fixed_assets",),
    "commission_out": ("commission_stock",),
    "commission_in": ("commission_stock",),
}
TABLE_LABELS = {
    "inventory": "Запаси",
    "inventory_serials": "Серійні номери запасів",
    "cash": "Гроші",
    "customer_settlements": "Розрахунки з покупцями",
    "supplier_settlements": "Розрахунки з постачальниками",
    "advance_holders": "Підзвітні особи",
    "payroll_settlements": "Розрахунки з персоналом",
    "fixed_assets": "Майно",
    "commission_stock": "Запаси на комісії",
}


def _rows(doc, table):
    return list(doc.get(table) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


@on_create(DOCTYPE)
def fill_kind(doc):
    """«Запаси», or the kind the list or the wizard was opened from."""
    context = (doc.get("flags") or {}).get("create_context") or {}
    kind = context.get("operation_kind")
    doc.operation_kind = kind if kind in KIND_TABLES else "inventory"


@on_change(DOCTYPE, "operation_kind")
def on_kind_change(doc, row=None):
    visible = KIND_TABLES.get(doc.get("operation_kind"), ())
    hidden = [table for table in TABLE_LABELS if table not in visible and _rows(doc, table)]
    for table in hidden:
        confirm(f"Табличну частину «{TABLE_LABELS[table]}» буде очищено. Продовжити?", key=f"clear_{table}")
    for table in hidden:
        doc.set(table, [])
    if doc.get("operation_kind") not in WAREHOUSE_KINDS:
        doc.business_unit = None
    recalc_document_amount(doc)


# ---------------------------------------------------------------- organization


@on_create(DOCTYPE)
def fill_organization(doc):
    """The user's organization, then default_organization, then the only organization."""
    from beeone_app.company.settings import get_setting, is_enabled, single_value

    if not is_enabled("use_multiple_organizations"):
        # KOM-218: the field is hidden, it holds the only organization of the base
        doc.organization = single_value("organization")
        return
    organization = _user_default("organization") or get_setting("default_organization")
    if not organization:
        found = frappe.get_all("Organization", pluck="name", limit=2, ignore_permissions=True)
        organization = found[0] if len(found) == 1 else None
    doc.organization = organization


def _foreign_organization_rows(doc):
    """(row, column) pairs of cash boxes, bank accounts and contracts of another organization."""
    organization = doc.get("organization")
    found = []
    for row in _rows(doc, "cash"):
        if row.get("cash_box") and frappe.db.get_value("Cash Box", row.cash_box, "organization") != organization:
            found.append((row, "cash_box"))
        if row.get("bank_account"):
            owner = frappe.db.get_value("Bank Account", row.bank_account, ["owner_doctype", "owner"], as_dict=True)
            if owner and owner.owner_doctype == "Organization" and owner.owner != organization:
                found.append((row, "bank_account"))
    for table in ("customer_settlements", "supplier_settlements", "commission_stock"):
        for row in _rows(doc, table):
            if row.get("contract") and (
                frappe.db.get_value("Counterparty Contract", row.contract, "organization") != organization
            ):
                found.append((row, "contract"))
    return found


@on_change(DOCTYPE, "organization")
def on_organization_change(doc, row=None):
    found = _foreign_organization_rows(doc)
    if not found:
        return
    confirm("Рядки з даними іншої організації буде очищено. Продовжити?", key="clear_foreign_organization_rows")
    for found_row, column in found:
        found_row.set(column, None)


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def organization_choice(doc, row=None):
    # deletion_mark has permlevel 1, so it cannot be a filter field for ordinary roles: exclude by name
    marked = frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True)
    return {"name": ["not in", marked]} if marked else {}


# ---------------------------------------------------------------- warehouse


@on_create(DOCTYPE)
def fill_warehouse(doc):
    """The user's warehouse, then default_warehouse, then the only warehouse of the base."""
    from beeone_app.company.settings import get_setting, show_warehouse_field, single_value

    if doc.get("operation_kind") not in WAREHOUSE_KINDS:
        return
    if not show_warehouse_field():
        # KOM-218: the field is hidden, it holds the only warehouse of the base
        doc.business_unit = single_value("warehouse")
        return
    warehouse = _user_default("warehouse") or get_setting("default_warehouse")
    if not warehouse:
        found = frappe.get_all(
            "Business Unit", filters={"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True
        )
        warehouse = found[0] if len(found) == 1 else None
    doc.business_unit = warehouse


@on_change(DOCTYPE, "business_unit")
def on_warehouse_change(doc, row=None):
    warehouse = doc.get("business_unit")
    foreign = [
        bin_row
        for table in ("inventory", "inventory_serials")
        for bin_row in _rows(doc, table)
        if bin_row.get("bin") and frappe.db.get_value("Storage Bin", bin_row.bin, "warehouse") != warehouse
    ]
    if not foreign:
        return
    confirm("Комірки, що не належать новому складу, буде очищено. Продовжити?", key="clear_foreign_bins")
    for bin_row in foreign:
        bin_row.bin = None


@choice(DOCTYPE, "business_unit", message="Структурна одиниця «{значення}» не є складом або роздрібним магазином")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}


# ---------------------------------------------------------------- «Запаси»: item, variant, batch, bin (KOM-193)

STOCK_TABLE = "inventory"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _variant_names(item):
    """Variants owned by the item or by its category."""
    names = frappe.get_all("Item Variant", filters={"item": item}, pluck="name", ignore_permissions=True)
    category = frappe.db.get_value("Item", item, "category")
    if category:
        names += frappe.get_all(
            "Item Variant",
            filters={"item_category": category, "item": ["is", "not set"]},
            pluck="name",
            ignore_permissions=True,
        )
    return names


@on_create(DOCTYPE)
def number_rows_on_create(doc):
    renumber(doc, STOCK_TABLE)


@on_copy(DOCTYPE)
def number_rows_on_copy(doc, source):
    """Columns come from the original; only `idx` is renumbered."""
    for table in TABLE_LABELS:
        renumber(doc, table)


@on_change(DOCTYPE, "inventory.item")
def on_item_change(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    if not item:
        for column in ("item_variant", "batch", "bin", "uom_doctype", "uom"):
            _set(row, column, None)
        for column in ("qty", "price", "amount", "conversion_factor"):
            _set(row, column, 0)
        recalc_document_amount(doc)
        return
    # 1. variant, batch and bin that do not belong to the new item (the bin: to the warehouse of the document)
    if _get(row, "item_variant") and _get(row, "item_variant") not in _variant_names(item):
        _set(row, "item_variant", None)
    if _get(row, "batch") and frappe.db.get_value("Item Batch", _get(row, "batch"), "item") != item:
        _set(row, "batch", None)
    if _get(row, "bin") and frappe.db.get_value("Storage Bin", _get(row, "bin"), "warehouse") != doc.get("business_unit"):
        _set(row, "bin", None)
    # 2. the main unit of the item
    doctype, uom, factor = unit_of(item, None)
    _set(row, "uom_doctype", doctype)
    _set(row, "uom", uom)
    _set(row, "conversion_factor", factor)
    # 3. qty = 1 when it was 0
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    # 4. the cost is not filled in
    _set(row, "price", 0)
    # 5. А1 and А4
    recalc_row(doc, row)


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    # sets are added by their components (picking), so only stock items are offered
    return {"is_group": 0, "disabled": 0, "item_type": "stock"}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    return {"disabled": 0, "name": ["in", _variant_names(item) or [""]]}


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    return {"disabled": 0, "item": item}


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    return {"warehouse": doc.get("business_unit") or "", "deletion_mark": 0}


# ---------------------------------------------------------------- «Запаси»: qty, price, amount, uom, factor (KOM-194)


def _recalc_changed(doc, row, changed):
    if row is None:
        return
    recalc_inventory_row(row, changed)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "inventory.qty")
def on_qty_change(doc, row=None):
    _recalc_changed(doc, row, "qty")


@on_change(DOCTYPE, "inventory.price")
def on_price_change(doc, row=None):
    _recalc_changed(doc, row, "price")


@on_change(DOCTYPE, "inventory.amount")
def on_amount_change(doc, row=None):
    _recalc_changed(doc, row, "amount")


@on_change(DOCTYPE, "inventory.uom")
def on_uom_change(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    if item and _get(row, "uom"):
        doctype, uom, factor = unit_of(item, _get(row, "uom"))
        _set(row, "uom_doctype", doctype)
        _set(row, "uom", uom)
        _set(row, "conversion_factor", factor)
    _recalc_changed(doc, row, "uom")


@on_change(DOCTYPE, "inventory.conversion_factor")
def on_factor_change(doc, row=None):
    """The factor is a service column: it is restored from the unit of the row."""
    if row is None or not _get(row, "item") or not _get(row, "uom"):
        return
    _set(row, "conversion_factor", unit_of(_get(row, "item"), _get(row, "uom"))[2])


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    """The main unit of the item (UOM) or its enabled Item UOM; nothing while the item is empty."""
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    if _get(row, "uom_doctype") == "Item UOM":
        return {"item": item, "disabled": 0}
    return {"name": frappe.db.get_value("Item", item, "stock_uom") or ""}


# ---------------------------------------------------------------- «Гроші»: type, cash box, bank account, currency, rate (KOM-198)

CASH_TABLE = "cash"


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _main_cash_box(doc):
    """The main cash box of the user (KOM-016) when it belongs to the organization of the document."""
    cash_box = _user_default("cash_box")
    if cash_box and frappe.db.get_value("Cash Box", cash_box, "organization") == doc.get("organization"):
        return cash_box
    return None


def _main_bank_account(doc):
    """Organization.main_bank_account when the field exists and is filled; otherwise nothing."""
    organization = doc.get("organization")
    if not organization or not frappe.get_meta("Organization").has_field("main_bank_account"):
        return None
    return frappe.db.get_value("Organization", organization, "main_bank_account") or None


def _cash_rate(doc, row):
    """А3 + А2 for a «Гроші» row; a missing rate is reported and the accounting amount is 0."""
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    found = rate_on(_get(row, "currency"), date)
    if not found:
        _set(row, "exchange_rate", None)
        _set(row, "exchange_multiplicity", None)
        _set(row, "amount_accounting", 0)
        frappe.msgprint(
            frappe._("Не встановлено курс валюти «{0}» на {1}").format(
                _get(row, "currency"), frappe.utils.getdate(date).strftime("%d.%m.%Y")
            ),
            indicator="orange",
        )
        return
    _set(row, "exchange_rate", found[0])
    _set(row, "exchange_multiplicity", found[1])
    _recalc_cash_row(doc, row)


def _recalc_cash_row(doc, row):
    """А2: amount_accounting = round(amount × rate / multiplicity, 2)."""
    if not _get(row, "exchange_rate"):
        _set(row, "amount_accounting", 0)
    else:
        _set(
            row,
            "amount_accounting",
            accounting_amount(_get(row, "amount"), _get(row, "exchange_rate"), _get(row, "exchange_multiplicity")),
        )


def _cash_row_currency(row):
    """Currency of the cash box or the bank account of the row; the accounting currency without both."""
    if _get(row, "cash_type") == "bank" and _get(row, "bank_account"):
        return frappe.db.get_value("Bank Account", _get(row, "bank_account"), "currency")
    if _get(row, "cash_type") != "bank" and _get(row, "cash_box"):
        return frappe.db.get_value("Cash Box", _get(row, "cash_box"), "currency")
    return _accounting_currency()


def _init_cash_row(doc, row):
    """A new «Гроші» row: type «cash», the main cash box, its currency, the rate on the date, amount 0."""
    _set(row, "cash_type", "cash")
    _set(row, "cash_box", _main_cash_box(doc))
    _set(row, "bank_account", None)
    _set(row, "currency", _cash_row_currency(row) or _accounting_currency())
    _set(row, "amount", 0)
    _cash_rate(doc, row)


@on_create(DOCTYPE)
def init_cash_rows(doc):
    """Rows of «Гроші» present at creation (wizard, copy of a template) get the defaults of a new row."""
    for row in _rows(doc, CASH_TABLE):
        if not _get(row, "cash_type"):
            _init_cash_row(doc, row)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "cash.cash_type")
def on_cash_type_change(doc, row=None):
    if row is None:
        return
    if _get(row, "cash_type") == "bank":
        _set(row, "cash_box", None)
        _set(row, "bank_account", _main_bank_account(doc))
    else:
        _set(row, "bank_account", None)
        _set(row, "cash_box", _main_cash_box(doc))
    _set(row, "currency", _cash_row_currency(row))
    _cash_rate(doc, row)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "cash.cash_box")
def on_cash_box_change(doc, row=None):
    if row is None:
        return
    _set(row, "currency", _cash_row_currency(row))
    _cash_rate(doc, row)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "cash.bank_account")
def on_bank_account_change(doc, row=None):
    if row is None:
        return
    _set(row, "currency", _cash_row_currency(row))
    _cash_rate(doc, row)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "cash.currency")
def on_cash_currency_change(doc, row=None):
    if row is None:
        return
    _cash_rate(doc, row)
    recalc_document_amount(doc)


def _on_cash_amount_columns(doc, row=None):
    if row is None:
        return
    _recalc_cash_row(doc, row)
    recalc_document_amount(doc)


for _column in ("amount", "exchange_rate", "exchange_multiplicity"):
    on_change(DOCTYPE, f"cash.{_column}")(_on_cash_amount_columns)


# ---------------------------------------------------------------- «Гроші»: choice restrictions (KOM-199)


@choice(DOCTYPE, "cash.cash_box", message="Каса «{значення}» недоступна для вибору")
def cash_box_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "deletion_mark": 0}


@choice(DOCTYPE, "cash.bank_account", message="Рахунок «{значення}» недоступний для вибору")
def bank_account_choice(doc, row=None):
    organization = doc.get("organization") or ""
    return {"owner_type": "organization", "owner": organization, "deletion_mark": 0}


@choice(DOCTYPE, "cash.currency", message="Валюта визначається касою (рахунком) і не вибирається")
def cash_currency_choice(doc, row=None):
    """Only the currency of the cash box or the bank account of the row; an empty filter is forbidden."""
    currency = _cash_row_currency(row) if row is not None else None
    return {"name": currency or ""}


# ---------------------------------------------------------------- «Підзвітні особи» (KOM-204)

ADVANCE_TABLE = "advance_holders"
PAYROLL_TABLE = "payroll_settlements"
EMPLOYEE_MESSAGE = "Співробітник «{значення}» не належить організації або звільнений"


def _advance_rate(doc, row):
    """А3 + А2 for an «Підзвітні особи» row; a missing rate is reported and the rate columns are cleared."""
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    found = rate_on(_get(row, "currency"), date)
    if not found:
        _set(row, "exchange_rate", None)
        _set(row, "exchange_multiplicity", None)
        _set(row, "amount", 0)
        frappe.msgprint(
            frappe._("Не встановлено курс валюти «{0}» на {1}").format(
                _get(row, "currency"), frappe.utils.getdate(date).strftime("%d.%m.%Y")
            ),
            indicator="orange",
        )
        return
    _set(row, "exchange_rate", found[0])
    _set(row, "exchange_multiplicity", found[1])
    _recalc_advance_row(row)


def _recalc_advance_row(row):
    """А2: amount = round(amount_currency × rate / multiplicity, 2); 0 without a rate."""
    if not _get(row, "exchange_rate"):
        _set(row, "amount", 0)
    else:
        _set(
            row,
            "amount",
            accounting_amount(_get(row, "amount_currency"), _get(row, "exchange_rate"), _get(row, "exchange_multiplicity")),
        )


@on_create(DOCTYPE)
def init_advance_rows(doc):
    """Rows of «Підзвітні особи» present at creation get the defaults of a new row."""
    for row in _rows(doc, ADVANCE_TABLE):
        if not _get(row, "currency"):
            _set(row, "currency", _accounting_currency())
            _set(row, "amount_currency", 0)
            _advance_rate(doc, row)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "advance_holders.currency")
def on_advance_currency_change(doc, row=None):
    if row is None:
        return
    _advance_rate(doc, row)
    recalc_document_amount(doc)


def _on_advance_amount_columns(doc, row=None):
    if row is None:
        return
    _recalc_advance_row(row)
    recalc_document_amount(doc)


for _column in ("amount_currency", "exchange_rate", "exchange_multiplicity"):
    on_change(DOCTYPE, f"advance_holders.{_column}")(_on_advance_amount_columns)


@choice(DOCTYPE, "advance_holders.employee", message=EMPLOYEE_MESSAGE)
def advance_employee_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "state": ["!=", "dismissed"], "deletion_mark": 0}


@choice(DOCTYPE, "advance_holders.currency")
def advance_currency_choice(doc, row=None):
    return {"deletion_mark": 0}


# ---------------------------------------------------------------- «Розрахунки з персоналом» (KOM-204)


def _month_start(value):
    return getdate(value).replace(day=1)


@on_create(DOCTYPE)
def init_payroll_rows(doc):
    """Rows of «Розрахунки з персоналом» present at creation: the month before the document date, amount 0."""
    for row in _rows(doc, PAYROLL_TABLE):
        if not _get(row, "pay_period"):
            _set(row, "pay_period", default_pay_period(doc))
            _set(row, "amount", 0)


def default_pay_period(doc):
    """The first day of the month that precedes the document date."""
    return _month_start(add_days(_month_start(doc.get("posting_date") or frappe.utils.today()), -1))


@on_change(DOCTYPE, "payroll_settlements.pay_period")
def on_pay_period_change(doc, row=None):
    if row is None or not _get(row, "pay_period"):
        return
    _set(row, "pay_period", _month_start(_get(row, "pay_period")))


@on_change(DOCTYPE, "payroll_settlements.amount")
def on_payroll_amount_change(doc, row=None):
    recalc_document_amount(doc)


@choice(DOCTYPE, "payroll_settlements.employee", message=EMPLOYEE_MESSAGE)
def payroll_employee_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "deletion_mark": 0}


@choice(DOCTYPE, "payroll_settlements.pay_period", message="Місяць розрахунку «{значення}» пізніший за дату документа")
def payroll_period_choice(doc, row=None):
    """The date is not a Link: the upper bound (the first day of the document month) is kept for the client."""
    return {"max": str(_month_start(doc.get("posting_date") or frappe.utils.today()))}


# ---------------------------------------------------------------- «Майно» (KOM-205)

ASSETS_TABLE = "fixed_assets"
DEPRECIATION_METHODS = ("straight_line", "reducing_balance", "accelerated_reducing", "cumulative", "production")


def _default_department():
    from beeone_app.company.settings import get_setting

    return get_setting("default_department") or None


def _recalc_asset_row(row):
    _set(row, "residual_value", round((_get(row, "initial_cost") or 0) - (_get(row, "accumulated_depreciation") or 0), 2))


@on_create(DOCTYPE)
def init_asset_rows(doc):
    """Rows of «Майно» present at creation get the defaults of a new row (the pattern of the cash rows)."""
    for row in _rows(doc, ASSETS_TABLE):
        if not _get(row, "acceptance_date"):
            _set(row, "acceptance_date", doc.get("posting_date"))
            _set(row, "initial_cost", 0)
            _set(row, "accumulated_depreciation", 0)
            _set(row, "residual_value", 0)
            if not _get(row, "department"):
                _set(row, "department", _default_department())
    renumber(doc, ASSETS_TABLE)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "fixed_assets.asset")
def on_asset_change(doc, row=None):
    """Method and life are copied from the card (and stay editable); the department only fills an empty column."""
    if row is None or not _get(row, "asset"):
        return
    card = frappe.db.get_value("Fixed Asset", _get(row, "asset"), ["depreciation_method", "useful_life_months"], as_dict=True)
    if card:
        method = card.depreciation_method
        _set(row, "depreciation_method", method if method in DEPRECIATION_METHODS else None)
        _set(row, "useful_life_months", card.useful_life_months or 0)
        _set(row, "remaining_life_months", card.useful_life_months or 0)
    if not _get(row, "department"):
        _set(row, "department", _default_department())


def _on_asset_amount_columns(doc, row=None):
    if row is None:
        return
    _recalc_asset_row(row)
    recalc_document_amount(doc)


for _column in ("initial_cost", "accumulated_depreciation"):
    on_change(DOCTYPE, f"fixed_assets.{_column}")(_on_asset_amount_columns)


@on_change(DOCTYPE, "fixed_assets.useful_life_months")
def on_useful_life_change(doc, row=None):
    if row is not None and not _get(row, "remaining_life_months"):
        _set(row, "remaining_life_months", _get(row, "useful_life_months") or 0)


@choice(DOCTYPE, "fixed_assets.asset", message="Майно «{значення}» недоступне для вибору")
def asset_choice(doc, row=None):
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_checks import accepted_assets

    accepted = accepted_assets(doc.get("organization")) if doc.get("organization") else []
    filters = {"is_group": 0, "deletion_mark": 0}
    if accepted:
        filters["name"] = ["not in", accepted]
    return filters


@choice(DOCTYPE, "fixed_assets.department")
def asset_department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}



# ---------------------------------------------------------------- «Розрахунки з покупцями/постачальниками» (KOM-200)

# table -> operation kind (= contract kind of the main contract, А5)
SETTLEMENT_TABLES = {"customer_settlements": "customer", "supplier_settlements": "supplier"}


def _settlement_currency(row):
    """The settlement currency of the contract of the row; the accounting currency without a contract."""
    if _get(row, "contract"):
        return frappe.db.get_value("Counterparty Contract", _get(row, "contract"), "settlement_currency") or _accounting_currency()
    return _accounting_currency()


def _settlement_rate(doc, row):
    """А3 + А2 for a settlement row; a missing rate is reported and the rate columns are cleared."""
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    found = rate_on(_get(row, "currency"), date)
    if not found:
        _set(row, "exchange_rate", None)
        _set(row, "exchange_multiplicity", None)
        _set(row, "amount", 0)
        frappe.msgprint(
            frappe._("Не встановлено курс валюти «{0}» на {1}").format(
                _get(row, "currency"), frappe.utils.getdate(date).strftime("%d.%m.%Y")
            ),
            indicator="orange",
        )
        return
    _set(row, "exchange_rate", found[0])
    _set(row, "exchange_multiplicity", found[1])
    _recalc_advance_row(row)


def _reset_settlement_links(row):
    """The document and the order belong to the old counterparty / contract; a debt points at this document."""
    _set(row, "settlement_document_type", None)
    _set(row, "settlement_document", None)
    _set(row, "order", None)
    _set(row, "settlement_self", 1 if _get(row, "settlement_type") != "advance" else 0)


def _init_settlement_row(row):
    _set(row, "settlement_type", "debt")
    _set(row, "settlement_self", 1)
    _set(row, "settlement_document", None)
    _set(row, "order", None)
    _set(row, "payment_due_date", None)
    _set(row, "overdue", 0)
    _set(row, "amount_currency", 0)


@on_create(DOCTYPE)
def init_settlement_rows(doc):
    """Rows present at creation get the defaults of a new row; `idx` follows the order."""
    for table in SETTLEMENT_TABLES:
        for row in _rows(doc, table):
            if not _get(row, "settlement_type"):
                _init_settlement_row(row)
        renumber(doc, table)
    recalc_document_amount(doc)


def _on_settlement_counterparty(table):
    def handler(doc, row=None):
        if row is None:
            return
        _set(row, "contract", main_contract(_get(row, "counterparty"), doc.get("organization"), SETTLEMENT_TABLES[table]))
        _reset_settlement_links(row)
        _set(row, "currency", _settlement_currency(row))
        _settlement_rate(doc, row)
        recalc_document_amount(doc)

    return handler


def _on_settlement_contract(doc, row=None):
    if row is None:
        return
    _set(row, "currency", _settlement_currency(row))
    _reset_settlement_links(row)
    _settlement_rate(doc, row)
    recalc_document_amount(doc)


def _on_settlement_type(doc, row=None):
    if row is None:
        return
    if _get(row, "settlement_type") == "advance":
        _set(row, "settlement_document_type", None)
        _set(row, "settlement_document", None)
        _set(row, "settlement_self", 0)
    elif not _get(row, "settlement_document"):
        _set(row, "settlement_self", 1)
    recalc_document_amount(doc)


for _table in SETTLEMENT_TABLES:
    on_change(DOCTYPE, f"{_table}.counterparty")(_on_settlement_counterparty(_table))
    on_change(DOCTYPE, f"{_table}.contract")(_on_settlement_contract)
    on_change(DOCTYPE, f"{_table}.settlement_type")(_on_settlement_type)


# ---------------------------------------------------------------- settlements: currency, rate, amounts (KOM-201)


def _on_settlement_currency(doc, row=None):
    if row is None:
        return
    _settlement_rate(doc, row)
    recalc_document_amount(doc)


def _on_settlement_amount_columns(doc, row=None):
    """А2 for amount_currency / rate / multiplicity; `amount` is calculated, a manual value is overwritten."""
    if row is None:
        return
    _recalc_advance_row(row)
    recalc_document_amount(doc)


@totals(DOCTYPE)
def recalc_settlement_amounts(doc):
    """The server recalculates the accounting amount of every settlement row before saving."""
    for table in SETTLEMENT_TABLES:
        for row in _rows(doc, table):
            _recalc_advance_row(row)
    recalc_document_amount(doc)


for _table in SETTLEMENT_TABLES:
    on_change(DOCTYPE, f"{_table}.currency")(_on_settlement_currency)
    for _column in ("amount_currency", "exchange_rate", "exchange_multiplicity", "amount"):
        on_change(DOCTYPE, f"{_table}.{_column}")(_on_settlement_amount_columns)


# ---------------------------------------------------------------- settlements: choice restrictions (KOM-202)

# table -> (counterparty flag, contract kind, order doctype, state doctype, documents of shipment)
SETTLEMENT_CHOICE = {
    "customer_settlements": ("is_customer", "with_customer", "Customer Order", "Customer Order State", ("Sales Shipment", "Service Act")),
    "supplier_settlements": ("is_supplier", "with_supplier", "Supplier Order", "Supplier Order State", ("Purchase Receipt",)),
}


def _canceled_states(state_doctype):
    return frappe.get_all(state_doctype, filters={"state_group": "canceled"}, pluck="name", ignore_permissions=True)


def _register_settlement_choices(table, flag, contract_kind, order_doctype, state_doctype, documents):
    # the counterparty list is restricted by the access groups of the counterparties (RLS of the doctype)
    @choice(DOCTYPE, f"{table}.counterparty", message="Контрагент «{значення}» недоступний для вибору")
    def counterparty_choice(doc, row=None):
        return {"is_group": 0, "deletion_mark": 0, flag: 1}

    @choice(DOCTYPE, f"{table}.contract", message="Договір «{значення}» недоступний для вибору")
    def contract_choice(doc, row=None):
        return {
            "counterparty": (_get(row, "counterparty") if row is not None else None) or "",
            "organization": doc.get("organization") or "",
            "contract_kind": contract_kind,
            "deletion_mark": 0,
        }

    @choice(DOCTYPE, f"{table}.settlement_document", message="Документ розрахунків «{значення}» недоступний для вибору")
    def settlement_document_choice(doc, row=None):
        filters = {
            "counterparty": (_get(row, "counterparty") if row is not None else None) or "",
            "contract": (_get(row, "contract") if row is not None else None) or "",
            "docstatus": 1,
        }
        doctype = _get(row, "settlement_document_type") if row is not None else None
        if doctype in documents and frappe.get_meta(doctype).has_field("deletion_mark"):
            filters["deletion_mark"] = 0
        return filters

    @choice(DOCTYPE, f"{table}.order", message="Замовлення «{значення}» недоступне для вибору")
    def order_choice(doc, row=None):
        filters = {
            "counterparty": (_get(row, "counterparty") if row is not None else None) or "",
            "contract": (_get(row, "contract") if row is not None else None) or "",
            "organization": doc.get("organization") or "",
            "docstatus": 1,
        }
        canceled = _canceled_states(state_doctype)
        if canceled:
            filters["order_state"] = ["not in", canceled]
        return filters

    @choice(DOCTYPE, f"{table}.settlement_type")
    def settlement_type_choice(doc, row=None):
        return {"name": ["in", ["debt", "advance"]]}


for _table, _spec in SETTLEMENT_CHOICE.items():
    _register_settlement_choices(_table, *_spec)


# ---------------------------------------------------------------- «Серійні номери запасів» (KOM-197)

SERIALS_TABLE = "inventory_serials"


def _stock_row(doc, number):
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_serials import inventory_row

    return inventory_row(doc, number)


@on_change(DOCTYPE, "inventory_serials.inventory_idx")
def on_serial_row_change(doc, row=None):
    """A number that does not belong to the item of the new row of «Запаси» is cleared; the bin follows that row."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_serials import serial_belongs

    if row is None:
        return
    stock = _stock_row(doc, _get(row, "inventory_idx"))
    if stock is None:
        return
    serial = _get(row, "serial_number")
    if serial and not serial_belongs(serial, stock):
        _set(row, "serial_number", None)
    _set(row, "bin", _get(stock, "bin") or None)


@choice(DOCTYPE, "inventory_serials.inventory_idx")
def serial_inventory_idx_choice(doc, row=None):
    """Numbers of the rows of «Запаси» whose item keeps serial records."""
    numbers = [
        idx
        for idx, stock in enumerate(_rows(doc, STOCK_TABLE), start=1)
        if _get(stock, "item") and frappe.db.get_value("Item", _get(stock, "item"), "use_serial_numbers")
    ]
    return {"idx": ["in", numbers or [0]]}


@choice(DOCTYPE, "inventory_serials.serial_number")
def serial_number_choice(doc, row=None):
    """Numbers of the item and the variant of the row, not marked, with no balance on any warehouse."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_serials import serial_balance

    stock = _stock_row(doc, _get(row, "inventory_idx")) if row is not None else None
    if stock is None:
        return {"disabled": 0, "name": ["in", [""]]}
    variant = _get(stock, "item_variant")
    filters = {
        "item": _get(stock, "item"),
        "item_variant": variant if variant else ["is", "not set"],
        "disabled": 0,
    }
    names = [name for name in frappe.get_all("Serial Number", filters=filters, pluck="name") if serial_balance(name) <= 0]
    filters["name"] = ["in", names or [""]]
    return filters


@choice(DOCTYPE, "inventory_serials.bin")
def serial_bin_choice(doc, row=None):
    return {"warehouse": doc.get("business_unit") or "", "deletion_mark": 0}


# ---------------------------------------------------------------- «Запаси на комісії» (KOM-206)

COMMISSION_TABLE = "commission_stock"
COMMISSION_KINDS = ("commission_out", "commission_in")


def _commission_kind(doc):
    """The contract kind the rows need: «З комісіонером» for commission_out, «З комітентом» for commission_in."""
    return doc.get("operation_kind") if doc.get("operation_kind") in COMMISSION_KINDS else None


@on_create(DOCTYPE)
def init_commission_rows(doc):
    """Rows present at creation get the defaults of a new row; `idx` follows the order (the pattern of the cash rows)."""
    for row in _rows(doc, COMMISSION_TABLE):
        if _get(row, "item") and not _get(row, "uom"):
            doctype, uom, factor = unit_of(_get(row, "item"), None)
            _set(row, "uom_doctype", doctype)
            _set(row, "uom", uom)
            _set(row, "conversion_factor", factor)
        if not _get(row, "qty") and _get(row, "item"):
            _set(row, "qty", 1)
        if not _get(row, "price"):
            _set(row, "price", 0)
        if not _get(row, "amount"):
            _set(row, "amount", 0)
    renumber(doc, COMMISSION_TABLE)
    recalc_document_amount(doc)


@on_change(DOCTYPE, "commission_stock.counterparty")
def on_commission_counterparty_change(doc, row=None):
    if row is None:
        return
    kind = _commission_kind(doc)
    counterparty = _get(row, "counterparty")
    _set(row, "contract", main_contract(counterparty, doc.get("organization"), kind) if kind and counterparty else None)


@on_change(DOCTYPE, "commission_stock.item")
def on_commission_item_change(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    _set(row, "item_variant", None)
    _set(row, "batch", None)
    if not item:
        for column in ("uom_doctype", "uom"):
            _set(row, column, None)
        for column in ("qty", "price", "amount", "conversion_factor"):
            _set(row, column, 0)
        recalc_document_amount(doc)
        return
    doctype, uom, factor = unit_of(item, None)
    _set(row, "uom_doctype", doctype)
    _set(row, "uom", uom)
    _set(row, "conversion_factor", factor)
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    # the price is not touched: it is the cost of the stock, entered by hand
    _recalc_changed(doc, row, "price")


def _on_commission_amount_column(column):
    def handler(doc, row=None):
        _recalc_changed(doc, row, column)

    return handler


for _column in ("qty", "price", "amount"):
    on_change(DOCTYPE, f"commission_stock.{_column}")(_on_commission_amount_column(_column))


@on_change(DOCTYPE, "commission_stock.uom")
def on_commission_uom_change(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    if item and _get(row, "uom"):
        doctype, uom, factor = unit_of(item, _get(row, "uom"))
        _set(row, "uom_doctype", doctype)
        _set(row, "uom", uom)
        _set(row, "conversion_factor", factor)
    _recalc_changed(doc, row, "uom")


@on_change(DOCTYPE, "commission_stock.conversion_factor")
def on_commission_factor_change(doc, row=None):
    """The factor is a service column: it is restored from the unit of the row."""
    if row is None or not _get(row, "item") or not _get(row, "uom"):
        return
    _set(row, "conversion_factor", unit_of(_get(row, "item"), _get(row, "uom"))[2])


@choice(DOCTYPE, "commission_stock.counterparty", message="Контрагент «{значення}» недоступний для вибору")
def commission_counterparty_choice(doc, row=None):
    # RLS by the access groups is applied by the doctype of the counterparty
    return {"is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "commission_stock.contract", message="Договір «{значення}» недоступний для вибору")
def commission_contract_choice(doc, row=None):
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_calc import CONTRACT_KINDS

    return {
        "counterparty": (_get(row, "counterparty") if row is not None else None) or "",
        "organization": doc.get("organization") or "",
        "contract_kind": CONTRACT_KINDS.get(_commission_kind(doc), ""),
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "commission_stock.item")
def commission_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": "stock"}


@choice(DOCTYPE, "commission_stock.item_variant")
def commission_variant_choice(doc, row=None):
    return item_variant_choice(doc, row)


@choice(DOCTYPE, "commission_stock.batch")
def commission_batch_choice(doc, row=None):
    return batch_choice(doc, row)


@choice(DOCTYPE, "commission_stock.uom")
def commission_uom_choice(doc, row=None):
    return uom_choice(doc, row)
