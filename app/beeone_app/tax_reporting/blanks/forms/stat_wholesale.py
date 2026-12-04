from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "ОПТОВИЙ ТОВАРООБОРОТ", "№ 1-опт (квартальна)",
                                            "наказ Держстату від 10.04.2024 № 110", "не пізніше 22-го числа", "квартал")]
