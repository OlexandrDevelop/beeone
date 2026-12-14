# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Предвизначені види субконто (docs/бухоблік/види-субконто.md)."""

# Документи, що пишуть у регістри розрахунків з покупцями і постачальниками.
SETTLEMENT_DOCTYPES = [
    "Sales Shipment",
    "Service Act",
    "Customer Return",
    "Commission Agent Report",
    "Purchase Receipt",
    "Landed Cost",
    "Supplier Return",
    "Consignor Report",
    "Cash Receipt",
    "Cash Payment",
    "Bank Receipt",
    "Bank Payment",
    "Card Payment",
    "Expense Report",
    "Other Expenses",
    "Debt Offset",
    "Debt Adjustment",
    "Opening Balance Entry",
    # T-2267: the documents of the retail and the VAT subsystems that are the settlement document of 643 / 644
    "Retail Sales Report Doc",
    "POS Return",
    "Tax Invoice",
    "Tax Invoice Adjustment",
    "Incoming Tax Invoice",
    # T-2532: the leases, the tolling, the returnable packaging and the customs are settlement documents too (ФЛ-2, ОР-3/4,
    # ПЕР-2/3, ДЗ-2/3, ТР-3/4, МДІ-2)
    "Leased Asset Receipt",
    "Rent Accrual",
    "Processor Report",
    "Toller Report",
    "Packaging Return",
    "Customs Import Declaration",
    # T-2788: the advance of an order paid by cash on delivery has the waybill as its settlement document (ЕН-2)
    "Express Waybill",
    # T-2867: the prepayment of services of several periods (69) and the revenue by the degree of completion
    "Deferred Income",
    "Revenue Recognition",
]

CASH_BOX_DOCTYPES = ["Cash Box", "POS Register"]

# Документи, що відкривають партію запасів бухобліку (субконто «Партії», як «Партии» 1С УТП): Дт рахунку запасів із
# кількістю (docs/бухоблік/партії-запасів-бухобліку.md). «Додаткові витрати» партії не відкривають — додають вартість
# партії своєї прибуткової накладної; переміщення зберігає партію.
BATCH_DOCTYPES = [
    "Purchase Receipt",
    "Stock Surplus",
    "Opening Balance Entry",
    "Production",
    "Customer Return",
    "POS Return",
    "Retail Sales Report Doc",
    "Expense Report",
    "Customs Import Declaration",
    "Processor Report",
    "Toller Report",
    "Packaging Return",
    "Special Wear Return",
    "Stock Transfer",
    "Ledger Operation",
]

# Рахунки запасів із субконто «Партії» (як у плані рахунків 1С УТП); субконто додається після наявних
BATCH_ACCOUNTS = ("024", "201", "203", "204", "206", "207", "209", "22", "221", "26", "281", "282", "283", "284")

# код, найменування (uk), reference_doctype, is_dynamic, allowed_doctypes
PREDEFINED_SUBCONTO_KINDS = [
    ("counterparty", "Контрагенти", "Counterparty", 0, []),
    ("contract", "Договори", "Counterparty Contract", 0, []),
    ("settlement_document", "Документи розрахунків з контрагентами", None, 1, SETTLEMENT_DOCTYPES),
    ("item", "Номенклатура", "Item", 0, []),
    ("item_category", "Номенклатурні групи", "Item Category", 0, []),
    ("warehouse", "Склади", "Business Unit", 0, []),
    ("department", "Підрозділи", "Business Unit", 0, []),
    ("cash_box", "Каси", None, 1, CASH_BOX_DOCTYPES),
    ("bank_account", "Банківські рахунки", "Bank Account", 0, []),
    ("cash_flow_item", "Статті руху грошових коштів", "Cash Flow Item", 0, []),
    ("income_expense_item", "Статті доходів і витрат", "Income Expense Item", 0, []),
    ("employee", "Працівники", "Employee", 0, []),
    ("earning_kind", "Види нарахувань і утримань", "Earning Deduction Kind", 0, []),
    ("fixed_asset", "Необоротні активи", "Fixed Asset", 0, []),
    ("tax_kind", "Податки і збори", "Tax Kind", 0, []),
    ("batch", "Партії", None, 1, BATCH_DOCTYPES),
]
