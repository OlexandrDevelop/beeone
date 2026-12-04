import json

from frappe.utils import flt
from beeone_app.tax_reporting.forms import common as c


def rows(codes):
    return c.COLUMNS, [c.line(code, title, 0) for code, title in codes]


def appendix_rows(filters, code):
    return [{"code": code, "line_no": 1, "data": json.dumps({}, ensure_ascii=False)}]


def controls():
    return [c.check("MANUAL-1", "Показники введено вручну", False,
                    "Облік об'єктів цього податку не ведеться: введіть показники додатків", warning=True)]


def value(data):
    for key in ("tax_amount", "sum_tax", "tax_sum", "amount", "tax", "сума_податку"):
        if data.get(key) not in (None, ""):
            return flt(data[key])
    return 0
