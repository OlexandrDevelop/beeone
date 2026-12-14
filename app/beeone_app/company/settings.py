"""Access to the BeeOne Settings constants and functional options (KOM-010)."""

import frappe
from frappe.query_builder.functions import Sum

DOCTYPE = "BeeOne Settings"
CACHE_KEY = "beeone_settings"
ADMIN_ROLE = "Адміністратор"

# tab id -> fieldnames in the order of docs/компанія/константи.md (used by the settings page, KOM-020)
SECTIONS = {
    "general": [
        "use_multiple_organizations",
        "use_multi_currency",
        "use_contracts",
        "use_additional_attributes",
        "restrict_counterparty_access",
        "allow_posted_edit",
        "accounting_currency",
        "accounting_start_date",
        "default_organization",
        "default_department",
        "default_warehouse",
    ],
    "inventory": [
        "use_item_variants",
        "use_batches",
        "use_multiple_uom",
        "use_bundles",
        "use_storage_bins",
        "use_serial_numbers",
        "use_order_scheme",
        "use_reservation",
        "auto_reserve",
        "allow_negative_stock",
        "storekeeper_warehouses",
        "use_commission_out",
        "use_commission_in",
    ],
    "pricing": [
        "use_discounts",
        "use_automatic_discounts",
        "discount_apply_method",
        "use_discount_cards",
        "default_sales_price_type",
        "default_purchase_price_type",
        "default_vat_rate",
    ],
    "sales": [
        "plan_payment_in_orders",
        "use_work_orders",
        "use_time_tracking",
        "use_piecework",
        "use_production",
        "use_delivery",
        "use_crm",
        "use_mailings",
        "use_segments",
        "new_customer_order_state",
        "new_supplier_order_state",
    ],
    "money": [
        "use_payment_requests",
        "use_acquiring",
        "use_advance_holders",
        "use_bank_exchange",
        "use_retail",
        "pos_log_retention_days",
        "cash_flow_item_customer_receipts",
        "cash_flow_item_supplier_payments",
    ],
    "finance": [
        "use_payroll",
        "use_fixed_assets",
        "use_cash_basis_reporting",
        "use_budgeting",
        "use_vat_accounting",
        "use_fop_mode",
        "tax_invoice_numbering",
        "regulated_reporting_from",
        "number_prefix",
        "default_business_line",
    ],
    "limits": [
        "rate_min_date",
        "rate_max_days_ahead",
        "rate_deviation_percent",
        "cash_settlement_limit",
        "dashboard_cache_minutes",
        "credit_limit_control",
        "block_expired_batch_sale",
        "default_slot_minutes",
        "production_default_days",
    ],
}


# constants that get a database-dependent initial value (KOM-100)
DEFAULTED = ("accounting_currency", "accounting_start_date", "default_organization", "default_department", "default_warehouse")
WAREHOUSE_TYPES = ("warehouse", "retail_store")
# constants-links with a predefined initial value (KOM-107); the two price types stay empty by default
LINK_DEFAULTED = (
    "default_vat_rate",
    "new_customer_order_state",
    "new_supplier_order_state",
    "cash_flow_item_customer_receipts",
    "cash_flow_item_supplier_payments",
    "default_business_line",
)


def get_setting(name):
    """Value of a constant, read from the cache; the database is queried on a miss.

    An empty value of a constant with a database-dependent default is first completed by ensure_defaults().
    """
    cache = frappe.cache()
    value = cache.hget(CACHE_KEY, name)
    if value is None:
        value = frappe.db.get_single_value(DOCTYPE, name)
        cache.hset(CACHE_KEY, name, value if value is not None else "")
    elif value == "":
        value = None
    if not value and (name in DEFAULTED or name in LINK_DEFAULTED) and not frappe.flags.in_ensure_settings_defaults:
        ensure_defaults()
        value = frappe.db.get_single_value(DOCTYPE, name)
        cache.hset(CACHE_KEY, name, value if value is not None else "")
    return (value or None) if name in DEFAULTED or name in LINK_DEFAULTED else value


def _first_unit(unit_types):
    """The first created ordinary (not group, not marked for deletion) Business Unit of the given types."""
    return frappe.db.get_value(
        "Business Unit",
        {"unit_type": ("in", unit_types), "is_group": 0, "deletion_mark": 0},
        "name",
        order_by="creation asc, name asc",
    )


