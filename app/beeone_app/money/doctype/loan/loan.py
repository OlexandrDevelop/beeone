# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Loan catalog (docs/гроші/кредити-і-позики.md, GRO-330)."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.money.enums import LOAN_KIND

HRYVNIA = "UAH"
LOCKED_AFTER_POSTING = ("lender", "contract", "loan_kind", "term_kind")
END_OF_TIME = "9999-12-31"

# A1 (docs/гроші/кредити-і-позики.md): (loan_kind, term_kind) -> (hryvnia account, foreign currency account)
LEDGER_ACCOUNTS = {
    ("bank_credit", "short_term"): ("601", "602"),
    ("bank_credit", "long_term"): ("501", "502"),
    ("loan", "short_term"): ("685", "685"),
    ("loan", "long_term"): ("505", "506"),
    ("repayable_aid", "short_term"): ("685", "685"),
    ("repayable_aid", "long_term"): ("55", "55"),
}


def ledger_account_for(loan_kind, term_kind, currency):
    """A1: the ledger account code of the loan; None when the kind or the term is not set. Account 605 is not used."""
    accounts = LEDGER_ACCOUNTS.get((loan_kind, term_kind))
    if not accounts:
        return None
    return accounts[0] if currency in (None, "", HRYVNIA) else accounts[1]


def _amount(value):
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def has_posted_documents(loan):
    """True when a posted receipt, payment or interest accrual refers to the loan."""
    for table in ("Bank Receipt", "Bank Payment"):
        if frappe.db.exists(table, {"loan": loan, "docstatus": 1}):
            return True
    return bool(frappe.db.sql(
        """select 1 from `tabLoan Interest Accrual Row` r
        join `tabLoan Interest Accrual` a on a.name = r.parent
        where a.docstatus = 1 and r.loan = %s limit 1""", (loan,)))


