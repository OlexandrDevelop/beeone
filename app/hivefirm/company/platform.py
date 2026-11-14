DESK = {
    "Компанія": ["Currency", "Economic Activity"],
    "Адміністрування": ["Additional Attribute Kind"],
}

EXTEND_CLASSES = {
    "Currency": "hivefirm.company.doctype.currency.Currency",
}


def ensure_characteristic_chart():
    """Ensure Characteristic Chart record exists for Additional Attribute Kind."""
    try:
        from hivefirm.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart as _ensure,
        )

        _ensure()
    except Exception:
        pass


after_migrate = ensure_characteristic_chart

try:
    ensure_characteristic_chart()
except Exception:
    pass
