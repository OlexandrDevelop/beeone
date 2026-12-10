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
        {"doctype": "Loans Report", "subsection": "Кредити і позики", "column": "reps"},
        {"doctype": "Expense Report", "subsection": "Підзвітні особи", "functional_option": "use_advance_holders"},
        {"doctype": "Advance Holder Settlements", "subsection": "Підзвітні особи", "column": "reps", "functional_option": "use_advance_holders"},
        {"doctype": "Acquiring Settlements", "subsection": "Платіжні картки", "column": "reps", "functional_option": "use_acquiring"},
        {"doctype": "Bank Statement", "type": "page", "target": "bank_statement", "subsection": "Банк", "column": "docs"},
        {"doctype": "Bank Statement Line", "subsection": "Банк"},
        {"doctype": "Payment Calendar", "subsection": "Платіжний календар"},
        {"doctype": "Bank Payment", "subsection": "Банк"},
        {"doctype": "Bank Receipt", "subsection": "Банк"},
        {"doctype": "Payment Order", "subsection": "Банк"},
        {"doctype": "Card Payment", "subsection": "Платіжні картки", "functional_option": "use_acquiring"},
        {"doctype": "Bank Exchange", "type": "page", "target": "bank_exchange", "functional_option": "use_bank_exchange", "subsection": "Банк"},
        {"doctype": "Payment Request", "subsection": "Платіжний календар"},
        {"doctype": "Recurring Payment", "subsection": "Платіжний календар"},
        {"doctype": "Cash Forecast Settings", "subsection": "Платіжний календар"},
    ],
}

# GRO-266: Acquiring Terminal is accessible only when use_acquiring is enabled.
for _item in DESK.get("money", []):
    if isinstance(_item, dict) and _item.get("doctype") == "Acquiring Terminal":
        _item["functional_option"] = "use_acquiring"

# GRO-283: statement format handlers of the bank exchange (hook beeone_exchange_handlers).
from beeone_app.money.bank_exchange.handlers import EXCHANGE_HANDLERS  # noqa: E402

# GRO-284: file parsers (iBank2, general) replace the stubs in the registry of GRO-283.
import beeone_app.money.bank_exchange.parsers  # noqa: E402,F401

# GRO-285: API parsers (privat24, monobank), Monobank rate limit and the scheduled `refresh_status` of the bank exchange.
from beeone_app.money.bank_exchange import rate_limit as _bank_rate_limit  # noqa: E402

_bank_rate_limit.register()
EXCHANGE_HANDLERS = {**EXCHANGE_HANDLERS, "bank_exchange": "beeone_app.money.bank_exchange.refresh_status.handler"}

# GRO-234: Payment Request states and commands (docs/гроші/заявка-на-витрачання-коштів.md, «Статуси»);
# the checks and the commands are in beeone_app.money.doctype.payment_request.payment_request.
_HEAD = "Керівник"
STATUS_MACHINES = {
    "Payment Request": {
        "field": "approval_state",
        "transitions": {
            ("draft", "pending"): {"command": "Подати на погодження", "roles": ["Ініціатор", "Бухгалтер-обліковець", _HEAD]},
            ("pending", "approved"): {"command": "Погодити", "roles": [_HEAD]},
            ("pending", "rejected"): {"command": "Відхилити", "roles": [_HEAD]},
            ("approved", "draft"): {"command": "Скасувати погодження", "roles": [_HEAD]},
            ("rejected", "draft"): {"command": "Повернути в чернетку", "roles": ["Ініціатор"]},
            ("approved", "paid"): {"command": None, "roles": [], "system": True},
            ("paid", "approved"): {"command": None, "roles": [], "system": True},
        },
        "commands": {
            "draft": ["Подати на погодження"],
            "pending": ["Погодити", "Відхилити"],
            "approved": ["Скасувати погодження"],
            "rejected": ["Повернути в чернетку"],
            "paid": [],
        },
    },
}

# Create a Payment Request on the basis of a posted Supplier Invoice for Payment, Supplier Order, Purchase Receipt (GRO-237).
from beeone_app.money.basis import basis_entries  # noqa: E402

BASIS = basis_entries()

# GRO-171: Bank Payment on the basis of Payment Order, Supplier Invoice for Payment, Supplier Order, Purchase Receipt,
# Payment Request, Customer Return; Bank Receipt on the basis of Bank Payment.
from beeone_app.money.doctype.bank_payment.bank_payment import basis_entries as _bank_payment_basis  # noqa: E402

BASIS = BASIS + _bank_payment_basis()

# GRO-133: Cash Payment on the basis of Supplier Invoice for Payment, Supplier Order, Purchase Receipt, Payment Request,
# Customer Return, Cash Receipt (the payout of a Payroll Statement is registered by beeone_app.payroll).
from beeone_app.money.basis import cash_payment_basis_entries  # noqa: E402

