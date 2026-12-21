# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «зарплата» (FND-007).

Функціональна опція: use_payroll (константа — задача компанія/константи.md).
"""

POSTED_EDITABLE: list[str] = ["Payroll Accrual", "Timesheet", "Hire Transfer Dismissal"]
# ZAR-081: Payroll Statement states; approved → partially_paid → paid and back follow `paid_amount` (ZAR-082).
_APPROVERS = ["Затвердження відомостей"]
STATUS_MACHINES: dict = {
    "Payroll Statement": {
        "field": "state",
        "transitions": {
            ("draft", "approved"): {"command": "Затвердити", "roles": _APPROVERS},
            ("approved", "draft"): {"command": "Повернути в чернетку", "roles": _APPROVERS},
            ("approved", "partially_paid"): {"command": None, "roles": [], "system": True},
            ("approved", "paid"): {"command": None, "roles": [], "system": True},
            ("partially_paid", "paid"): {"command": None, "roles": [], "system": True},
            ("partially_paid", "approved"): {"command": None, "roles": [], "system": True},
            ("paid", "partially_paid"): {"command": None, "roles": [], "system": True},
            ("paid", "approved"): {"command": None, "roles": [], "system": True},
        },
        "commands": {
            "draft": ["Затвердити"],
            "approved": ["Повернути в чернетку"],
            "partially_paid": [],
            "paid": [],
        },
    },
}
# Employee form buttons (ZAR-027): no source document, the draft is made from the card.
BASIS: list[dict] = [
    {
        "source": "Employee",
        "target": "Hire Transfer Dismissal",
        "label": label,
        "method": "beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal.make_hr_document",
        "args": {"employee": "{name}", "kind": kind},
        "submitted": False,
    }
    for label, kind in (("Прийняти", "hire"), ("Перевести", "transfer"), ("Звільнити", "dismissal"))
]
# ZAR-084: Payroll Statement on the basis of a posted Payroll Accrual; payouts from an approved statement.
from beeone_app.payroll.doctype.payroll_statement.payroll_statement import basis_entries as _statement_basis  # noqa: E402

BASIS = BASIS + _statement_basis()
CHANGE_LOG: list[str] = []
DESK = {
    "payroll": [
        "Earning Deduction Kind",
        {"doctype": "Position", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Employee History", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Hire Transfer Dismissal", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Individual", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Employee", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Vacation", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Sick Leave", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Sick Leave PFU Register", "subsection": "Співробітники і кадрові документи", "column": "reps"},
        {"doctype": "Business Trip", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Vacation Schedule", "subsection": "Співробітники і кадрові документи"},
        {"doctype": "Vacation Balance", "subsection": "Звіти", "column": "reps"},
        {"doctype": "Work Schedule", "subsection": "Табель"},
        {"doctype": "Timesheet", "subsection": "Табель"},
        {"doctype": "Payroll Accrual", "subsection": "Нарахування і виплата"},
        {"doctype": "Payroll Statement", "subsection": "Нарахування і виплата"},
        {"doctype": "Planned Earnings", "subsection": "Нарахування і виплата"},
        {"doctype": "Payslip", "subsection": "Звіти", "column": "reps"},
    ],
}
ROLE_DESKS: dict[str, list[str]] = {}
ACCOUNTING_TOTALS: dict[str, str] = {}
DOC_EVENTS: dict = {}
EXTEND_CLASSES: dict[str, str] = {}

# Rights of the Payroll Accrual (ZAR-047); Frappe has no role inheritance, so each right is a role of its own.
PAYROLL_ROLES = (
    "Бухгалтер із зарплати",
    "Кадровик",
    "Бачити зарплату",
    "Змінювати нарахування",
    "Змінювати утримання",
    "Затвердження відомостей",
    "Бачити розцінки",
    "Табельник",
    "Проведення табелів",
    "Проведення кадрових документів",
    "Проведення нарахування зарплати",
)


def ensure_payroll_roles():
    """Create the roles of the payroll rights when they are missing."""
    import frappe

    for role in PAYROLL_ROLES:
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
                ignore_permissions=True
            )

# Payroll summary report (ZAR-091).
DESK["payroll"].append({"doctype": "Payroll Summary", "subsection": "Звіти", "column": "reps"})

# Payouts of the Payroll Statement (ZAR-082): paid, paid_amount and state follow the posted payouts.
for _payout_doctype in ("Cash Payment", "Bank Payment"):
    DOC_EVENTS.setdefault(_payout_doctype, {})
    DOC_EVENTS[_payout_doctype]["on_submit"] = "beeone_app.payroll.statement_payments.on_payout_change"
    DOC_EVENTS[_payout_doctype]["on_cancel"] = "beeone_app.payroll.statement_payments.on_payout_change"
# ZAR-073: Payroll Accrual on the basis of a posted Timesheet.
BASIS.append(
    {
        "source": "Timesheet",
        "target": "Payroll Accrual",
        "label": "Нарахування зарплати",
        "method": "beeone_app.payroll.doctype.payroll_accrual.payroll_accrual.make_accrual_from_timesheet",
        "args": {"name": "{name}"},
        "submitted": True,
    }
)

# ZAR-096: Vacation Reserve Inventory is posted and editable after posting; listed on the payroll desk.
POSTED_EDITABLE.append("Vacation Reserve Inventory")
DESK["payroll"].append({"doctype": "Vacation Reserve Inventory", "subsection": "Нарахування і виплата"})

# T-2584: writ catalog and deductions report.
DESK["payroll"].append({"doctype": "Writ of Execution", "subsection": "Нарахування і виплата"})
DESK["payroll"].append({"doctype": "Writ Deductions", "subsection": "Звіти", "column": "reps"})

# T-2588: serialize payouts with deposit commands before posting.
for _deposit_payout_type in ('Cash Payment', 'Bank Payment'):
    DOC_EVENTS.setdefault(_deposit_payout_type, {})['before_submit'] = 'beeone_app.payroll.deposits.before_payment'
DESK['payroll'].append({'doctype': 'Payroll Deposit', 'subsection': 'Нарахування і виплата'})
DESK['payroll'].append({'doctype': 'Depositors', 'subsection': 'Звіти', 'column': 'reps'})

# Deposited payouts retain their balance checks and statement totals when edited in place.
for _deposit_payout_type in ('Cash Payment', 'Bank Payment'):
    DOC_EVENTS.setdefault(_deposit_payout_type, {})['before_update_after_submit'] = 'beeone_app.payroll.deposits.before_payment'
    DOC_EVENTS[_deposit_payout_type]['on_update_after_submit'] = 'beeone_app.payroll.statement_payments.on_payout_change'

# BeeOne saves a posted editable document via before_repost rather than before_update_after_submit.
for _deposit_payout_type in ('Cash Payment', 'Bank Payment'):
    DOC_EVENTS[_deposit_payout_type]['before_repost'] = 'beeone_app.payroll.deposits.before_payment'

# T-2590: bank credits retain recipient identity on save, posting and reposting.
for _bank_event in ('validate', 'before_submit', 'before_repost'):
    _bank_previous = DOC_EVENTS.setdefault('Bank Payment', {}).get(_bank_event, [])
    DOC_EVENTS['Bank Payment'][_bank_event] = [
        *([_bank_previous] if isinstance(_bank_previous, str) else _bank_previous),
        'beeone_app.payroll.bank_projects.validate_payment',
    ]
_bank_cancel_previous = DOC_EVENTS['Bank Payment'].get('on_cancel', [])
DOC_EVENTS['Bank Payment']['on_cancel'] = [
    *([_bank_cancel_previous] if isinstance(_bank_cancel_previous, str) else _bank_cancel_previous),
    'beeone_app.payroll.bank_projects.on_cancel_payment',
]
DESK['payroll'].append({'doctype': 'Salary Project', 'subsection': 'Нарахування і виплата'})
DESK['payroll'].append({'doctype': 'Payroll Bank Export', 'subsection': 'Нарахування і виплата'})

# T-2591: complete employee settlements and payroll analysis, plus register navigation.
DESK['payroll'].extend([
    {'doctype': 'Personnel Settlements', 'subsection': 'Звіти', 'column': 'reps'},
    {'doctype': 'Earnings Deductions Analysis', 'subsection': 'Звіти', 'column': 'reps'},
    {'doctype': 'Payroll Register', 'subsection': 'Звіти', 'column': 'reps'},
    {'doctype': 'Payroll Settlements', 'subsection': 'Звіти', 'column': 'reps'},
])

# T-2592: the journal of the payslips sent to the employees by e-mail.
DESK['payroll'].append({'doctype': 'Payslip Mailing', 'subsection': 'Нарахування і виплата'})

# T-2593: the journal of the certificates issued to the employees.
DESK['payroll'].append({'doctype': 'Employee Certificate', 'subsection': 'Співробітники і кадрові документи'})

# T-2595: «Штатний розпис» and the report «Вакансії».
DESK['payroll'].extend([
    {'doctype': 'Staffing Table', 'subsection': 'Співробітники і кадрові документи'},
    {'doctype': 'Vacancies', 'subsection': 'Звіти', 'column': 'reps'},
])

# T-2596: the report «Розрахунки з ПФУ за лікарняними».
DESK['payroll'].append({'doctype': 'PFU Sick Leave Settlements', 'subsection': 'Звіти', 'column': 'reps'})


# T-3068: the main print form of a payroll document is the form of 1C UTP 1.2.76.1 (docs/компанія/друковані-форми-1с.md).
def print_main_formats():
    return {
        "Hire Transfer Dismissal": "Форма П-1 (1С)",
        "Vacation": "Форма П3 (1С)",
        "Payroll Accrual": "ПДФО (1С)",
        "Payroll Statement": "Ведомость (1С)",
        "Timesheet": "Форма П-5 (1С)",
    }
