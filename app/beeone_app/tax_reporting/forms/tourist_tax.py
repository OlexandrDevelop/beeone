from beeone_app.tax_reporting.forms import _manual_declarations as m

LINES = [("08", "Податкові зобов'язання за ставкою"), ("09", "Кількість ночівель"),
         ("010", "Сума туристичного збору")]


def execute(filters=None):
    return m.rows(LINES)


def appendix_rows(filters):
    return {"Д": m.appendix_rows(filters, "Д")}


def run_controls(filters=None):
    return m.controls()