BASIS = BASIS + cash_payment_basis_entries()

# GRO-208: Payment Order on the basis of Supplier Invoice for Payment, Purchase Receipt, Supplier Order, Payment Request,
# Payroll Statement (Payment Order → Bank Payment is registered above, GRO-171).
from beeone_app.money.doctype.payment_order.payment_order_basis import basis_entries as _payment_order_basis  # noqa: E402

BASIS = BASIS + _payment_order_basis()

# GRO-207: Payment Order states and commands (docs/гроші/платіжне-доручення.md, «Статуси»);
# the checks and the commands are in beeone_app.money.doctype.payment_order.payment_order.
_ACCOUNTANT = "Бухгалтер-обліковець"
STATUS_MACHINES["Payment Order"] = {
    "field": "order_state",
    "transitions": {
        ("prepared", "sent"): {"command": "Передати в банк", "roles": [_ACCOUNTANT, _HEAD]},
        ("sent", "prepared"): {"command": "Повернути", "roles": [_ACCOUNTANT, _HEAD]},
        ("rejected", "prepared"): {"command": "Повернути", "roles": [_ACCOUNTANT, _HEAD]},
        ("sent", "rejected"): {"command": None, "roles": [], "system": True},
        ("sent", "paid"): {"command": None, "roles": [], "system": True},
        # the cancellation of the linked Bank Payment (GRO-172) returns the order to the state before the payment
        ("paid", "sent"): {"command": None, "roles": [], "system": True},
    },
    "commands": {
        "prepared": ["Передати в банк"],
        "sent": ["Повернути"],
        "rejected": ["Повернути"],
        "paid": [],
    },
}

# GRO-134: Cash Payment → Cash Receipt (supplier payment), Cash Payment → Expense Report (advance issue).
from beeone_app.money.basis import cash_payment_outgoing_basis_entries  # noqa: E402

BASIS = BASIS + cash_payment_outgoing_basis_entries()

# GRO-236: posting, cancelling and editing in place of the payments recalculate paid_amount of their requests (A1).
_PAID = "beeone_app.money.doctype.payment_request.payment_request_paid"
DOC_EVENTS = {
    _doctype: {
        "on_submit": f"{_PAID}.on_submit",
        "on_cancel": f"{_PAID}.on_cancel",
        "on_update_after_submit": f"{_PAID}.on_update_after_submit",
    }
    for _doctype in ("Cash Payment", "Bank Payment")
}

# GRO-225: Card Payment on the basis of Customer Order, Sales Invoice for Payment, Sales Shipment, Customer Return;
# Bank Receipt («Від еквайрера») on the basis of Card Payment.
from beeone_app.money.doctype.card_payment.card_payment_basis import basis_entries as _card_payment_basis  # noqa: E402

BASIS = BASIS + _card_payment_basis()

# GRO-114: the Cash Receipt → Cash Payment entry (GRO-133) is served by beeone_app.money.doctype.cash_receipt.basis;
# the entry is re-pointed, not duplicated: a second one would give two buttons.
from beeone_app.money.doctype.cash_receipt.basis import NEW_METHOD as _CASH_RECEIPT_OUT_METHOD  # noqa: E402

for _entry in BASIS:
    if _entry.get("source") == "Cash Receipt" and _entry.get("target") == "Cash Payment":
        _entry["method"] = _CASH_RECEIPT_OUT_METHOD
        _entry["args"] = {"source": "{name}"}

# GRO-238: the three payment documents of a Payment Request are offered only for an approved request.
for _entry in BASIS:
    if _entry.get("source") == "Payment Request" and _entry.get("target") in ("Bank Payment", "Payment Order"):
        _entry["when"] = {"approval_state": "approved"}

# GRO-115: Cash Receipt on the basis of Customer Order, Sales Invoice for Payment, Sales Shipment, Service Act,
# Supplier Return, Expense Report.
from beeone_app.money.doctype.cash_receipt.basis import receipt_basis_entries as _cash_receipt_basis  # noqa: E402

BASIS = BASIS + _cash_receipt_basis()

# GRO-193: Expense Report → Cash Receipt (remainder; re-points the GRO-115 entry to the method with the spec texts) and
# Expense Report → Cash Payment (overspend).
from beeone_app.money.basis import expense_report_basis_entries  # noqa: E402

BASIS = [_e for _e in BASIS if not (_e.get("source") == "Expense Report" and _e.get("target") == "Cash Receipt")]
BASIS = BASIS + expense_report_basis_entries()

