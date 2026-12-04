from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "ВИКОРИСТАННЯ ІКТ", "№ 1-ІКТ (річна)",
                                            "форма державного статистичного спостереження", "не пізніше 90-го дня", "рік")]
