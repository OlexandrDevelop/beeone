"""Test bootstrap (hook before_tests): the required BeeOne Settings constants of a clean test site.

`dev/stack.sh reset` leaves a site with empty constants (accounting currency, main organization, initial order
states, main business line); the factories save BeeOne Settings, and its validation then fails, and a UAH
contract is refused as a foreign currency one. Only empty constants are filled, a value set before is kept.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache


def before_tests():
    frappe.set_user("Administrator")
    from beeone_app.core.install import ensure_seed_data

    ensure_seed_data()
    # the helper registrar DocType of the register factories: made here, its first use inside a test committed the
    # data of that test (DDL), and later tests found its records («Ставка 20 % уже є», a taken passport)
    from beeone_app.tests.factories.inventory import _ensure_register_fixture

    _ensure_register_fixture()
    values = {
        "accounting_currency": lambda: "UAH",
        "accounting_start_date": lambda: "2026-01-01",
        "default_organization": _organization,
        "default_vat_rate": _vat_rate,
        "new_customer_order_state": lambda: _open_state("Customer Order State"),
        "new_supplier_order_state": lambda: _open_state("Supplier Order State"),
        "default_business_line": lambda: frappe.db.get_value("Business Line", {"predefined_id": "main_activity"}, "name"),
    }
    # the values first: making the first organization of a clean site saves BeeOne Settings too (a settings document
    # read before it is then stale: «has been modified after you have opened it»)
    current = frappe.get_doc("BeeOne Settings")
    found = {f: value() for f, value in values.items() if not current.get(f)}
    if found:
        settings = frappe.get_doc("BeeOne Settings")
        for fieldname, value in found.items():
            if not settings.get(fieldname):
                settings.set(fieldname, value)
        settings.save(ignore_permissions=True)
        frappe.db.commit()
        clear_settings_cache()


def _organization():
    name = frappe.db.get_value("Organization", {"deletion_mark": 0}, "name", order_by="creation asc")
    if name:
        return name
    from beeone_app.tests.factories.company import make_organization

    return make_organization(title="Тестова організація", full_name="Тестова організація").name


def _vat_rate():
    # 14 %: a taxable rate is unique by its value; a new site has the predefined vat_14 (T-2609), an older one may not
    name = frappe.db.get_value("VAT Rate", {"rate": 14, "vat_kind": "taxable"}, "name")
    if name:
        return name
    from beeone_app.tests.factories.products import make_vat_rate

    return make_vat_rate(vat_name="ПДВ 14% (тест)", rate=14).name


def _open_state(doctype):
    name = frappe.db.get_value(doctype, {"state_group": "open", "deletion_mark": 0}, "name", order_by="sort_order asc")
    if name:
        return name
    if doctype == "Customer Order State":
        from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

        ensure_predefined_states()
        return frappe.db.get_value(doctype, {"state_group": "open", "deletion_mark": 0}, "name", order_by="sort_order asc")
    return frappe.get_doc(
        {"doctype": doctype, "code": "000000001", "title": "Новий", "state_group": "open", "sort_order": 10}
    ).insert(ignore_permissions=True).name
