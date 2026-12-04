# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the finance module."""

try:
    from beeone_app.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random
    import string

    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_business_line(**values):
    """Create a Business Line document with a unique default title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Business Line",
        "title": f"Business Line {tag}",
        "is_overhead": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.finance.doctype.business_line.business_line import BusinessLine

    return BusinessLine(defaults)


def make_income_expense_item(**values):
    """Create an Income Expense Item (default: direct expense on account 70; an income item goes on account 60)."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Income Expense Item",
        "title": f"Income Expense Item {tag}",
        "is_group": 0,
        "item_kind": "expense",
        "expense_class": "direct",
        "expense_element": "Інші операційні витрати",
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        if not defaults.get("management_account") and hasattr(frappe, "db") and frappe.db:
            # docs/фінанси/статті-доходів-і-витрат.md: 60 for income, 70 for expenses (result accounts)
            code, title = ("60", "Доходи") if defaults.get("item_kind") == "income" else ("70", "Витрати")
            account = frappe.db.get_value("Management Account", {"code": code}, "name")
            if not account:
                account = make_management_account(code=code, title=title, account_type="result").name
            defaults["management_account"] = account
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.finance.doctype.income_expense_item.income_expense_item import IncomeExpenseItem

    return IncomeExpenseItem(defaults)


def make_management_account(**values):
    """Create a Management Account document with unique default code and title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Management Account",
        "code": f"M{tag[:5]}",
        "title": f"Management Account {tag}",
        "account_type": "active",
        "is_group": 0,
        "off_balance": 0,
        "currency_accounting": 0,
        "quantity_accounting": 0,
        "deletion_mark": 0,
        "subconto": [],
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.finance.doctype.management_account.management_account import ManagementAccount

    return ManagementAccount(defaults)


def make_month_closing(**values):
    """Create a draft Month Closing for a fresh organization (first day of a month)."""
    defaults = {"doctype": "Month Closing", "period_month": "2026-01-01"}
    defaults.update(values)

    if not defaults.get("organization"):
        from beeone_app.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.finance.doctype.month_closing.month_closing import MonthClosing

    return MonthClosing(defaults)


def make_period_lock(**values):
    """Create a Period Lock for a fresh organization (idempotent on a shared stack)."""
    defaults = {"doctype": "Period Lock", "organization_type": "Organization", "lock_date": "2026-01-31"}
    defaults.update(values)

    if not defaults.get("organization"):
        from beeone_app.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name

    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_income_expense_entry(**values):
    """Post one row into the «Income Expense» register by a new registrar and return the registrar.

    Missing dimensions get new documents; `date` sets the posting date. The resources are stored as given
    (negative values are storno).
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    from beeone_app.finance.doctype.income_expense.income_expense import IncomeExpense
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import REGISTER_FIXTURE, _ensure_register_fixture

    row = dict(values)
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    if not row.get("business_line"):
        row["business_line"] = make_business_line().name
    if not row.get("income_expense_item"):
        row["income_expense_item"] = make_income_expense_item().name
    IncomeExpense({"doctype": "Income Expense", **row}).validate()

    _ensure_register_fixture()
    now = now_datetime()
    day = getdate(when) if when else getdate(now)
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": "Income Expense", "posting_date": day, "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    moment = Moment(day, timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet("Income Expense", REGISTER_FIXTURE, registrar.name, moment=moment).append([row])
    return registrar


def make_income_expense_cash_entry(**values):
    """Post one row into the «Income Expense Cash Basis» register by a new registrar and return the registrar.

    Missing dimensions get new documents; `date` sets the posting date. The resources are stored as given
    (negative values are storno).
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    from beeone_app.finance.doctype.income_expense_cash_basis.income_expense_cash_basis import IncomeExpenseCashBasis
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import REGISTER_FIXTURE, _ensure_register_fixture

    row = dict(values)
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    if not row.get("business_line"):
        row["business_line"] = make_business_line().name
    if not row.get("income_expense_item"):
        row["income_expense_item"] = make_income_expense_item().name
    IncomeExpenseCashBasis({"doctype": "Income Expense Cash Basis", **row}).validate()

    _ensure_register_fixture()
    now = now_datetime()
    day = getdate(when) if when else getdate(now)
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": "Income Expense Cash Basis", "posting_date": day, "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    moment = Moment(day, timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet("Income Expense Cash Basis", REGISTER_FIXTURE, registrar.name, moment=moment).append([row])
    return registrar


def make_other_expenses(**values):
    """Create and save a draft «Other Expenses» of 15.03.2026: a new organization, a supplier with a «with supplier»
    contract, the accounting currency (rate 1 / multiplicity 1), prices without VAT and one row of 1000 at 20 % VAT
    on a new «Оренда» item and an overhead business line. Not posted; `expenses` replaces the rows."""
    from beeone_app.tests.factories.company import make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.products import make_vat_rate

    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty(is_supplier=1).name
    currency = (
        values.get("currency")
        or frappe.db.get_single_value("BeeOne Settings", "accounting_currency")
        or make_currency().name
    )
    contract = values.get("contract") or make_counterparty_contract(
        counterparty=counterparty, organization=organization, contract_kind="with_supplier", settlement_currency=currency
    ).name
    data = {
        "doctype": "Other Expenses",
        "posting_date": "2026-03-15",
        "posting_time": "10:00:00",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "amount_includes_vat": 0,
    }
    data.update(values)
    if "expenses" not in data:
        business_line = frappe.db.get_value("Business Line", {"is_overhead": 1, "deletion_mark": 0}, "name") or (
            make_business_line(is_overhead=1).name
        )
        data["expenses"] = [
            {
                "income_expense_item": make_income_expense_item(title=f"Оренда {make_tag(6)}").name,
                "description": "Оренда",
                "business_line": business_line,
                "amount": 1000,
                "vat_rate": make_vat_rate().name,
            }
        ]
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_management_entry(**values):
    """Post one entry into the register «Management Entry» by a new registrar and return the stored entry.

    Missing organization and accounts get new documents (two non-group management accounts); `date` sets the
    posting date, the amount is 100 unless given. Other values (subconto, quantity, currency) are stored as given.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import REGISTER_FIXTURE, _ensure_register_fixture

    row = dict(values)
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    if "debit_account" not in row:
        row["debit_account"] = make_management_account().name
    if "credit_account" not in row:
        row["credit_account"] = make_management_account().name
    row.setdefault("amount", 100)

    _ensure_register_fixture()
    now = now_datetime()
    day = getdate(when) if when else getdate(now)
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": "Management Entry", "posting_date": day, "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    moment = Moment(day, timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet("Management Entry", REGISTER_FIXTURE, registrar.name, moment=moment).replace([row])
    name = frappe.db.get_value(
        "Management Entry", {"registrar_type": REGISTER_FIXTURE, "registrar": registrar.name}, "name"
    )
    return frappe.get_doc("Management Entry", name)
