# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registry of the widgets, indicators and variants of the Manager Dashboard (docs/компанія/монітор-керівника.md)."""

from __future__ import annotations

from collections.abc import Callable

from beeone_app.company.dashboard import widgets_money, widgets_result, widgets_sales

BLOCKS = {
    "money": "Гроші і розрахунки",
    "sales": "Продажі",
    "stock_result": "Запаси і результат",
}

# Ordered dict id -> widget description; the widgets of KOM-178…KOM-180 call register_widget.
WIDGETS: dict[str, dict] = {}


def register_widget(
    id: str,
    block: str,
    title: str,
    source: str,
    condition: str | None = None,
    drilldown: str | None = None,
    compute: Callable[[dict], dict] | None = None,
) -> dict:
    """Register (or replace in place) a widget; `compute(params)` is added by the widget tasks."""
    widget = {
        "id": id,
        "block": block,
        "title": title,
        "source": source,
        "condition": condition,
        "drilldown": drilldown,
        "compute": compute,
    }
    WIDGETS[id] = widget
    return widget


register_widget("cash", "money", "Гроші", "Грошові кошти", None, "Грошові кошти", widgets_money.compute_cash)
register_widget("receivables", "money", "Нам винні (покупці)", "Розрахунки з покупцями", None, "Розрахунки з покупцями", widgets_money.compute_receivables)
register_widget("payables", "money", "Ми винні (постачальникам)", "Розрахунки з постачальниками", None, "Розрахунки з постачальниками", widgets_money.compute_payables)
register_widget("sales", "sales", "Продажі", "Продажі", None, "Продажі", widgets_sales.compute_sales)
register_widget("sales_trend", "sales", "Динаміка продажів", "Продажі", None, "Продажі", widgets_sales.compute_sales_trend)
register_widget("orders", "sales", "Замовлення покупців", "Замовлення покупців", None, "Customer Order", widgets_sales.compute_orders)
register_widget("stock", "stock_result", "Запаси", "Запаси на складах", "default_warehouse", "Залишки запасів", widgets_result.compute_stock)
register_widget("income_expense", "stock_result", "Дохід-витрати", "Управлінський регістр", "use_cash_basis_reporting", None, widgets_result.compute_income_expense)
register_widget("cash_gaps", "stock_result", "Касові розриви", "Платіжний календар", "plan_payment_in_orders", None, widgets_result.compute_cash_gaps)

# Indicators (columns): id -> (title, format)
SUM_FORMAT = "# ##0,00"
COUNT_FORMAT = "# ##0"
CHANGE_FORMAT = "+0,0 %"

INDICATORS: dict[str, dict] = {
    "cash_balance": {"title": "Залишок грошей", "format": SUM_FORMAT},
    "receivable_balance": {"title": "Борг покупців", "format": SUM_FORMAT},
    "receivable_overdue": {"title": "Прострочений борг", "format": SUM_FORMAT},
    "payable_balance": {"title": "Борг постачальникам", "format": SUM_FORMAT},
    "revenue": {"title": "Виручка", "format": SUM_FORMAT},
    "sales_count": {"title": "Кількість продажів", "format": COUNT_FORMAT},
    "avg_check": {"title": "Середній чек", "format": SUM_FORMAT},
    "change_percent": {"title": "Зміна до попереднього", "format": CHANGE_FORMAT},
    "stock_cost": {"title": "Запаси в собівартості", "format": SUM_FORMAT},
    "open_orders": {"title": "Відкриті замовлення", "format": COUNT_FORMAT},
}

# Report variants; widgets=None means all available widgets.
VARIANTS: dict[str, dict] = {
    "main": {"title": "Монітор керівника", "widgets": None},
    "money_debts": {"title": "Гроші і борги", "widgets": ["cash", "receivables", "payables"]},
    "sales": {"title": "Продажі", "widgets": ["sales", "sales_trend", "orders"]},
}


def widgets_in_order() -> list[dict]:
    """Widgets grouped by block in the order of BLOCKS, keeping registration order inside a block."""
    return [w for block in BLOCKS for w in WIDGETS.values() if w["block"] == block]
