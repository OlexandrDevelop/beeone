"""«Податкова декларація про майновий стан і доходи» — the form HiveFirm draws itself (1С has no blank of it): _html_forms.property_income."""

from hivefirm.tax_reporting.blanks.forms import _html_forms


def pages(doc, head):
    return [_html_forms.property_income(doc)]
