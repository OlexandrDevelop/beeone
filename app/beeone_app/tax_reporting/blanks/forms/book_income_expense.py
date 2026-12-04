"""типова форма обліку доходів і витрат (наказ Мінфіну від 13.05.2021 № 261) — the form HiveFirm draws after the approved text (_official_forms.income_expense_book)."""

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.income_expense_book(doc)]
