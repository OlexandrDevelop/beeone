from beeone_app.tax_reporting.forms.statistics_2026 import execute as _execute, controls

def execute(filters=None): return _execute("stat_wage_debt", filters)
def run_controls(filters=None): return controls("stat_wage_debt", filters)
