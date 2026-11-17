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
