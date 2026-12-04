import frappe

ADMIN_ROLE = "Адміністратор"

DESK = {
    "company": [
        "Currency",
        "Currency Rate",
        {"doctype": "Currency Rate Import", "label": "Завантаження курсів валют"},
        "Economic Activity",
        "Bank",
        {"doctype": "Organization", "subsection": "Організації, підрозділи, склади"},
        {"doctype": "Business Unit", "subsection": "Організації, підрозділи, склади"},
        {"doctype": "Bank Account", "subsection": "Каси, банківські рахунки, валюти"},
        {"doctype": "Cash Box", "subsection": "Каси, банківські рахунки, валюти"},
        {"doctype": "Responsible Person", "subsection": "Користувачі"},
        {"doctype": "User Default", "subsection": "Користувачі"},
        {"doctype": "Accounting Policy", "subsection": "Налаштування обліку"},
        {"doctype": "Numbering Setting", "subsection": "Налаштування обліку"},
        {"doctype": "Additional Attribute Kind", "subsection": "Налаштування обліку"},
        {"doctype": "Additional Attribute", "subsection": "Налаштування обліку"},
        {"doctype": "Opening Balance Entry", "subsection": "Введення початкових залишків"},
        {"doctype": "accounting-settings", "subsection": "Налаштування обліку", "label": "Налаштування обліку"},
        {"doctype": "opening-balance-wizard", "subsection": "Введення початкових залишків", "label": "Помічник введення початкових залишків"},
    ],
    "administration": [
        {"doctype": "Print Format", "subsection": "Друковані форми"},
        {"doctype": "Print Form Setting", "subsection": "Друковані форми"},
    ],
}

EXTEND_CLASSES = {
    "Currency": "beeone_app.company.doctype.currency.Currency",
}

VALIDATORS = {
    "attribute_values": "beeone_app.company.attribute_validation.validate_attribute_values",
}

DOC_EVENTS = {
    "*": {
        "validate": "beeone_app.company.attribute_validation.validate_doc",
    },
    "Currency": {
        "validate": "beeone_app.company.doctype.currency.currency_checks.validate",
        "on_trash": "beeone_app.company.doctype.currency.currency_checks.on_trash",
    },
}

POSTED_EDITABLE = ["Opening Balance Entry"]

CHANGE_LOG = ["Organization", "BeeOne Settings", "Bank Account", "Cash Box"]


def ensure_characteristic_chart():
    """Ensure Characteristic Chart record exists for Additional Attribute Kind."""
    try:
        from beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart as _ensure,
        )

        _ensure()
    except Exception:
        pass


def ensure_numbering_setting():
    """Override the platform Numbering Setting metadata (KOM-017)."""
    from beeone_app.company.doctype.numbering_setting.numbering_setting import ensure_fields

    ensure_fields()
    ensure_business_unit_catalog()
    ensure_print_format_fields()


