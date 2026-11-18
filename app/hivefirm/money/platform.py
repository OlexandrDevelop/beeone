POSTED_EDITABLE = ["Cash Payment", "Cash Receipt", "Bank Payment", "Bank Receipt", "Card Payment", "Payment Request", "Expense Report"]
DESK = {
    "money": [
        "Cash Flow Item",
        {"doctype": "Cash Payment", "subsection": "Каса"},
        {"doctype": "Cash Receipt", "subsection": "Каса"},
        {"doctype": "Cash Limit", "subsection": "Каса"},
        {"doctype": "Acquiring Terminal", "subsection": "Платіжні картки"},
        {"doctype": "Cash Balance", "subsection": "Каса", "column": "reps"},
        {"doctype": "Cash Balance Report", "subsection": "Каса", "column": "reps"},
        {"doctype": "Expense Report", "subsection": "Підзвітні особи", "functional_option": "use_advance_holders"},
        {"doctype": "Advance Holder Settlements", "subsection": "Підзвітні особи", "column": "reps", "functional_option": "use_advance_holders"},
        {"doctype": "Acquiring Settlements", "subsection": "Платіжні картки", "column": "reps", "functional_option": "use_acquiring"},
        {"doctype": "Bank Statement Line", "subsection": "Банк"},
        {"doctype": "Payment Calendar", "subsection": "Платіжний календар"},
        {"doctype": "Bank Payment", "subsection": "Банк"},
        {"doctype": "Bank Receipt", "subsection": "Банк"},
        {"doctype": "Payment Order", "subsection": "Банк"},
        {"doctype": "Card Payment", "subsection": "Платіжні картки", "functional_option": "use_acquiring"},
        {"doctype": "Bank Exchange", "type": "page", "target": "bank_exchange", "functional_option": "use_bank_exchange", "subsection": "Банк"},
        {"doctype": "Payment Request", "subsection": "Платіжний календар"},
    ],
}

# GRO-266: Acquiring Terminal is accessible only when use_acquiring is enabled.
for _item in DESK.get("money", []):
    if isinstance(_item, dict) and _item.get("doctype") == "Acquiring Terminal":
        _item["functional_option"] = "use_acquiring"

# GRO-283: statement format handlers of the bank exchange (hook beeone_exchange_handlers).
from hivefirm.money.bank_exchange.handlers import EXCHANGE_HANDLERS  # noqa: E402

# GRO-284: file parsers (iBank2, general) replace the stubs in the registry of GRO-283.
import hivefirm.money.bank_exchange.parsers  # noqa: E402,F401

# GRO-285: API parsers (privat24, monobank), Monobank rate limit and the scheduled `refresh_status` of the bank exchange.
from hivefirm.money.bank_exchange import rate_limit as _bank_rate_limit  # noqa: E402

_bank_rate_limit.register()
EXCHANGE_HANDLERS = {**EXCHANGE_HANDLERS, "bank_exchange": "hivefirm.money.bank_exchange.refresh_status.handler"}
