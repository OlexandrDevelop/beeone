# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2264: one sign rule of the accumulation registers.

Source of truth: docs/05-платформа.md («Знак видатку»). An expense is stored with the minus sign, the direction is
only a mark, so the balance of a register is the plain sum of its resources, as `frappe.beeone.registers.query.balance`
computes it. The tests check (1) the writers (the rows of the money documents carry the sign), (2) for each register that
the platform balance equals the sum shown by the report/query of its subsystem, (3) the lossless idempotent patch on a
populated register.
"""

from datetime import timedelta
from types import SimpleNamespace

import frappe
from frappe.beeone.registers import query
from frappe.beeone.registers.posting import Moment
from frappe.beeone.registers.record_set import RecordSet, register_write
from frappe.utils import get_datetime, getdate

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_cash_box, make_currency
from beeone_app.tests.factories.inventory import _ensure_register_fixture, balance, put_record, put_stock
from beeone_app.tests.factories.money import post_cash_balance, post_payment_calendar

PERIOD = ("2026-03-01", "2026-03-31")
DAY = "2026-03-15"


def _moment(date=DAY):
    day = getdate(date)
    return Moment(day, timedelta(0), get_datetime(day), "")


def _balance(register, resource, **filters):
    rows = query.balance(register, filters=filters or None, resources=[resource])
    return round(sum(float(row.get(resource) or 0) for row in rows), 2)


def _legacy_row(register, **values):
    """A row as the code before T-2264 wrote it: the expense is a positive number with the direction «expense»."""
    reg = frappe.get_doc("Register", register)
    registrar = _ensure_registrar(register)
    with register_write():
        RecordSet(register, "Register Fixture", registrar.name, moment=_moment()).append([values])
    return registrar


def _ensure_registrar(register):
    from frappe.utils import now_datetime

    _ensure_register_fixture()
    now = now_datetime()
    registrar = frappe.get_doc(
        {"doctype": "Register Fixture", "register": register, "posting_date": getdate(now), "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    return registrar


class TestExpenseSignWriters(HiveFirmTestCase):
    """The documents write an expense with the minus sign and the direction «expense»."""

    def test_cash_payment_cash_movement(self):
        box = make_cash_box()
        doc = frappe.get_doc(
            {
                "doctype": "Cash Payment",
                "organization": box.organization,
                "cash_box": box.name,
                "currency": box.currency,
                "exchange_rate": 1,
                "exchange_multiplicity": 1,
                "document_amount": 100,
            }
        )
        row = doc.cash_movement()
        self.assertEqual(row["direction"], "expense")
        self.assertEqual(row["amount_currency"], -100)
        self.assertEqual(row["amount"], -100)

    def test_bank_payment_cash_movement(self):
        from beeone_app.tests.factories.money import make_bank_payment

        doc = make_bank_payment(document_amount=250)
        row = doc.cash_movement()
        self.assertEqual(row["direction"], "expense")
        self.assertEqual(row["amount_currency"], -250)
        self.assertLess(row["amount"], 0)

    def test_cash_transfer_rows(self):
        from beeone_app.purchases.purchase_documents_movements import cash_transfer_movements

        box = make_cash_box()
        doc = frappe._dict(
            organization=box.organization,
            posting_date=DAY,
            source_kind="cash",
            source_cash_box=box.name,
            source_currency=box.currency,
            source_amount=40,
            target_kind="cash",
            target_cash_box=box.name,
            target_currency=box.currency,
            target_amount=40,
            cash_flow_item=None,
        )
        rows = cash_transfer_movements(doc)["Cash Balance"]
        by_direction = {row["direction"]: row for row in rows}
        self.assertEqual(by_direction["expense"]["amount_currency"], -40)
        self.assertEqual(by_direction["receipt"]["amount_currency"], 40)

    def test_calendar_expense_rows_are_negative(self):
        from beeone_app.money.calendar import calendar_expense_rows

        currency = make_currency("UAH").name
        box = make_cash_box()
        post_payment_calendar(box.organization, "ORDER-T2264", DAY, direction="payment", amount_currency=100, currency=currency)
        rows = calendar_expense_rows(
            box.organization, "ORDER-T2264", 30, 30, currency, "payment", payment_date=DAY, planning_document_type="Customer Order"
        )
        self.assertEqual([row["movement"] for row in rows], ["expense"])
        self.assertEqual(rows[0]["amount_currency"], -30)
        self.assertEqual(rows[0]["amount"], -30)


class TestBalanceEqualsSubsystemReports(HiveFirmTestCase):
    """For each register the platform balance equals the sum of the report/query of the subsystem."""

    def test_cash_balance(self):
        from beeone_app.money import queries
        from beeone_app.money.report.cash_balance_report import cash_balance_report

        box = make_cash_box()
        post_cash_balance(box.organization, "cash", box.name, box.currency, 100, kind="receipt", date="2026-03-10")
        post_cash_balance(box.organization, "cash", box.name, box.currency, 30, kind="expense", date="2026-03-12")
        platform = _balance("Cash Balance", "amount_currency", cash_account=box.name)
        self.assertEqual(platform, 70)
        self.assertEqual(
            round(sum(float(r["amount_currency"]) for r in queries.cash_balance_at(box.organization, cash_account=box.name)), 2),
            platform,
        )
        filters = cash_balance_report.validate_filters(
            {"period_from": PERIOD[0], "period_to": PERIOD[1], "organization": box.organization, "amount_in": "cash_currency"}
        )
        rows = [r for r in cash_balance_report._build_rows(filters) if r["cash_account"] == box.name]
        self.assertEqual(round(sum(r["closing"] for r in rows), 2), platform)
        self.assertEqual(round(sum(r["receipt"] for r in rows), 2), 100)
        self.assertEqual(round(sum(r["expense"] for r in rows), 2), 30)

    def test_payment_calendar(self):
        from beeone_app.money.calendar import calendar_plan_balance

        box = make_cash_box()
        currency = make_currency("UAH").name
        post_payment_calendar(box.organization, "ORDER-T2264-B", "2026-04-01", direction="payment", amount_currency=100, currency=currency)
        post_payment_calendar(
            box.organization, "ORDER-T2264-B", "2026-04-01", direction="payment", amount_currency=40, currency=currency, kind="expense"
        )
        platform = _balance("Payment Calendar", "amount_currency", planning_document="ORDER-T2264-B")
        self.assertEqual(platform, 60)
        plan = calendar_plan_balance(box.organization, "ORDER-T2264-B")
        self.assertEqual(round(sum(r["amount_currency"] for r in plan), 2), platform)

    def test_stock(self):
        from beeone_app.inventory.report.stock_balance_report import stock_balance_report as report
        from beeone_app.tests.factories.inventory import make_stock_dims

        dims = make_stock_dims()
        put_stock(dims["organization"], dims["warehouse"], dims["item"], 10, amount=100, movement="receipt")
        put_stock(dims["organization"], dims["warehouse"], dims["item"], 4, amount=40, movement="expense")
        platform_qty = _balance("Stock", "qty", warehouse=dims["warehouse"], item=dims["item"])
        platform_cost = _balance("Stock", "amount", warehouse=dims["warehouse"], item=dims["item"])
        self.assertEqual((platform_qty, platform_cost), (6, 60))
        filters = report.validate_filters(
            {"date_from": PERIOD[0], "date_to": "2099-12-31", "organization": dims["organization"], "warehouse": dims["warehouse"]}
        )
        rows = [r for r in report._details(report.apply_variant(filters)) if r["item"] == dims["item"]]
        self.assertEqual(round(sum(r["closing_qty"] for r in rows), 3), platform_qty)

    def test_payroll_settlements(self):
        from beeone_app.payroll import settlements
        from beeone_app.tests.factories.payroll import make_employee

        employee = make_employee()
        values = {"organization": employee.organization, "employee": employee.name, "pay_period": "2026-03-01"}
        put_record("Payroll Settlements", "receipt", amount=1000, **values)
        put_record("Payroll Settlements", "expense", amount=300, **values)
        platform = _balance("Payroll Settlements", "amount", employee=employee.name)
        self.assertEqual(platform, 700)
        self.assertEqual(float(settlements.total_debt(employee.organization, "2099-12-31")), platform)
        self.assertEqual(float(settlements.debt_for(employee.name, "2026-03-01", "2099-12-31")), platform)
        turnover = settlements.turnover(employee.organization, "2000-01-01", "2099-12-31")
        self.assertEqual((float(turnover["receipt"]), float(turnover["expense"])), (1000, 300))

    def test_advance_holder_settlements(self):
        from beeone_app.money import queries
        from beeone_app.tests.factories.payroll import make_employee

        employee = make_employee()
        currency = make_currency("UAH").name
        values = {"organization": employee.organization, "employee": employee.name, "currency": currency}
        put_record("Advance Holder Settlements", "receipt", amount_currency=500, amount=500, settlement_document_type="Cash Payment", settlement_document="CP-T2264", **values)
        put_record("Advance Holder Settlements", "expense", amount_currency=120, amount=120, settlement_document_type="Cash Payment", settlement_document="CP-T2264", **values)
        platform = _balance("Advance Holder Settlements", "amount_currency", employee=employee.name)
        self.assertEqual(platform, 380)
        rows = queries.advance_holder_balance(employee.organization, employee.name)
        self.assertEqual(round(sum(float(r["balance"] if "balance" in r else r["amount_currency"]) for r in rows), 2), platform)

    def test_acquiring_settlements(self):
        from beeone_app.money import queries
        from beeone_app.tests.factories.money import make_acquiring_terminal

        terminal = make_acquiring_terminal()
        values = {"organization": terminal.organization, "acquiring_terminal": terminal.name, "currency": terminal.currency}
        put_record("Acquiring Settlements", "receipt", amount_currency=200, amount=200, settlement_document_type="Card Payment", settlement_document="CARD-1", **values)
        put_record("Acquiring Settlements", "expense", amount_currency=50, amount=50, settlement_document_type="Card Payment", settlement_document="CARD-2", **values)
        platform = _balance("Acquiring Settlements", "amount_currency", acquiring_terminal=terminal.name)
        self.assertEqual(platform, 150)
        rows = queries.acquiring_balance(terminal.organization, terminal.name)
        self.assertEqual(round(sum(float(r["amount_currency"]) for r in rows), 2), platform)
        turnover = queries.acquiring_turnovers(PERIOD[0], "2099-12-31", terminal.organization, terminal.name)
        self.assertEqual(round(sum(float(r["expense_amount_currency"]) for r in turnover), 2), 50)

    def test_stock_in_warehouses_registers_use_the_plain_sum(self):
        """The readers of the physical stock (the bins) and the serial numbers sum the stored qty."""
        from beeone_app.tests.factories.inventory import make_stock_dims, put_bin_stock

        dims = make_stock_dims()
        put_bin_stock(dims["organization"], dims["warehouse"], dims["item"], 8, movement="receipt") if _accepts(put_bin_stock, "movement") else None
        put_record("Stock In Warehouses", "receipt", organization=dims["organization"], warehouse=dims["warehouse"], item=dims["item"], qty=9)
        put_record("Stock In Warehouses", "expense", organization=dims["organization"], warehouse=dims["warehouse"], item=dims["item"], qty=2)
        platform = _balance("Stock In Warehouses", "qty", warehouse=dims["warehouse"], item=dims["item"])
        direct = balance("Stock In Warehouses", warehouse=dims["warehouse"], item=dims["item"])["qty"]
        self.assertEqual(platform, direct)
        total = frappe.db.sql(
            "select coalesce(sum(qty), 0) from `tabStock In Warehouses` where warehouse = %s and item = %s",
            (dims["warehouse"], dims["item"]),
        )[0][0]
        self.assertEqual(round(float(total), 3), platform)


def _accepts(func, name):
    import inspect

    return name in inspect.signature(func).parameters


class TestExpenseSignPatch(HiveFirmTestCase):
    """The patch turns the positive expense rows over once; signed rows, receipts and other registers are not touched."""

    def _rows(self, doctype, **filters):
        return frappe.get_all(doctype, filters=filters, fields=["name", "direction", "amount_currency", "amount"], order_by="creation")

    def test_turns_legacy_rows_and_keeps_the_rest(self):
        from beeone_app.patches import t2264_expense_sign as patch

        box = make_cash_box()
        key = {"organization": box.organization, "cash_kind": "cash", "cash_account_type": "Cash Box", "cash_account": box.name, "currency": box.currency}
        _legacy_row("Cash Balance", **key, amount_currency=100, amount=100, direction="receipt")
        legacy = _legacy_row("Cash Balance", **key, amount_currency=30, amount=30, direction="expense")
        post_cash_balance(box.organization, "cash", box.name, box.currency, 10, kind="expense")  # already signed
        before = _balance("Cash Balance", "amount_currency", cash_account=box.name)
        self.assertEqual(before, 100 + 30 - 10)  # the legacy balance is wrong: the platform adds the expense

        changed = patch.turn_over("Cash Balance", "direction", ("amount_currency", "amount"))
        self.assertEqual(changed, 1)
        patch.rebuild("Cash Balance")
        self.assertEqual(_balance("Cash Balance", "amount_currency", cash_account=box.name), 100 - 30 - 10)
        self.assertEqual(_balance("Cash Balance", "amount", cash_account=box.name), 100 - 30 - 10)
        rows = frappe.get_all(
            "Cash Balance", filters={"registrar": legacy.name}, fields=["registrar_type", "direction", "amount_currency", "amount"]
        )
        self.assertEqual([(r.registrar_type, r.direction, r.amount_currency, r.amount) for r in rows], [("Register Fixture", "expense", -30, -30)])

        # the second run changes nothing
        self.assertEqual(patch.turn_over("Cash Balance", "direction", ("amount_currency", "amount")), 0)
        self.assertEqual(_balance("Cash Balance", "amount_currency", cash_account=box.name), 60)

    def test_totals_match_after_the_patch(self):
        from frappe.beeone.registers import check
        from beeone_app.patches import t2264_expense_sign as patch

        box = make_cash_box()
        key = {"organization": box.organization, "cash_kind": "cash", "cash_account_type": "Cash Box", "cash_account": box.name, "currency": box.currency}
        _legacy_row("Cash Balance", **key, amount_currency=200, amount=200, direction="receipt")
        _legacy_row("Cash Balance", **key, amount_currency=70, amount=70, direction="expense")
        patch.turn_over("Cash Balance", "direction", ("amount_currency", "amount"))
        patch.rebuild("Cash Balance")
        reg = frappe.get_doc("Register", "Cash Balance")
        self.assertEqual(check.check_totals(reg), [])
        current = query.current_balance("Cash Balance", filters={"cash_account": box.name}, resources=["amount_currency"])
        self.assertEqual(round(sum(float(r["amount_currency"]) for r in current), 2), 130)

    def test_payment_calendar_uses_the_movement_field(self):
        from beeone_app.patches import t2264_expense_sign as patch

        box = make_cash_box()
        currency = make_currency("UAH").name
        key = {
            "payment_date": "2026-04-01", "organization": box.organization, "direction": "payment", "planning_document_type": "Customer Order",
            "planning_document": "ORDER-T2264-P", "currency": currency,
        }
        _legacy_row("Payment Calendar", **key, amount_currency=100, amount=100, movement="receipt")
        _legacy_row("Payment Calendar", **key, amount_currency=25, amount=25, movement="expense")
        self.assertEqual(patch.turn_over("Payment Calendar", "movement", ("amount_currency", "amount")), 1)
        patch.rebuild("Payment Calendar")
        self.assertEqual(_balance("Payment Calendar", "amount_currency", planning_document="ORDER-T2264-P"), 75)

    def test_execute_is_guarded_by_a_marker(self):
        from beeone_app.patches import t2264_expense_sign as patch

        box = make_cash_box()
        key = {"organization": box.organization, "cash_kind": "cash", "cash_account_type": "Cash Box", "cash_account": box.name, "currency": box.currency}
        frappe.defaults.clear_default(patch.MARKER)
        patch.execute()
        self.assertEqual(frappe.defaults.get_global_default(patch.MARKER), "1")
        # a positive expense written afterwards (a storno of the new code) is not turned over again
        _legacy_row("Cash Balance", **key, amount_currency=15, amount=15, direction="expense")
        patch.execute()
        self.assertEqual(_balance("Cash Balance", "amount_currency", cash_account=box.name), 15)
