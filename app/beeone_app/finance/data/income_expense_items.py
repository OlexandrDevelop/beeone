# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Income Expense Items (FIN-530)."""

INCOME_ACCOUNT = "60"
EXPENSE_ACCOUNT = "70"

EXPENSE_ELEMENTS = [
    "Матеріальні затрати",
    "Оплата праці",
    "Відрахування на соціальні заходи",
    "Амортизація",
    "Інші операційні витрати",
]

_OTHER_ELEMENT = "Інші операційні витрати"

# (predefined_id, title, item_kind, expense_class, expense_element)
PREDEFINED = [
    ("sales_revenue", "Виручка від реалізації", "income", None, None),
    ("other_income", "Інші доходи", "income", None, None),
    ("charity_aid", "Благодійна допомога", "income", None, None),
    ("payable_write_off_income", "Списана кредиторська заборгованість", "income", None, None),
    ("surplus_income", "Лишки при інвентаризації", "income", None, None),
    ("exchange_gain", "Курсові різниці (дохід)", "income", None, None),
    ("commission_income", "Комісійна винагорода (дохід)", "income", None, None),
    ("cost_of_goods", "Собівартість реалізації", "expense", "cost_of_goods", None),
    ("cost_of_assets_sold", "Собівартість реалізованих необоротних активів", "expense", "other", None),
    ("asset_write_off", "Списання необоротних активів", "expense", "other", None),
    ("depreciation", "Амортизація", "expense", "indirect", "Амортизація"),
    ("bank_services", "Банківські послуги", "expense", "indirect", _OTHER_ELEMENT),
    ("loan_interest", "Відсотки за кредитом", "expense", "other", None),
    ("bad_debt", "Безнадійна дебіторська заборгованість", "expense", "other", None),
    ("shortage", "Нестачі і втрати", "expense", "other", None),
    ("acquirer_commission", "Комісія еквайра", "expense", "indirect", _OTHER_ELEMENT),
    ("commission_expense", "Комісійна винагорода (витрата)", "expense", "indirect", _OTHER_ELEMENT),
    ("materials", "Матеріали", "expense", "direct", "Матеріальні затрати"),
    ("payroll", "Оплата праці", "expense", "direct", "Оплата праці"),
    ("social_contributions", "Відрахування на соціальні заходи", "expense", "direct",
     "Відрахування на соціальні заходи"),
    ("other_expenses", "Інші витрати", "expense", "indirect", _OTHER_ELEMENT),
    ("exchange_loss", "Курсові різниці (витрата)", "expense", "exchange_difference", None),
]

# New accounting areas (T-2284, FIN-540): lease, workwear, toll processing, provisions, revaluation.
# "other_income" ("Інші доходи") is the pre-existing item of the docs; "Інші операційні доходи" is its own item.
PREDEFINED_T2284 = [
    ("rent", "Оренда", "expense", "indirect", _OTHER_ELEMENT),
    ("workwear", "Спецодяг і МШП", "expense", "indirect", "Матеріальні затрати"),
    ("toll_processing", "Давальницька переробка", "expense", "direct", _OTHER_ELEMENT),
    ("warranty_obligations", "Гарантійні зобов'язання", "expense", "other", None),
    ("asset_revaluation_income", "Дооцінка необоротних активів", "income", None, None),
    ("other_operating_income", "Інші операційні доходи", "income", None, None),
]

PREDEFINED += PREDEFINED_T2284

# T-2788: the delivery section (docs/доставка/гроші-і-проводки.md, М4, М5)
PREDEFINED_T2788 = [
    ("delivery_transport", "Транспортні послуги (доставка покупцям)", "expense", "indirect", _OTHER_ELEMENT),
    ("transfer_commission", "Комісія за грошовий переказ", "expense", "indirect", _OTHER_ELEMENT),
]

PREDEFINED += PREDEFINED_T2788

