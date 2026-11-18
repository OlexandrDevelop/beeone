"""Profit And Loss indicators and periodicity (FIN-365): share of income, gross profit, net result, margin, period columns."""

from decimal import ROUND_HALF_UP, Decimal

from frappe import _

from hivefirm.finance.report.profit_and_loss.calc import calculate_periods, period_parts

AMOUNT_PRECISION = 2
PERCENT_PRECISION = 1
INDICATORS = ("amount", "share", "gross_profit", "net_result", "margin")


def percent(part, whole):
    """part / whole in percent, half up to 0.1; None when there is no income."""
    if not whole:
        return None
    ratio = Decimal(str(part)) / Decimal(str(whole)) * 100
    return float(ratio.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def apply_indicators(rows):
    """Share of the block income on the article rows, margin on «Валовий прибуток»; none on the total rows (FIN-365).

    A block starts at a business line row (or «Усього»); its income is the amount of the group «Доходи».
    """
    income = 0
    for row in rows:
        if row.get("is_line_row"):
            income = 0
        elif row.get("is_group_row") and row.get("result_group") == "income":
            income = row["amount"]
        if row.get("is_total"):
            row["share"] = None
            row["margin"] = percent(row["gross_profit"], income) if "gross_profit" in row else None
            if row.get("amount", 0) < 0:
                row["negative"] = 1
        elif row.get("income_expense_item"):
            row["share"] = percent(row["amount"], income)
    return rows


def row_key(row):
    return (row.get("business_line"), row.get("result_group"), row.get("income_expense_item"), row["row_label"], row.get("indent"))


def get_columns(filters):
    columns = [{"fieldname": "row_label", "label": _("Стаття"), "fieldtype": "Data", "width": 260}]
    for key, label, _from, _to in period_parts(filters):
        columns += [
            {"fieldname": f"period_{key}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130},
            {"fieldname": f"share_{key}", "label": f"{label}, %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 100},
            {"fieldname": f"margin_{key}", "label": f"{label}, {_('рентабельність')} %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 100},
        ]
    columns += [
        {"fieldname": "total", "label": _("Всього"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "amount", "label": _("Сума"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "share", "label": _("% від доходів"), "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 120},
        {"fieldname": "gross_profit", "label": _("Валовий прибуток"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "net_result", "label": _("Чистий результат"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "margin", "label": _("Рентабельність, %"), "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 110},
    ]
    return columns


def build_data(filters):
    """Rows of the whole range («Всього» and the indicators) with the values of every period beside."""
    from hivefirm.finance.report.profit_and_loss.layout import build_rows

    per_period = {key: apply_indicators(build_rows(lines)) for key, lines in calculate_periods(filters).items()}
    data = [dict(row, total=row.get("amount")) for row in per_period.pop("total")]
    index = {row_key(row): row for row in data}
    for key, rows in per_period.items():
        for row in rows:
            target = index.get(row_key(row))
            if target is None:  # an article that nets out in the whole range but not in this period
                target = index[row_key(row)] = dict(row_label=row["row_label"], indent=row.get("indent"))
                data.append(target)
            target[f"period_{key}"] = row.get("amount")
            target[f"share_{key}"] = row.get("share")
            target[f"margin_{key}"] = row.get("margin")
            if row.get("negative"):
                target[f"negative_{key}"] = 1
    return data
