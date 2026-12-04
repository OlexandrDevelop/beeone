"""облік доходів платника єдиного податку в довільній формі (форма книги скасована з 01.01.2021) — the form HiveFirm draws after the approved text (_official_forms.income_book)."""

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.income_book(doc)]