class Loan(BeeOneCatalog):
    """Received bank credits, loans and repayable financial aid: the terms of one loan contract."""

    def autoname(self):
        # Nine-digit codes sort lexically like numbers.
        existing = frappe.get_all(
            "Loan",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last_code = existing[0].get("code") if existing else None
        self.code = f"{int(last_code or 0) + 1:09d}"
        self.name = self.code

    def validate(self):
        super().validate()
        self.check_lender_and_contract()
        self.check_code()
        self.check_numbers_and_dates()
        self.check_locked_fields()
        self.check_deletion_mark()
        # The organization and the currency are not chosen by hand: they are those of the contract.
        if self.contract:
            organization, currency = frappe.db.get_value(
                "Counterparty Contract", self.contract, ["organization", "settlement_currency"]
            ) or (None, None)
            self.organization = organization
            self.currency = currency

        from beeone_app.ledger.subaccounts import posting_account

        code = ledger_account_for(self.loan_kind, self.term_kind, self.currency)
        self.ledger_account = posting_account(code, currency=self.currency) if code else None
        if self.ledger_account and not frappe.db.exists("Ledger Account", self.ledger_account):
            self.ledger_account = None
        if not (self.loan_title or "").strip():
            self.loan_title = self.default_title()

    def check_lender_and_contract(self):
        if not self.lender:
            frappe.throw(_("Не заповнено поле „Кредитор“"))
        if not self.contract:
            return
        owner = frappe.db.get_value("Counterparty Contract", self.contract, "counterparty")
        if owner != self.lender:
            frappe.throw(_("Договір {0} не належить кредитору {1}").format(self.contract, self.lender))
        other = frappe.db.get_value(
            "Loan", {"contract": self.contract, "name": ["!=", self.name or ""]}, "name")
        if other:
            frappe.throw(_("Для договору {0} вже є кредит {1}").format(self.contract, other))

    def check_code(self):
        if self.code and frappe.db.exists("Loan", {"code": self.code, "name": ["!=", self.name or ""]}):
            frappe.throw(_("Код {0} вже використовується").format(self.code))

    def check_numbers_and_dates(self):
        if flt(self.principal) <= 0:
            frappe.throw(_("Сума має бути більше нуля"))
        if not self.is_new():
            from beeone_app.money.loans import _drawn

            drawn = _drawn(self.name, END_OF_TIME)
            if flt(self.principal) < drawn:
                frappe.throw(_("Отримано {0}, сума за договором не може бути меншою").format(_amount(drawn)))
        if not 0 <= flt(self.annual_rate) <= 100:
            frappe.throw(_("Річна ставка від 0 до 100 %"))
        if self.start_date and self.end_date and getdate(self.end_date) < getdate(self.start_date):
            frappe.throw(_("Дата погашення раніше дати початку"))

    def check_locked_fields(self):
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if not before or not has_posted_documents(self.name):
            return
        for field in LOCKED_AFTER_POSTING:
            if (self.get(field) or None) != (before.get(field) or None):
                label = frappe.get_meta("Loan").get_label(field)
                frappe.throw(_("Поле „{0}“ не можна змінити: за кредитом є проведені документи").format(_(label)))

    def check_deletion_mark(self):
        if not self.deletion_mark or self.is_new():
            return
        before = self.get_doc_before_save()
        if before and before.get("deletion_mark"):
            return
        from beeone_app.money.loans import interest_balance, principal_balance

        today = nowdate()
        rest = principal_balance(self.name, today) or interest_balance(self.name, today)
        if flt(rest):
            frappe.throw(_("Кредит не погашено: залишок {0}").format(_amount(rest)))

    def default_title(self):
        """«{вид} {кредитор} {номер договору}»."""
        kind = dict(LOAN_KIND).get(self.loan_kind, "")
        lender = frappe.db.get_value("Counterparty", self.lender, "counterparty_name") if self.lender else ""
        number = frappe.db.get_value("Counterparty Contract", self.contract, "contract_number") if self.contract else ""
        return " ".join(part for part in (kind, lender, number) if part)[:150]


# GRO-334: list, choice form and commands (docs/гроші/кредити-і-позики.md, "Форми").
LIST_COLUMNS = (
    ("loan_title", "Найменування"),
    ("lender", "Кредитор"),
    ("loan_kind", "Вид"),
    ("term_kind", "Строк"),
    ("principal", "Сума"),
    ("annual_rate", "Ставка"),
    ("principal_balance", "Залишок тіла"),
    ("end_date", "Дата погашення"),
)
CHOICE_COLUMNS = ("loan_title", "lender", "principal_balance")
DRAWDOWN_KIND = "loan_received"
REPAYMENT_KIND = "loan_repayment"


def list_columns(choice=False):
    """Columns of the list (or of the choice form) in the order of the description."""
    return [
        {"fieldname": field, "label": _(label)}
        for field, label in LIST_COLUMNS
        if not choice or field in CHOICE_COLUMNS
    ]


@frappe.whitelist()
def get_list_data(organization=None, lender=None, open_only=0, choice=0, on_date=None):
    """Rows of the list; «Залишок тіла» is A2 on the date (today by default). open_only hides loans with a zero balance."""
    from beeone_app.money.loans import principal_balance

    frappe.has_permission("Loan", "read", throw=True)
    on_date = on_date or nowdate()
    filters = {}
    if organization:
        filters["organization"] = organization
    if lender:
        filters["lender"] = lender
    columns = list_columns(bool(int(choice or 0)))
    fieldnames = [c["fieldname"] for c in columns if c["fieldname"] != "principal_balance"]
    rows = frappe.get_list(
        "Loan", filters=filters, fields=["name", *fieldnames], order_by="code desc", limit_page_length=0)
    result = []
    for row in rows:
        row["principal_balance"] = flt(principal_balance(row["name"], on_date))
        if int(open_only or 0) and not row["principal_balance"]:
            continue
        result.append(row)
    return {"columns": columns, "data": result}


@frappe.whitelist()
def drawdown_defaults(loan):
    """Prefill of a new «Надходження на рахунок»: kind «Отримання кредиту», the loan, the lender."""
    doc = frappe.get_doc("Loan", loan)
    doc.check_permission("read")
    return {"operation_kind": DRAWDOWN_KIND, "loan": doc.name, "counterparty": doc.lender}


@frappe.whitelist()
def repayment_defaults(loan):
    """Prefill of a new «Списання з рахунку»: kind «Погашення кредиту», the loan, the lender."""
    doc = frappe.get_doc("Loan", loan)
    doc.check_permission("read")
    return {"operation_kind": REPAYMENT_KIND, "loan": doc.name, "counterparty": doc.lender}


@frappe.whitelist()
def report_route(loan):
    """Route options of the command «Звіт за кредитом»: Loans Report filtered by the loan."""
    doc = frappe.get_doc("Loan", loan)
    doc.check_permission("read")
    return {"report": "Loans Report", "filters": {"loan": doc.name, "lender": doc.lender, "organization": doc.organization}}
