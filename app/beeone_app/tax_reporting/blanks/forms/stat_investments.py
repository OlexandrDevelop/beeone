from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "КАПІТАЛЬНІ ІНВЕСТИЦІЇ", "№ 2-інвестиції (квартальна)",
                                            "наказ Держстату від 01.04.2024 № 76", "не пізніше 20-го числа", "квартал")]