def ensure_print_format_fields():
    """Make platform Print Format fit KOM-018: fields exist, defaults, permissions (idempotent)."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_field
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    required = {
        "doc_type": {"fieldtype": "Link", "options": "DocType", "label": "Document Type"},
        "html": {"fieldtype": "Code", "options": "Jinja", "label": "HTML"},
        "css": {"fieldtype": "Code", "options": "CSS", "label": "CSS"},
        "disabled": {"fieldtype": "Check", "label": "Disabled"},
        "default_print_language": {"fieldtype": "Link", "options": "Language", "label": "Default Print Language"},
        "margin_top": {"fieldtype": "Float", "label": "Top Margin (mm)"},
        "margin_bottom": {"fieldtype": "Float", "label": "Bottom Margin (mm)"},
        "margin_left": {"fieldtype": "Float", "label": "Left Margin (mm)"},
        "margin_right": {"fieldtype": "Float", "label": "Right Margin (mm)"},
        "font": {"fieldtype": "Data", "label": "Font"},
        "font_size": {"fieldtype": "Float", "label": "Font Size"},
        "pdf_generator": {"fieldtype": "Select", "options": "wkhtmltopdf\nchrome", "label": "PDF Generator"},
        "print_format_type": {"fieldtype": "Select", "options": "Jinja\nJS", "label": "Print Format Type"},
        "standard": {"fieldtype": "Select", "options": "No\nYes", "label": "Standard"},
    }
    meta = frappe.get_meta("Print Format")
    for fieldname, spec in required.items():
        if not meta.has_field(fieldname):
            create_custom_field("Print Format", {"fieldname": fieldname, **spec})

    make_property_setter("Print Format", "print_format_type", "default", "Jinja", "Text", validate_fields_for_doctype=False)
    make_property_setter("Print Format", "pdf_generator", "default", "chrome", "Text", validate_fields_for_doctype=False)

    wanted = [
        {"role": "All", "read": 1},
        {"role": ADMIN_ROLE, "read": 1, "write": 1, "create": 1, "delete": 1},
    ]
    for perm in wanted:
        if not frappe.db.exists("Role", perm["role"]):
            continue
        filters = {"parent": "Print Format", "role": perm["role"], "permlevel": 0}
        name = frappe.db.get_value("Custom DocPerm", filters)
        values = {k: v for k, v in perm.items() if k != "role"}
        if name:
            frappe.db.set_value("Custom DocPerm", name, values)
        else:
            frappe.get_doc({"doctype": "Custom DocPerm", "parent": "Print Format", "role": perm["role"], "permlevel": 0, **values}).insert(
                ignore_permissions=True
            )
    frappe.clear_cache(doctype="Print Format")


def ensure_currency_rate_register():
    """Register Currency Rate as a periodic information register (KOM-009)."""
    from beeone_app.company.doctype.currency_rate.currency_rate import on_doctype_update

    on_doctype_update()


def ensure_business_unit_catalog():
    """Register the Business Unit catalog: groups, no owner hierarchy (KOM-006)."""
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Business Unit"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Business Unit")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if not catalog.has_groups or catalog.has_owner_hierarchy:
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=1 and has_owner_hierarchy=0"
            )
        return

    frappe.get_doc(
        {"doctype": "Catalog", "catalog_doctype": "Business Unit", "has_groups": 1, "has_owner_hierarchy": 0}
    ).insert(ignore_permissions=True)


after_migrate = ensure_characteristic_chart

try:
    ensure_characteristic_chart()
except Exception:
    pass


EXTEND_CLASSES["User"] = "beeone_app.company.user_ext.User"

# KOM-043: Economic Activity checks on save
DOC_EVENTS = {
    **DOC_EVENTS,
    "Economic Activity": {
        "before_insert": "beeone_app.company.doctype.economic_activity.economic_activity_checks.check_required",
        "validate": "beeone_app.company.doctype.economic_activity.economic_activity_checks.validate",
    },
}

# KOM-170: Print Format behaviour (access rules, allowed Jinja names, hidden `standard`)
from beeone_app.company import print_format_ext as _print_format_ext  # noqa: E402
from beeone_app.company import print_format_form as _print_format_form  # noqa: E402,F401

DOC_EVENTS = {**globals().get("DOC_EVENTS", {}), **_print_format_ext.DOC_EVENTS}

_ensure_numbering_setting_170 = ensure_numbering_setting


def ensure_numbering_setting():
    _ensure_numbering_setting_170()
    _print_format_ext.ensure_behavior_properties()

# KOM-166: Numbering Setting checks on save (appended to the dict above, which this module rebinds)
DOC_EVENTS["Numbering Setting"] = {
    "validate": "beeone_app.company.doctype.numbering_setting.numbering_setting.validate",
}

# KOM-130: first Accounting Policy record for organizations without one
_ensure_numbering_setting_130 = ensure_numbering_setting


def ensure_numbering_setting():
    _ensure_numbering_setting_130()
    from beeone_app.company.policy import fill_missing_policies

    fill_missing_policies()

from beeone_app.company import user_form as _user_form  # noqa: E402,F401  (KOM-157)

# KOM-039: Bank checks on save and delete
DOC_EVENTS["Bank"] = {
    "validate": "beeone_app.company.doctype.bank.bank_checks.validate",
    "before_delete": "beeone_app.company.doctype.bank.bank_checks.before_delete",
}

# KOM-063: offer the first bank account / cash box of an organization as the main one
DOC_EVENTS["Bank Account"] = {
    "after_insert": "beeone_app.company.doctype.organization.organization_form.suggest_main_account",
}
DOC_EVENTS["Cash Box"] = {
    "after_insert": "beeone_app.company.doctype.organization.organization_form.suggest_main_cash_box",
}

# KOM-168: a rule with assigned numbers (a counter exists) is not deleted
DOC_EVENTS["Numbering Setting"]["on_trash"] = "beeone_app.company.numbering.check_rule_deletable"
# KOM-047: Currency Rate checks on save
DOC_EVENTS["Currency Rate"] = {
    "validate": "beeone_app.company.doctype.currency_rate.currency_rate_checks.validate",
}

BOOT = "beeone_app.company.settings.boot_options"

# KOM-159: roles only through access groups; a user without a group gets no_access_message in boot
BOOT = "beeone_app.company.user_roles.boot"

_ensure_numbering_setting_159 = ensure_numbering_setting


def ensure_numbering_setting():
    _ensure_numbering_setting_159()
    from beeone_app.company.user_roles import ensure_roles_not_copied

    ensure_roles_not_copied()

# KOM-040: exchange handlers
EXCHANGE_HANDLERS = {"bank_classifier": "beeone_app.company.exchange_handlers.bank_classifier"}

# KOM-160: tabs of the User form
_ensure_numbering_setting_160 = ensure_numbering_setting


def ensure_numbering_setting():
    _ensure_numbering_setting_160()
    from beeone_app.company.user_ext import ensure_user_tabs

    ensure_user_tabs()

# KOM-054: scheduled download of the NBU rates; the tick checks schedule_time and 08:30 itself
EXCHANGE_HANDLERS = {
    **EXCHANGE_HANDLERS,
    "currency_rate_import": "beeone_app.company.exchange_handlers.currency_rate_import",
}
SCHEDULED_JOBS = [
    *globals().get("SCHEDULED_JOBS", []),
    {"cron": "* * * * *", "method": "beeone_app.company.doctype.currency_rate_import.scheduled_import.run_due"},
]

# KOM-164: settings record of a new user; the reading cache is dropped on every write of User Default
DOC_EVENTS["User"] = {"after_insert": "beeone_app.company.user_defaults.ensure_for_new_user"}
DOC_EVENTS["User Default"] = {
    "on_update": "beeone_app.company.user_defaults.clear_cache",
    "on_trash": "beeone_app.company.user_defaults.clear_cache",
}

MOVEMENT_EXTENDERS = ["beeone_app.company.doctype.opening_balance_entry.opening_balance_posting.extend_movements"]
