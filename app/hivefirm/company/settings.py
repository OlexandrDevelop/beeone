"""Access to the HiveFirm Settings constants and functional options (KOM-010)."""

import frappe

DOCTYPE = "HiveFirm Settings"
CACHE_KEY = "hivefirm_settings"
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
        "use_commission_out",
        "use_commission_in",
    ],
    "pricing": [
        "use_discounts",
        "use_automatic_discounts",
        "use_discount_cards",
    ],
    "sales": [
        "plan_payment_in_orders",
        "use_work_orders",
        "use_time_tracking",
        "use_piecework",
        "use_production",
        "use_crm",
        "use_mailings",
        "use_segments",
    ],
    "money": [
        "use_payment_requests",
        "use_acquiring",
        "use_advance_holders",
        "use_bank_exchange",
        "use_retail",
    ],
    "finance": [
        "use_payroll",
        "use_fixed_assets",
        "use_cash_basis_reporting",
        "use_budgeting",
        "use_vat_accounting",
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


def get_setting(name):
    """Value of a constant, read from the cache; the database is queried on a miss."""
    cache = frappe.cache()
    value = cache.hget(CACHE_KEY, name)
    if value is None:
        value = frappe.db.get_single_value(DOCTYPE, name)
        cache.hset(CACHE_KEY, name, value if value is not None else "")
        return value
    return None if value == "" else value


def is_enabled(name):
    """True when the functional option is switched on."""
    return bool(get_setting(name))


def clear_settings_cache():
    frappe.cache().delete_value(CACHE_KEY)
