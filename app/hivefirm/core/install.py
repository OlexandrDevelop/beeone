import json
from pathlib import Path

import frappe


def set_site_language():
    """Site language is uk, but not fixed to a single language (beeone_language is not set)."""
    if frappe.db.get_single_value("System Settings", "language") != "uk":
        frappe.db.set_single_value("System Settings", "language", "uk")
    if frappe.db.get_value("User", "Administrator", "language") != "uk":
        frappe.db.set_value("User", "Administrator", "language", "uk")
    # The setting is read from site_config.json by every new process. Removing
    # it only from frappe.conf would leave the site fixed to Ukrainian after a
    # restart.
    site_config = Path(frappe.get_site_path("site_config.json"))
    config = json.loads(site_config.read_text(encoding="utf-8"))
    if "beeone_language" in config:
        config.pop("beeone_language")
        site_config.write_text(
            json.dumps(config, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
        frappe.conf.pop("beeone_language", None)
        if hasattr(frappe, "local") and hasattr(frappe.local, "conf"):
            frappe.local.conf.pop("beeone_language", None)


def set_time_zone():
    """Time zone is Europe/Kyiv."""
    time_zone = "Europe/Kyiv"
    if frappe.db.get_single_value("System Settings", "time_zone") != time_zone:
        frappe.db.set_single_value("System Settings", "time_zone", time_zone)
    if frappe.db.get_value("User", "Administrator", "time_zone") != time_zone:
        frappe.db.set_value("User", "Administrator", "time_zone", time_zone)


def after_install():
    set_site_language()
    set_time_zone()
    frappe.db.commit()
    frappe.clear_cache()
    from hivefirm.ledger.chart import ensure_chart_of_accounts
    from hivefirm.ledger.install import install_accounts_class56, install_subconto_kinds, install_tax_kinds
    install_subconto_kinds()
    install_accounts_class56()
    install_tax_kinds()
    ensure_chart_of_accounts()
    from hivefirm.sales.platform import ensure_customer_order_state_catalog
    from hivefirm.sales.setup.customer_order_states import ensure_predefined_states
    ensure_customer_order_state_catalog()
    ensure_predefined_states()
    ensure_seed_data()


def ensure_seed_data():
    """Initial data that on an existing site is created by post_model_sync patches (a clean install skips them).

    Every function is idempotent and is also called by its patch. Order: currency first, then the chart
    of management accounts and the items that refer to it.
    """
    from hivefirm.company.data import ensure_predefined_business_units
    from hivefirm.company.patches.create_uah import ensure_uah
    from hivefirm.company.setup.attribute_sets import ensure_common_sets
    from hivefirm.finance.data.management_accounts import ensure_management_accounts
    from hivefirm.finance.patches.create_predefined_business_lines import ensure_predefined_business_lines
    from hivefirm.finance.patches.create_predefined_items import ensure_predefined_items
    from hivefirm.ledger.closing.runner import ensure_sequence
    from hivefirm.money.data.bank_exchange_formats import create_bank_exchange_formats
    from hivefirm.money.install import create_cash_flow_items
    from hivefirm.money.patches.register_archive_job import ensure_archive_job
    from hivefirm.money.patches.seed_cash_limits import ensure_cash_limits
    from hivefirm.products.doctype.vat_rate.vat_rate import ensure_supplied_rates

    ensure_uah()
    ensure_predefined_business_lines()
    ensure_management_accounts()
    ensure_predefined_items()
    create_cash_flow_items()
    create_bank_exchange_formats()
    ensure_common_sets()
    ensure_predefined_business_units()
    ensure_cash_limits()
    ensure_archive_job()
    ensure_sequence()
    ensure_supplied_rates()
    frappe.db.commit()