def _single_organization():
    organizations = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return organizations[0] if len(organizations) == 1 else None


def _predefined(doctype, filters, order_by=None):
    if not frappe.db.table_exists(doctype):
        return None
    return frappe.db.get_value(doctype, filters, "name", order_by=order_by)


def _first_open_state(doctype):
    """First (by sort_order) ordinary state of the group `open`."""
    filters = {"state_group": "open"}
    if frappe.get_meta(doctype).has_field("deletion_mark"):
        filters["deletion_mark"] = 0
    return _predefined(doctype, filters, "sort_order asc, name asc")


def _link_default_values(current=None):
    """Initial values of the empty constants-links (KOM-107); the predefined elements are made by the data tasks."""
    current = current or {name: frappe.db.get_single_value(DOCTYPE, name) for name in LINK_DEFAULTED}
    found = {
        "default_vat_rate": lambda: _predefined("VAT Rate", {"name": "vat_20"}),
        "new_customer_order_state": lambda: _first_open_state("Customer Order State"),
        "new_supplier_order_state": lambda: _first_open_state("Supplier Order State"),
        "cash_flow_item_customer_receipts": lambda: _predefined("Cash Flow Item", {"predefined_id": "customer_receipts"}),
        "cash_flow_item_supplier_payments": lambda: _predefined("Cash Flow Item", {"predefined_id": "supplier_payments"}),
        "default_business_line": lambda: _predefined("Business Line", {"predefined_id": "main_activity"}),
    }
    return {name: find() for name, find in found.items() if not current.get(name) and find()}


def _save_values(values):
    """System write of constants: the role check of BeeOneSettings.validate is skipped like during install."""
    doc = frappe.get_doc(DOCTYPE)
    doc.update(values)
    in_patch = frappe.flags.in_patch
    frappe.flags.in_patch = True
    try:
        doc.flags.ignore_mandatory = True
        doc.save(ignore_permissions=True)
    finally:
        frappe.flags.in_patch = in_patch


def ensure_link_defaults():
    """Fill the empty constants-links with predefined elements (KOM-107); idempotent, never overwrites a value."""
    if frappe.flags.in_ensure_settings_defaults or not frappe.db.exists("DocType", DOCTYPE):
        return
    frappe.flags.in_ensure_settings_defaults = True
    try:
        values = _link_default_values()
        if values:
            _save_values(values)
    finally:
        frappe.flags.in_ensure_settings_defaults = False


def ensure_defaults():
    """Fill the empty constants that depend on database data (KOM-100); idempotent, never overwrites a value.

    Written as a system record, without the Administrator role check; saved only when something changes.
    """
    if frappe.flags.in_ensure_settings_defaults or not frappe.db.exists("DocType", DOCTYPE):
        return
    frappe.flags.in_ensure_settings_defaults = True
    try:
        current = {name: frappe.db.get_single_value(DOCTYPE, name) for name in DEFAULTED}
        values = {}
        if not current["accounting_currency"] and frappe.db.exists("Currency", "UAH"):
            values["accounting_currency"] = "UAH"
        if not current["accounting_start_date"]:
            values["accounting_start_date"] = frappe.utils.get_first_day(frappe.utils.nowdate())
        if not current["default_organization"] and frappe.db.table_exists("Organization"):
            values["default_organization"] = _single_organization()
        if frappe.db.table_exists("Business Unit"):
            if not current["default_department"]:
                values["default_department"] = _first_unit(["department"])
            if not current["default_warehouse"]:
                values["default_warehouse"] = _first_unit(list(WAREHOUSE_TYPES))
        values = {key: value for key, value in values.items() if value}
        values.update(_link_default_values())
        if not values:
            return
        _save_values(values)
    finally:
        frappe.flags.in_ensure_settings_defaults = False


def _count_units(unit_types):
    return frappe.db.count("Business Unit", {"unit_type": ("in", unit_types), "is_group": 0, "deletion_mark": 0})


def default_field_hidden(name):
    """KOM-103: a default is shown only where the choice makes sense (several organizations, departments or warehouses)."""
    if name == "default_organization":
        return not is_enabled("use_multiple_organizations")
    if name == "default_department":
        return _count_units(["department"]) <= 1
    if name == "default_warehouse":
        return _count_units(list(WAREHOUSE_TYPES)) <= 1
    return False


