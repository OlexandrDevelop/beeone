from beeone_app.tax_reporting.forms import _manual_declarations as m

LINES = [("041", "Викиди в атмосферне повітря"), ("042", "Скиди у водні об'єкти"),
         ("043", "Розміщення відходів"), ("044", "Податкові зобов'язання")]


def execute(filters=None):
    return m.rows(LINES)


def appendix_rows(filters):
    return {code: m.appendix_rows(filters, code) for code in ("Д1", "Д2", "Д3")}


def run_controls(filters=None):
    return m.controls()
