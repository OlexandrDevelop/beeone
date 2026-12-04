from beeone_app.tax_reporting.forms import _manual_declarations as m

LINES = [("04", "Податкові зобов'язання"), ("041", "Надра"), ("042", "Вода")]


def execute(filters=None):
    return m.rows(LINES)


def appendix_rows(filters):
    return {code: m.appendix_rows(filters, code) for code in ("Д1", "Д5")}


def run_controls(filters=None):
    return m.controls()