def is_enabled(name):
    """True when the functional option is switched on."""
    return bool(get_setting(name))


def posted_edit_allowed():
    """KOM-111: True when posted documents may be edited in place (P17); a new database has the option on."""
    value = get_setting("allow_posted_edit")
    return True if value is None else bool(value)


def posted_edit_check(doc):
    """Hook beeone_posted_edit_checks: the reason why a posted document cannot be edited, or None.

    The platform hook beeone_posted_editable is a static list of doctypes read by frappe.beeone.posted_edit,
    so the option is applied here, on every save/open; the settings cache is cleared on write (no restart).
    """
    if posted_edit_allowed():
        return None
    return frappe._("Редагування проведених документів вимкнено в налаштуваннях обліку; скасуйте проведення, щоб змінити документ")


def clear_settings_cache():
    frappe.cache().delete_value(CACHE_KEY)


# KOM-105: dependent option -> main option
DEPENDENCIES = {
    "auto_reserve": "use_reservation",
    "use_automatic_discounts": "use_discounts",
    "use_discount_cards": "use_discounts",
    "use_piecework": "use_payroll",
    "use_mailings": "use_crm",
    "use_segments": "use_crm",
    "block_expired_batch_sale": "use_batches",
}

# Ukrainian names of the options that take part in a dependency (messages of KOM-105)
OPTION_LABELS = {
    "auto_reserve": "Резервувати автоматично",
    "use_reservation": "Резервування запасів",
    "use_automatic_discounts": "Автоматичні знижки",
    "use_discount_cards": "Дисконтні картки",
    "use_discounts": "Знижки і націнки",
    "use_piecework": "Відрядні наряди",
    "use_payroll": "Зарплата і персонал",
    "use_mailings": "Розсилки",
    "use_segments": "Сегменти контрагентів",
    "use_crm": "CRM і маркетинг",
    "use_batches": "Партії номенклатури",
    "block_expired_batch_sale": "Забороняти продаж прострочених партій",
}

# the 39 boolean options of the sections (all but block_expired_batch_sale, which only limits a choice)
_NON_BOOLEAN = {
    "accounting_currency", "accounting_start_date", "default_organization", "default_department", "default_warehouse",
    "rate_min_date", "rate_max_days_ahead", "rate_deviation_percent", "cash_settlement_limit", "dashboard_cache_minutes",
    "credit_limit_control", "default_slot_minutes", "production_default_days", "block_expired_batch_sale",
    "storekeeper_warehouses", "discount_apply_method", "pos_log_retention_days", "tax_invoice_numbering",
    "regulated_reporting_from", "number_prefix",
}
CONFIRM_OPTIONS = tuple(name for names in SECTIONS.values() for name in names if name not in _NON_BOOLEAN)
CONFIRMATION_TEXT = "Зміна налаштування вплине на форми документів. Продовжити?"


def dependents(option):
    """Options that depend on the main option."""
    return [name for name, main in DEPENDENCIES.items() if main == option]


def parent(option):
    """The main option of a dependent option, or None."""
    return DEPENDENCIES.get(option)


def confirmation_text(changed_fields):
    """The question for a change of options that affect the forms, or None."""
    if any(name in CONFIRM_OPTIONS for name in changed_fields or ()):
        return CONFIRMATION_TEXT
    return None


# KOM-109: options and constants passed to every form through boot (frappe.boot.beeone_settings)
BOOT_CONSTANTS = (
    "accounting_currency",
    "default_organization",
    "default_department",
    "default_warehouse",
    "rate_min_date",
    "rate_max_days_ahead",
    "rate_deviation_percent",
    "credit_limit_control",
)
BOOT_OPTIONS = CONFIRM_OPTIONS + ("block_expired_batch_sale",)


def boot_options(bootinfo=None):
    """Boolean options and the constants the forms need; no role check, the values hold no secrets.

    Called by the BOOT hook of beeone_app.core.platform with the bootinfo, which receives the result.
    """
    values = {name: get_setting(name) for name in BOOT_OPTIONS + BOOT_CONSTANTS}
    for name in BOOT_OPTIONS:
        values[name] = 1 if values[name] else 0
    for name, value in values.items():
        if value is not None and not isinstance(value, (int, float, str)):
            values[name] = str(value)
    if bootinfo is not None:
        bootinfo["beeone_settings"] = values
        restore_manual_register_rights(bootinfo)
    return values


