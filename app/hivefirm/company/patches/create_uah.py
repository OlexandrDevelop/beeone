"""Create the predefined accounting currency UAH (980) idempotently."""

import frappe

UAH = {
    "numeric_code": "980",
    "title": "Гривня",
    "symbol": "₴",
    "rate_method": "manual",
    "fraction_digits": 2,
    "words_main_forms": "гривня, гривні, гривень",
    "words_main_gender": "feminine",
    "words_fraction_forms": "копійка, копійки, копійок",
    "words_fraction_gender": "feminine",
}


def ensure_uah():
    if not frappe.db.table_exists("Currency"):
        return
    if frappe.db.exists("Currency", "UAH"):
        # Fill only what is missing; never touch user data such as `comment`.
        doc = frappe.get_doc("Currency", "UAH")
        changed = False
        for fieldname, value in UAH.items():
            if doc.get(fieldname) in (None, ""):
                doc.set(fieldname, value)
                changed = True
        if changed:
            doc.save(ignore_permissions=True)
        return
    frappe.get_doc(
        {"doctype": "Currency", "currency_name": "UAH", "enabled": 1, **UAH}
    ).insert(ignore_permissions=True)


def execute():
    ensure_uah()
