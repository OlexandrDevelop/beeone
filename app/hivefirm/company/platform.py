import frappe

DESK = {
    "Компанія": ["Currency", "Economic Activity", {"doctype": "Organization", "subsection": "Організації, підрозділи, склади"}],
    "Адміністрування": ["Additional Attribute Kind", "Additional Attribute", "Numbering Setting"],
}

EXTEND_CLASSES = {
    "Currency": "hivefirm.company.doctype.currency.Currency",
}

CHANGE_LOG = ["Organization"]


def ensure_characteristic_chart():
    """Ensure Characteristic Chart record exists for Additional Attribute Kind."""
    try:
        from hivefirm.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart as _ensure,
        )

        _ensure()
    except Exception:
        pass


def ensure_numbering_setting():
    """Override the platform Numbering Setting metadata (KOM-017)."""
    from hivefirm.company.doctype.numbering_setting.numbering_setting import ensure_fields

    ensure_fields()


def after_migrate():
    ensure_characteristic_chart()
    ensure_numbering_setting()

try:
    ensure_characteristic_chart()
except Exception:
    pass

try:
    ensure_numbering_setting()
    frappe.db.commit()
except Exception:
    pass