# Independent information registers whose records are entered by hand (docs/компанія/курси-валют.md: «Записи ведуться у списку й
# в окремій формі запису»). The platform takes the write rights of every register from the desk (a register is written by
# posting documents); these ones keep the rights the role table gives.
MANUAL_REGISTERS = ("Currency Rate",)


def restore_manual_register_rights(bootinfo):
    # the desk disables the form of every register in beeone_registers; these ones are edited by hand
    registers = bootinfo.get("beeone_registers")
    if registers:
        for doctype in MANUAL_REGISTERS:
            registers.pop(doctype, None)
    user = bootinfo.get("user")
    if not user:
        return
    for doctype in MANUAL_REGISTERS:
        if not frappe.db.exists("DocType", doctype):
            continue
        for key, ptype in (("can_create", "create"), ("can_write", "write"), ("can_delete", "delete")):
            if frappe.has_permission(doctype, ptype) and doctype not in (user.get(key) or []):
                user.setdefault(key, []).append(doctype)


# KOM-109: visibility conditions that depend on the data, not on a constant
def show_organization_field():
    return is_enabled("use_multiple_organizations")


def show_department_field():
    return _count_units(["department"]) > 1


def show_warehouse_field():
    return _count_units(list(WAREHOUSE_TYPES)) > 1


def single_value(kind):
    """The value for a hidden field: the only element, otherwise the default constant (organization, department, warehouse)."""
    if kind == "organization":
        return _single_organization() or get_setting("default_organization")
    unit_types = {"department": ["department"], "warehouse": list(WAREHOUSE_TYPES)}[kind]
    names = frappe.get_all(
        "Business Unit",
        filters={"unit_type": ("in", unit_types), "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    if len(names) == 1:
        return names[0]
    return get_setting(f"default_{kind}")


# KOM-102: posted documents, accounting currency and start date
OPENING_DOCTYPE = "Opening Balance Entry"
# amount and quantity columns of the Opening Balance Entry tables (rates, factors and terms are not amounts)
_OPENING_AMOUNT_FIELDS = (
    "qty",
    "amount",
    "amount_currency",
    "amount_accounting",
    "initial_cost",
    "accumulated_depreciation",
    "residual_value",
)


def _app_submittable_doctypes():
    modules = frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")
    if not modules:
        return []
    return frappe.get_all("DocType", filters={"is_submittable": 1, "istable": 0, "module": ("in", modules)}, pluck="name")


def _opening_is_zero(name):
    """True when every row of every table of the Opening Balance Entry has zero amounts and quantities."""
    meta = frappe.get_meta(OPENING_DOCTYPE)
    for table in meta.get_table_fields():
        child = frappe.get_meta(table.options)
        fields = [f for f in _OPENING_AMOUNT_FIELDS if child.has_field(f)]
        if not fields:
            continue
        for row in frappe.get_all(
            table.options, filters={"parent": name, "parenttype": OPENING_DOCTYPE, "parentfield": table.fieldname}, fields=fields
        ):
            if any(frappe.utils.flt(row.get(f)) for f in fields):
                return False
    return True


def first_posted_document(exclude_zero_opening=False, skip_opening=False):
    """The earliest posted (docstatus = 1) document of the application as (doctype, name, posting_date), or None.

    An Opening Balance Entry with all-zero amounts is ignored when `exclude_zero_opening` is set;
    `skip_opening` ignores the documents of this kind altogether (check of the accounting start date).
    """
    found = None
    for doctype in _app_submittable_doctypes():
        if not frappe.db.table_exists(doctype) or not frappe.get_meta(doctype).has_field("posting_date"):
            continue
        if doctype == OPENING_DOCTYPE and skip_opening:
            continue
        rows = frappe.get_all(
            doctype,
            filters={"docstatus": 1},
            fields=["name", "posting_date"],
            order_by="posting_date asc, creation asc",
            limit=50 if doctype == OPENING_DOCTYPE else 1,
        )
        for row in rows:
            if doctype == OPENING_DOCTYPE and exclude_zero_opening and _opening_is_zero(row.name):
                continue
            candidate = (doctype, row.name, row.posting_date)
            if found is None or (candidate[2] and (not found[2] or candidate[2] < found[2])):
                found = candidate
            break
    return found


# KOM-108: constants of the section "Контролі та межі значень" that are shown only with their functional option
LIMIT_FIELD_OPTIONS = {"default_slot_minutes": "use_work_orders", "production_default_days": "use_production"}


def field_state(name):
    """KOM-102, KOM-108: availability of the constants for the settings page."""
    if name == "accounting_currency":
        return {"read_only": first_posted_document(exclude_zero_opening=True) is not None, "hidden": False}
    if name in LIMIT_FIELD_OPTIONS:
        return {"read_only": False, "hidden": not is_enabled(LIMIT_FIELD_OPTIONS[name])}
    return {"read_only": False, "hidden": False}


# KOM-108: limits and modes ready for use by other subsystems
def max_rate_date(today=None):
    """Upper bound of a currency rate date: today + rate_max_days_ahead; on a Friday it moves over the weekend (+2)."""
    today = frappe.utils.getdate(today or frappe.utils.nowdate())
    days = frappe.utils.cint(get_setting("rate_max_days_ahead"))
    if today.weekday() == 4:
        days += 2
    return frappe.utils.add_days(today, days)


def min_rate_date():
    return frappe.utils.getdate(get_setting("rate_min_date"))


def rate_deviation_limit():
    return frappe.utils.flt(get_setting("rate_deviation_percent"))


def cash_limit_default():
    return frappe.utils.flt(get_setting("cash_settlement_limit"))


def dashboard_cache_ttl_seconds():
    """Lifetime of the dashboard widgets cache; 0 means there is no cache."""
    return frappe.utils.cint(get_setting("dashboard_cache_minutes")) * 60


def credit_limit_mode():
    """"block" for «Заборона», "warning" for «Попередження»."""
    return "warning" if get_setting("credit_limit_control") == "Попередження" else "block"


def slot_minutes():
    return frappe.utils.cint(get_setting("default_slot_minutes"))


def production_days():
    return frappe.utils.cint(get_setting("production_default_days"))


def _uah_rate(currency, date):
    """UAH per one unit of the currency on the date (Currency Rate register, KOM-009); None if there is no rate."""
    if currency == "UAH":
        return 1.0
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ("<=", str(date)[:10])},
        ["rate", "multiplicity"],
        order_by="rate_date desc, creation desc",
    )
    if not found:
        return None
    return float(found[0]) / (int(found[1] or 1))


