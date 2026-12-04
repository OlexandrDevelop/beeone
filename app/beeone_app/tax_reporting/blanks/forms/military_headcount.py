from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.military_headcount(doc)]
