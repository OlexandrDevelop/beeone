from beeone_app.tax_reporting.forms.local_taxes import execute as _execute, appendix_rows as _appendix_rows


def execute(filters=None):
    return _execute({**(filters or {}), "object_kind": "real_estate"})


def run_controls(filters):
    return []


def appendix_rows(filters):
    return _appendix_rows(filters, "real_estate")