def cross_rate(currency, base_currency, date):
    """Rate of `currency` to `base_currency`: rate to UAH of the currency / rate to UAH of the base currency."""
    if currency == base_currency:
        return 1.0
    rate, base = _uah_rate(currency, date), _uah_rate(base_currency, date)
    if not rate or not base:
        return None
    return round(rate / base, 6)


# KOM-104: switching the options «Облік за кількома організаціями» and «Облік у валютах» off
def _organizations_blocker(settings):
    count = frappe.db.count("Organization", {"deletion_mark": 0})
    if count > 1:
        return frappe._("Вимкнути облік за кількома організаціями неможливо: у базі {0} організацій. Залиште одну").format(count)
    return None


def _currency_message(currency, obj):
    return frappe._("Вимкнути облік у валютах неможливо: використовується валюта «{0}» ({1})").format(currency, obj)


def _foreign_currency_blocker(settings):
    """The first active contract, cash box, bank account or posted document in a currency other than the accounting one."""
    accounting = (settings.get("accounting_currency") if settings else None) or get_setting("accounting_currency")
    if not accounting:
        return None
    for doctype, field, label in (
        ("Counterparty Contract", "settlement_currency", "contract_name"),
        ("Cash Box", "currency", "title"),
        ("Bank Account", "currency", "title"),
    ):
        if not frappe.db.table_exists(doctype):
            continue
        row = frappe.get_all(
            doctype,
            filters={"deletion_mark": 0, field: ("not in", ("", accounting))},
            fields=["name", field, label],
            order_by="creation asc",
            limit=1,
        )
        if row:
            return _currency_message(row[0][field], row[0][label] or row[0].name)
    for doctype in _app_submittable_doctypes():
        if not frappe.db.table_exists(doctype) or not frappe.get_meta(doctype).has_field("currency"):
            continue
        row = frappe.get_all(
            doctype, filters={"docstatus": 1, "currency": ("not in", ("", accounting))}, fields=["name", "currency"], order_by="creation asc", limit=1
        )
        if row:
            return _currency_message(row[0].currency, row[0].name)
    return None