# GRO-151: Bank Receipt on the basis of Customer Order, Sales Invoice for Payment, Sales Shipment, Service Act,
# Cash Payment «Здача в банк»; Bank Receipt → Bank Payment (refund). The Cash Payment created by a service withdrawal
# is followed by the Bank Receipt «Інкасація».
from beeone_app.money.doctype.bank_receipt.bank_receipt_basis import basis_entries as _bank_receipt_basis  # noqa: E402

BASIS = BASIS + _bank_receipt_basis()
DOC_EVENTS["Cash Payment"]["on_submit"] = [
    DOC_EVENTS["Cash Payment"]["on_submit"],
    "beeone_app.money.doctype.bank_receipt.bank_receipt_basis.create_receipt_after_collection",
]

# GRO-150: Bank Receipt states (docs/гроші/надходження-на-рахунок.md, «Статуси»). The state is derived from
# `docstatus` and `deletion_mark` (see `state_of`), there is no state field. The posting and the unposting are the
# standard commands of a submittable document; the mark is not set on a posted document («Спочатку скасуйте проведення»)
# and a marked document is not posted («Документ позначено на видалення»).
STATUS_MACHINES["Bank Receipt"] = {
    "field": "docstatus",
    "state_of": {
        "not_posted": {"docstatus": 0, "deletion_mark": 0},
        "posted": {"docstatus": 1, "deletion_mark": 0},
        "marked_for_deletion": {"docstatus": 0, "deletion_mark": 1},
    },
    "transitions": {
        ("not_posted", "posted"): {"command": "Провести", "roles": [_ACCOUNTANT, _HEAD]},
        ("posted", "not_posted"): {"command": "Скасувати проведення", "roles": [_ACCOUNTANT, _HEAD]},
        ("not_posted", "marked_for_deletion"): {"command": "Позначити на видалення", "roles": [_ACCOUNTANT, _HEAD]},
        ("marked_for_deletion", "not_posted"): {"command": "Зняти позначку на видалення", "roles": [_ACCOUNTANT, _HEAD]},
    },
    "commands": {
        "not_posted": ["Провести", "Позначити на видалення"],
        "posted": ["Скасувати проведення"],
        "marked_for_deletion": ["Зняти позначку на видалення"],
    },
}

# GRO-330: the Loan catalog (docs/гроші/кредити-і-позики.md) next to the bank documents that receive and repay loans.
DESK["money"].append({"doctype": "Loan", "subsection": "Банк"})

# GRO-340: Loan Interest Accrual (docs/гроші/нарахування-відсотків-за-кредитами.md)
POSTED_EDITABLE.append("Loan Interest Accrual")
DESK["money"].append({"doctype": "Loan Interest Accrual", "subsection": "Банк"})

# GRO-355: Payment Assistant page (docs/гроші/помічник-оплати.md)
DESK["money"].append({"doctype": "Payment Assistant", "type": "page", "target": "payment_assistant", "subsection": "Платіжний календар"})

# GRO-350: Cash Book (docs/гроші/звіт-касова-книга.md)
DESK["money"].append({"doctype": "Cash Book", "subsection": "Каса", "column": "reps"})

# GRO-353: Bank Journal report (docs/гроші/звіт-банківський-журнал.md)
DESK["money"].append({"doctype": "Bank Journal", "subsection": "Банк", "column": "reps"})


# GRO-345: Loan → Loan Interest Accrual (command «Нарахувати відсотки»): the organization of the loan, one row with the
# loan, the date is the end of the current month (docs/гроші/нарахування-відсотків-за-кредитами.md, «Введення на підставі»).
import frappe  # noqa: E402


@frappe.whitelist()
def make_interest_accrual_from_loan(source_name):
    """A draft Loan Interest Accrual with the loan of the card: defaults of the creation, the organization of the loan."""
    from beeone_app.money.doctype.loan_interest_accrual import loan_interest_accrual_form as form

    loan = frappe.get_doc("Loan", source_name)
    doc = frappe.new_doc(form.DOCTYPE)
    form.on_create_accrual(doc)
    doc.organization = loan.organization
    doc.append(form.ROWS, {"loan": loan.name, "idx": 1})
    form.recalc_rows(doc)
    return doc


BASIS = BASIS + [
    {
        "source": "Loan",
        "target": "Loan Interest Accrual",
        "label": "Нарахувати відсотки",
        "method": "beeone_app.money.platform.make_interest_accrual_from_loan",
        "args": {"source_name": "{name}"},
    }
]

# T-2548: «Переміщення грошей» and the reports without a menu command
DESK["money"].append({"doctype": "Cash Transfer", "subsection": "Каса"})
DESK["money"].append({"doctype": "Payment Calendar Report", "subsection": "Платіжний календар", "column": "reps"})
DESK["money"].append({"doctype": "Advance Holders Report", "subsection": "Підзвітні особи", "column": "reps", "functional_option": "use_advance_holders"})
