"""податкова декларація про майновий стан і доходи з додатком Ф2 (наказ Мінфіну від 02.10.2015 № 859 у редакції від 19.08.2025) — the form HiveFirm draws after the approved text (_official_forms.property_income)."""

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.property_income(doc)]
