"""«Звіт РРО» — the form HiveFirm draws itself (1С has no blank of it): _html_forms.retail_report."""

from hivefirm.tax_reporting.blanks.forms import _html_forms


def pages(doc, head):
    return [_html_forms.retail_report(doc)]
