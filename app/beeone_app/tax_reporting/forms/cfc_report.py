from beeone_app.tax_reporting.forms import common as c


def execute(filters=None):
    return c.COLUMNS, [c.line(code, title, 0) for code, title in (
        ("01", "КІК"), ("02", "Країна"), ("03", "Частка"), ("04", "Скоригований прибуток"))]


def run_controls(filters):
    return [c.check("КІК-1", "Показники введено вручну", False,
                    "Введіть дані про контрольовану іноземну компанію", warning=True)]
