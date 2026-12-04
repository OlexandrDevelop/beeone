"""№ 1-ціни (пром) (місячна) (наказ Держстату від 28.03.2024 № 66) — the form HiveFirm draws after the approved text (_official_forms.prices_industry)."""

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.prices_industry(doc)]