# KOM-106: switching the options «Комірки складів», «Ордерна схема складів» and «Роздрібна торгівля» off
def _unit_title(name):
    return frappe.db.get_value("Business Unit", name, "title") or name


def _first_warehouse_with_balance(registers, group_by_bin=False):
    """Title of the first (by title) warehouse that has a non-zero sum of qty in the registers, or None.

    The sum is taken by the register directly, grouped by (warehouse, bin) or by warehouse; pairs that net to zero do not count.
    """
    titles = []
    for register in registers:
        if not frappe.db.table_exists(register):
            continue
        table = frappe.qb.DocType(register)
        query = frappe.qb.from_(table).select(table.warehouse).where(table.warehouse.isnotnull() & (table.warehouse != ""))
        if group_by_bin:
            query = query.where(table.bin.isnotnull() & (table.bin != "")).groupby(table.warehouse, table.bin)
        else:
            query = query.groupby(table.warehouse)
        rows = query.having(Sum(table.qty) != 0).run(pluck=True)
        titles.extend(_unit_title(name) for name in rows)
    return min(titles) if titles else None


def _bins_blocker(settings):
    warehouse = _first_warehouse_with_balance(["Stock In Warehouses"], group_by_bin=True)
    if warehouse:
        return frappe._("Вимкнути облік за комірками неможливо: у комірках складу «{0}» є залишки").format(warehouse)
    return None


def _order_scheme_blocker(settings):
    warehouse = _first_warehouse_with_balance(["Stock To Receive", "Stock To Ship"])
    if warehouse:
        return frappe._("Вимкнути ордерну схему неможливо: за складом «{0}» є неоформлені ордери").format(warehouse)
    return None


def _retail_blocker(settings):
    if not frappe.db.table_exists("POS Shift"):
        return None
    shifts = frappe.get_all("POS Shift", filters={"shift_state": "open"}, fields=["pos_register"], order_by="creation asc", limit=1)
    if not shifts:
        return None
    register = shifts[0].pos_register
    title = (frappe.db.get_value("POS Register", register, "title") if register else None) or register
    return frappe._("Вимкнути роздріб неможливо: відкрито зміну на касі «{0}». Закрийте зміну").format(title)


# option -> [fn(settings) -> message | None]
DISABLE_BLOCKERS = {
    "use_multiple_organizations": [_organizations_blocker],
    "use_multi_currency": [_foreign_currency_blocker],
    "use_storage_bins": [_bins_blocker],
    "use_order_scheme": [_order_scheme_blocker],
    "use_retail": [_retail_blocker],
}


def _collect_blockers(options, settings):
    messages = []
    for option in options:
        for blocker in DISABLE_BLOCKERS.get(option, []):
            message = blocker(settings)
            if message:
                messages.append(message)
    return messages


def disable_blockers(old, new):
    """Messages of all blockers of the flags that change from 1 to 0 (`old` and `new` are documents or dicts of values)."""
    options = [option for option in DISABLE_BLOCKERS if old.get(option) and not new.get(option)]
    return _collect_blockers(options, new)


def disable_blocker_reason(name):
    """The text that blocks switching the option off now, or None (a hint for the locked flag on the settings page)."""
    if not is_enabled(name):
        return None
    messages = _collect_blockers([name], frappe.get_cached_doc(DOCTYPE))
    return "\n".join(messages) or None


def bins_enabled():
    return is_enabled("use_storage_bins")


def order_scheme_enabled():
    return is_enabled("use_order_scheme")


def retail_enabled():
    return is_enabled("use_retail")


def order_scheme_applies(warehouse):
    """True only when the option is on and the warehouse has the flag «Ордерний склад»; with the option off the flag is ignored."""
    if not order_scheme_enabled() or not warehouse:
        return False
    return bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def currency_fields_visible():
    return is_enabled("use_multi_currency")


def default_document_currency():
    return get_setting("accounting_currency")


def default_document_rate():
    """(rate, multiplicity) of a new document while the multi-currency option is off."""
    return (1, 1)


def default_document_organization():
    """The organization of a new document while the accounting is not kept by several organizations."""
    return None if is_enabled("use_multiple_organizations") else get_setting("default_organization")
