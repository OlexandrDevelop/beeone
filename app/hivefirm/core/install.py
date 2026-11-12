import frappe


def set_site_language():
    """Site language is uk, but not fixed to a single language (beeone_language is not set)."""
    if frappe.db.get_single_value("System Settings", "language") != "uk":
        frappe.db.set_single_value("System Settings", "language", "uk")
    if frappe.db.get_value("User", "Administrator", "language") != "uk":
        frappe.db.set_value("User", "Administrator", "language", "uk")
    # Ensure beeone_language is not fixed in site configuration
    if hasattr(frappe, "conf") and "beeone_language" in frappe.conf:
        frappe.conf.pop("beeone_language", None)
    if hasattr(frappe, "local") and hasattr(frappe.local, "conf") and "beeone_language" in frappe.local.conf:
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
