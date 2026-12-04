from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "РОЗДРІБНА ТОРГІВЛЯ", "№ 3-торг (квартальна)",
                                            "наказ Держстату від 10.04.2024 № 111", "не пізніше 25-го числа", "квартал")]
