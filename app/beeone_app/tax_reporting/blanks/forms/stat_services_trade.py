from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "ПОСЛУГИ ЗОВНІШНЬОЕКОНОМІЧНОЇ ДІЯЛЬНОСТІ", "№ 9-ЗЕЗ (квартальна)",
                                            "наказ Держстату від 23.04.2024 № 132", "не пізніше 40-го числа", "квартал")]
