from beeone_app.tax_reporting.blanks.forms import _official_forms

def pages(doc, head):
    return [_official_forms.statistics_2026(doc, "ЗВІТ ПРО ЗАБОРГОВАНІСТЬ ІЗ ОПЛАТИ ПРАЦІ", "№ 3-борг (місячна)",
                                            "наказ Держстату від 15.04.2024 № 115", "не пізніше 3-го числа", "місяць")]
