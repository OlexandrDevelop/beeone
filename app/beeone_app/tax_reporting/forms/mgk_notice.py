from beeone_app.tax_reporting.forms import common as c


def execute(filters=None):
    return c.COLUMNS, [c.line(code, title, 0) for code, title in (
        ("01", "Назва групи"), ("02", "Материнська компанія"), ("03", "Країна"), ("04", "Роль організації"))]


def run_controls(filters):
    return [c.check("МГК-1", "Показники введено вручну", False,
                    "Введіть відомості про групу, материнську компанію, країну та роль", warning=True)]
