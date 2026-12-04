"""№ 1-підприємництво (річна) «Структурне обстеження підприємства» (наказ Держстату від 20.06.2025 № 96) — the form HiveFirm draws after the approved text (_official_forms.enterprise_annual)."""

from beeone_app.tax_reporting.blanks.forms import _official_forms


def pages(doc, head):
    return [_official_forms.enterprise_annual(doc)]
