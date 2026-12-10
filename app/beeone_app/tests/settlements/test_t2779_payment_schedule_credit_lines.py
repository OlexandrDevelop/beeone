# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2779: payment terms, credit lines of the contracts by currency, payment schedules of the customer and supplier
documents, the control on posting, the reports, the mass setup and the migration of the legacy fields.

Sources: docs/контрагенти/умови-оплати.md, docs/контрагенти/договори-контрагентів.md (ТЧ «Кредитні лінії», А5, А6),
docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А1–А9), docs/взаєморозрахунки/звіт-графік-платежів.md,
звіт-аналіз-заборгованості-за-строками.md, звіт-використання-кредитних-ліній.md, масове-налаштування-умов-оплати.md.
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_currency, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.money import post_payment_calendar

CONTRACT = "Counterparty Contract"
LINE = "Contract Credit Line"
OVERRIDE = "Credit Limit Override"


def make_terms(stages, title=None):
    """Payment Terms from [(kind, percent, base, days)]."""
    from beeone_app.tests.factories import make_tag

    return frappe.get_doc(
        {
            "doctype": "Payment Terms",
            "terms_name": title or f"Умови {make_tag()}",
            "stages": [
                {"stage_kind": kind, "payment_percent": percent, "date_base": base, "offset_days": days}
                for kind, percent, base, days in stages
            ],
        }
    ).insert(ignore_permissions=True)


def calendar_rows(planning_document):
    return frappe.get_all(
        "Payment Calendar",
        filters={"planning_document": planning_document},
        fields=["payment_date", "direction", "movement", "amount_currency", "currency", "contract"],
        order_by="payment_date asc, amount_currency desc",
    )


class TestPaymentTerms(BeeOneTestCase):
    def test_stages_add_up_to_100(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_terms([("prepayment", 30, "order_date", 0), ("credit", 60, "shipment_date", 30)])
        self.assertIn("Сума відсотків етапів має дорівнювати 100 % (зараз 90 %)", str(ctx.exception))
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({"doctype": "Payment Terms", "terms_name": "Без етапів"}).insert(ignore_permissions=True)
        terms = make_terms([("prepayment", 30, "order_date", 0), ("credit", 70, "shipment_date", 30)])
        self.assertEqual([row.stage_kind for row in terms.stages], ["prepayment", "credit"])

    def test_terms_for_days_reused(self):
        from beeone_app.counterparties.doctype.payment_terms.payment_terms import last_offset, terms_for_days

        first = terms_for_days(45)
        self.assertEqual(terms_for_days(45), first)
        self.assertEqual(frappe.db.get_value("Payment Terms", first, "terms_name"), "100 % через 45 дн.")
        self.assertEqual(last_offset(first), 45)


class TestContractCreditLines(BeeOneTestCase):
    def test_lines_by_currency(self):
        uah, usd = make_currency("UAH").name, make_currency("USD").name
        contract = make_counterparty_contract(
            contract_kind="with_customer", settlement_currency=uah,
            credit_lines=[{"currency": uah, "credit_limit": 1000}, {"currency": usd, "credit_limit": 50, "control_mode": "warning"}],
        )
        lines = {row.currency: row for row in contract.credit_lines}
        self.assertEqual(lines[usd].control_mode, "warning")
        self.assertIn(lines[uah].control_mode, ("warning", "block"))  # the default of the constant
        # the legacy limit is the line in the settlement currency
        self.assertEqual(contract.credit_limit, 1000)
        contract.append("credit_lines", {"currency": usd, "credit_limit": 1})
        with self.assertRaises(frappe.ValidationError) as ctx:
            contract.save()
        self.assertIn(f"Валюта „{usd}“ повторюється в кредитних лініях договору", str(ctx.exception))

    def test_line_checks(self):
        uah = make_currency("UAH").name
        for line, text in (
            ({"currency": uah, "credit_limit": -1}, "Ліміт кредитної лінії не може бути відʼємним (рядок 1)"),
            ({"currency": uah, "allowed_overdue_days": 1000}, "Допустиме прострочення має бути від 0 до 999 днів (рядок 1)"),
            ({"currency": uah, "valid_from": "2026-06-10", "valid_to": "2026-06-01"}, "Кінець дії кредитної лінії раніше початку (рядок 1)"),
        ):
            with self.assertRaises(frappe.ValidationError) as ctx:
                make_counterparty_contract(settlement_currency=uah, credit_lines=[line])
            self.assertIn(text, str(ctx.exception))

    def test_legacy_fields_become_line_and_terms(self):
        """А5: a contract written with the old fields gets the line and the terms; the old fields stay as they were."""
        uah = make_currency("UAH").name
        contract = make_counterparty_contract(
            contract_kind="with_customer", settlement_currency=uah, credit_limit=1500, payment_term_days=20
        )
        self.assertEqual([(row.currency, row.credit_limit, row.control_overdue) for row in contract.credit_lines], [(uah, 1500, 0)])
        self.assertEqual(frappe.db.get_value("Payment Terms", contract.payment_terms, "terms_name"), "100 % через 20 дн.")
        self.assertEqual((contract.credit_limit, contract.payment_term_days), (1500, 20))
        # the lines are the source now: a changed line changes the legacy limit, new terms change the term
        contract.credit_lines[0].credit_limit = 700
        contract.payment_terms = make_terms([("credit", 50, "document_date", 10), ("credit", 50, "document_date", 40)]).name
        contract.save()
        self.assertEqual((contract.credit_limit, contract.payment_term_days), (700, 40))
        self.assertEqual(len(contract.credit_lines), 1)

    def test_supplier_contract_lines(self):
        uah = make_currency("UAH").name
        contract = make_counterparty_contract(
            contract_kind="with_supplier", settlement_currency=uah, credit_lines=[{"currency": uah, "credit_limit": 500}]
        )
        self.assertEqual(contract.credit_lines[0].credit_limit, 500)
        self.assertEqual(contract.credit_limit, 0)  # the legacy field is of the customer contracts only

    def test_user_without_right_keeps_lines(self):
        uah = make_currency("UAH").name
        contract = make_counterparty_contract(settlement_currency=uah, credit_lines=[{"currency": uah, "credit_limit": 100}])
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc(CONTRACT, contract.name)
            doc.credit_lines[0].credit_limit = 999999
            doc.save()
        self.assertEqual(frappe.db.get_value(LINE, {"parent": contract.name}, "credit_limit"), 100)


class TestMigration(BeeOneTestCase):
    def _legacy(self, credit_limit, days, currency):
        """A contract as the old version stored it: the legacy fields only, no lines, no terms."""
        contract = make_counterparty_contract(contract_kind="with_customer", settlement_currency=currency)
        frappe.db.sql(f'DELETE FROM "tab{LINE}" WHERE "parent" = %s', contract.name)
        frappe.db.sql(
            'UPDATE "tabCounterparty Contract" SET "credit_limit" = %s, "payment_term_days" = %s, "payment_terms" = NULL WHERE "name" = %s',
            (credit_limit, days, contract.name),
        )
        return contract.name

    def test_patch_is_lossless_and_idempotent(self):
        from beeone_app.counterparties.credit_lines import default_mode
        from beeone_app.patches import t2779_contract_credit_lines as patch

        from beeone_app.tests.factories.company import enable_options

        enable_options("use_multi_currency")
        uah, usd = make_currency("UAH").name, make_currency("USD").name
        plain = self._legacy(2500, 15, uah)
        term_only = self._legacy(0, 30, uah)
        foreign = self._legacy(300, 0, usd)
        # a conflict: a line in the settlement currency was entered by hand — it is not overwritten
        manual = self._legacy(900, 0, uah)
        frappe.get_doc({"doctype": LINE, "parent": manual, "parenttype": CONTRACT, "parentfield": "credit_lines", "idx": 1,
                        "currency": uah, "credit_limit": 111, "control_mode": "warning"}).db_insert()
        untouched = self._legacy(0, 0, uah)
        for _run in range(2):
            patch.execute()

        def lines(name):
            return frappe.get_all(LINE, filters={"parent": name}, fields=["currency", "credit_limit", "control_mode", "control_overdue"])

        self.assertEqual([(r.currency, r.credit_limit, r.control_mode, r.control_overdue) for r in lines(plain)],
                         [(uah, 2500, default_mode(), 0)])
        self.assertEqual([(r.currency, r.credit_limit) for r in lines(foreign)], [(usd, 300)])
        self.assertEqual([(r.currency, r.credit_limit, r.control_mode) for r in lines(manual)], [(uah, 111, "warning")])
        self.assertEqual(lines(term_only), [])
        self.assertEqual(lines(untouched), [])
        # the terms are referenced and the old values are kept
        for name, days in ((plain, 15), (term_only, 30)):
            terms, kept_days = frappe.db.get_value(CONTRACT, name, ["payment_terms", "payment_term_days"])
            self.assertEqual(kept_days, days)
            self.assertEqual(frappe.db.get_value("Payment Terms", terms, "terms_name"), f"100 % через {days} дн.")
        self.assertIsNone(frappe.db.get_value(CONTRACT, untouched, "payment_terms"))
        self.assertEqual(frappe.db.get_value(CONTRACT, plain, "credit_limit"), 2500)
        self.assertEqual(frappe.db.count("Payment Terms", {"terms_name": "100 % через 30 дн."}), 1)
        # the migrated contract saves with its checks and keeps the values
        doc = frappe.get_doc(CONTRACT, plain)
        doc.save()
        self.assertEqual((doc.credit_limit, doc.payment_term_days, len(doc.credit_lines)), (2500, 15, 1))


class TestDocumentSchedule(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.uah = make_currency("UAH").name
        self.org = make_organization().name
        self.customer = make_counterparty(is_customer=1).name
        self.terms = make_terms([("prepayment", 30, "document_date", 0), ("credit", 70, "document_date", 30)]).name
        self.contract = make_counterparty_contract(
            counterparty=self.customer, organization=self.org, contract_kind="with_customer",
            settlement_currency=self.uah, payment_terms=self.terms,
        ).name

    def _invoice(self, **values):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        return make_invoice_for_payment(organization=self.org, counterparty=self.customer, contract=self.contract,
                                        currency=self.uah, posting_date="2026-06-15", **values)

    def test_invoice_takes_terms_and_writes_calendar(self):
        invoice = self._invoice()
        self.assertEqual(invoice.payment_terms, self.terms)
        self.assertEqual(
            [(str(r.payment_date), r.payment_percent, r.payment_amount, r.stage_kind) for r in invoice.payment_schedule],
            [("2026-06-15", 30, 30, "prepayment"), ("2026-07-15", 70, 70, "credit")],
        )
        self.assertEqual(str(invoice.due_date), "2026-07-15")
        invoice.submit()
        self.assertEqual(
            [(str(r.payment_date), r.direction, r.movement, r.amount_currency) for r in calendar_rows(invoice.name)],
            [("2026-06-15", "receipt", "receipt", 30), ("2026-07-15", "receipt", "receipt", 70)],
        )

    def test_schedule_changed_in_document(self):
        invoice = self._invoice()
        invoice.payment_schedule[0].payment_percent = 50
        invoice.payment_schedule[0].payment_date = "2026-06-20"
        invoice.save()
        self.assertEqual([r.payment_amount for r in invoice.payment_schedule], [50, 70])
        with self.assertRaises(frappe.ValidationError) as ctx:
            invoice.submit()
        self.assertIn("Сума відсотків графіка платежів має дорівнювати 100 % (зараз 120 %)", str(ctx.exception))
        invoice.reload()
        invoice.payment_schedule[1].payment_percent = 50
        invoice.save()
        invoice.submit()
        self.assertEqual([(str(r.payment_date), r.amount_currency) for r in calendar_rows(invoice.name)],
                         [("2026-06-20", 50), ("2026-07-15", 50)])

    def test_form_rebuilds_schedule_by_terms(self):
        from beeone_app.settlements import payment_schedule

        invoice = self._invoice()
        other = make_terms([("credit", 100, "document_date", 14)]).name
        invoice.payment_terms = other
        payment_schedule.fill_from_terms(invoice)
        self.assertEqual([(str(r.payment_date), r.payment_percent) for r in invoice.payment_schedule], [("2026-06-29", 100)])

    def test_stage_dates_by_base(self):
        """А1: the order date and the shipment date of the order of an invoice."""
        from beeone_app.settlements import payment_schedule

        doc = frappe._dict(doctype="Sales Invoice for Payment", posting_date="2026-06-15", customer_order=None)
        terms = make_terms([("prepayment", 50, "order_date", -3), ("after_shipment", 50, "shipment_date", 5)]).name
        self.assertEqual([str(r["payment_date"]) for r in payment_schedule.terms_rows(doc, terms)], ["2026-06-12", "2026-06-20"])

    def test_supplier_receipt_schedule(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        supplier = make_counterparty(is_supplier=1).name
        contract = make_counterparty_contract(counterparty=supplier, organization=self.org, contract_kind="with_supplier",
                                              settlement_currency=self.uah, payment_terms=self.terms).name
        receipt = make_purchase_receipt(organization=self.org, counterparty=supplier, contract=contract, currency=self.uah)
        receipt.submit()
        rows = calendar_rows(receipt.name)
        total = float(receipt.document_amount)
        self.assertEqual([(str(r.payment_date), r.direction) for r in rows], [("2026-06-15", "payment"), ("2026-07-15", "payment")])
        self.assertAlmostEqual(sum(r.amount_currency for r in rows), total, 2)

    def test_payments_close_stages_fifo(self):
        """А6/А7: a payment by the contract closes the earliest stage first."""
        from beeone_app.settlements import schedule_state
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.money import make_bank_receipt, make_cash_receipt_payment_detail

        invoice = self._invoice()
        invoice.submit()
        receipt = make_bank_receipt(
            organization=self.org, counterparty=self.customer, posting_date="2026-06-20",
            bank_account=make_bank_account(owner=self.org, currency=self.uah).name,
            payment_details=[make_cash_receipt_payment_detail(contract=self.contract, payment_amount=50, settlement_amount=50)],
            document_amount=50,
        )
        receipt.submit()
        stages = schedule_state.stages({"planning_document": invoice.name}, "2026-08-01")
        self.assertEqual([(s["plan"], s["paid"], s["rest"], s["overdue_days"]) for s in stages], [(30, 30, 0, 0), (70, 20, 50, 17)])
        # the expense rows of the calendar are dated by the stages (FIFO)
        expense = [(str(r.payment_date), r.amount_currency) for r in calendar_rows(invoice.name) if r.movement == "expense"]
        self.assertEqual(sorted(expense), [("2026-06-15", -30), ("2026-07-15", -20)])


class TestCreditControl(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.uah = make_currency("UAH").name
        self.usd = make_currency("USD").name
        self.org = make_organization().name

    def _contract(self, kind, lines):
        party = make_counterparty(is_customer=int(kind == "with_customer"), is_supplier=int(kind == "with_supplier")).name
        contract = make_counterparty_contract(counterparty=party, organization=self.org, contract_kind=kind,
                                              settlement_currency=self.uah, credit_lines=lines)
        return party, contract

    def _invoice(self, party, contract, amount=300):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        invoice = make_invoice_for_payment(organization=self.org, counterparty=party, contract=contract.name,
                                           currency=self.uah, posting_date="2026-06-15")
        invoice.inventory[0].price = invoice.inventory[0].amount = invoice.inventory[0].total = amount
        invoice.save()
        return invoice

    def test_customer_limit_in_line_currency(self):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        party, contract = self._contract("with_customer", [
            {"currency": self.uah, "credit_limit": 1000, "control_mode": "block"},
            {"currency": self.usd, "credit_limit": 1, "control_mode": "block"},
        ])
        make_customer_settlements_row(party, contract.name, 800)
        invoice = self._invoice(party, contract)
        with self.assertRaises(frappe.ValidationError) as ctx:
            invoice.submit()
        self.assertIn(f"Перевищено ліміт заборгованості за договором „{contract.contract_name}“: борг 800 UAH, ліміт 1000 UAH",
                      str(ctx.exception))
        # within the limit: the USD line (debt 0 in USD, no conversion) does not matter for a UAH document
        self._invoice(party, contract, amount=200).submit()

    def test_warning_mode_and_override(self):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        party, contract = self._contract("with_customer", [{"currency": self.uah, "credit_limit": 1000, "control_mode": "warning"}])
        make_customer_settlements_row(party, contract.name, 800)
        frappe.local.message_log = []
        invoice = self._invoice(party, contract)
        invoice.submit()
        self.assertIn("Перевищено ліміт заборгованості", str(frappe.local.message_log))
        # «Заборона» is passed by the role «Відвантаження понад ліміт»
        line = frappe.get_doc(LINE, {"parent": contract.name})
        line.db_set("control_mode", "block")
        frappe.get_doc({"doctype": "Has Role", "parent": frappe.session.user, "parenttype": "User", "parentfield": "roles",
                        "role": OVERRIDE}).db_insert()
        self._invoice(party, contract).submit()

    def test_customer_overdue_days(self):
        party, contract = self._contract("with_customer", [
            {"currency": self.uah, "credit_limit": 0, "control_overdue": 1, "allowed_overdue_days": 5, "control_mode": "block"},
        ])
        post_payment_calendar(self.org, "OLD-PLAN", "2026-06-01", direction="receipt", amount_currency=100, currency=self.uah,
                              counterparty=party, contract=contract.name, planning_document_type="Sales Shipment")
        invoice = self._invoice(party, contract)
        with self.assertRaises(frappe.ValidationError) as ctx:
            invoice.submit()
        self.assertIn(f"За договором „{contract.contract_name}“ є прострочені платежі у UAH: 14 дн. (допустимо 5 дн.)",
                      str(ctx.exception))
        frappe.db.set_value(LINE, {"parent": contract.name}, "allowed_overdue_days", 20)
        invoice.reload()
        invoice.submit()

    def test_supplier_limit_blocks_receipt(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt, make_supplier_invoice_for_payment
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        party, contract = self._contract("with_supplier", [{"currency": self.uah, "credit_limit": 100, "control_mode": "block"}])
        make_supplier_settlements_row(party, contract.name, 90)
        receipt = make_purchase_receipt(organization=self.org, counterparty=party, contract=contract.name, currency=self.uah)
        with self.assertRaises(frappe.ValidationError) as ctx:
            receipt.submit()
        self.assertIn(
            f"Перевищено кредитний ліміт постачальника за договором „{contract.contract_name}“: наш борг 90 UAH, ліміт 100 UAH",
            str(ctx.exception),
        )
        invoice = make_supplier_invoice_for_payment(organization=self.org, counterparty=party, contract=contract.name, currency=self.uah)
        with self.assertRaises(frappe.ValidationError):
            invoice.submit()
        frappe.db.set_value(LINE, {"parent": contract.name}, "control_mode", "warning")
        frappe.local.message_log = []
        receipt.reload()
        receipt.submit()
        self.assertIn("наш борг 90 UAH", str(frappe.local.message_log))

    def test_supplier_debt_in_other_currency_line(self):
        """А4 step 3: a line in another currency counts the open stages in that currency only — no conversion."""
        from beeone_app.settlements import credit_control
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        party, contract = self._contract("with_supplier", [{"currency": self.usd, "credit_limit": 100, "control_mode": "block"}])
        make_supplier_settlements_row(party, contract.name, 5000)
        post_payment_calendar(self.org, "USD-PLAN", "2026-06-01", direction="payment", amount_currency=40, currency=self.usd,
                              counterparty=party, contract=contract.name, planning_document_type="Purchase Receipt")
        self.assertEqual(credit_control.line_debt("supplier", contract.name, self.usd, self.uah, "2026-06-15"), 40)
        self.assertEqual(credit_control.line_debt("supplier", contract.name, self.uah, self.uah, "2026-06-15"), 5000)
        self.assertEqual(credit_control.line_overdue_days("supplier", contract.name, self.usd, "2026-06-15"), 14)

    def test_inactive_line_is_not_controlled(self):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        party, contract = self._contract("with_customer", [
            {"currency": self.uah, "credit_limit": 10, "control_mode": "block", "valid_to": "2026-05-31"},
        ])
        make_customer_settlements_row(party, contract.name, 800)
        self._invoice(party, contract).submit()


class TestReportsWidgetReminders(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.uah = make_currency("UAH").name
        self.usd = make_currency("USD").name
        self.org = make_organization().name
        self.customer = make_counterparty(is_customer=1).name
        self.contract = make_counterparty_contract(
            counterparty=self.customer, organization=self.org, contract_kind="with_customer", settlement_currency=self.uah,
            credit_lines=[{"currency": self.uah, "credit_limit": 1000, "control_overdue": 1, "allowed_overdue_days": 10}],
        ).name
        plan = dict(counterparty=self.customer, contract=self.contract, planning_document_type="Sales Shipment")
        post_payment_calendar(self.org, "SH-1", "2026-05-01", amount_currency=100, currency=self.uah, **plan)  # 45 days
        post_payment_calendar(self.org, "SH-1", "2026-06-10", amount_currency=200, currency=self.uah, **plan)  # 5 days
        post_payment_calendar(self.org, "SH-1", "2026-05-01", amount_currency=-30, currency=self.uah, kind="expense", **plan)
        post_payment_calendar(self.org, "SH-2", "2026-07-01", amount_currency=50, currency=self.usd, **plan)  # not due

    def test_payment_schedule_report(self):
        from beeone_app.settlements.report.payment_schedule_report import payment_schedule_report as report

        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "direction": "Customers"})
        self.assertEqual(
            [(r["planning_document"], str(r["payment_date"]), r["currency"], r["plan"], r["paid"], r["rest"], r["overdue"], r["overdue_days"])
             for r in rows],
            [("SH-1", "2026-05-01", self.uah, 100, 30, 70, 70, 45), ("SH-1", "2026-06-10", self.uah, 200, 0, 200, 200, 5),
             ("SH-2", "2026-07-01", self.usd, 50, 0, 50, 0, 0)],
        )
        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "only_overdue": 1, "currency": self.uah})
        self.assertEqual(len(rows), 2)
        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "direction": "Suppliers"})
        self.assertEqual(rows, [])

    def test_aging_by_currency(self):
        from beeone_app.settlements.report.debt_aging_by_currency import debt_aging_by_currency as report

        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "direction": "All"})
        by_currency = {r["currency"]: r for r in rows if not r.get("is_total")}
        uah = by_currency[self.uah]
        self.assertEqual((uah["not_due"], uah["days_1_30"], uah["days_31_60"], uah["total"], uah["max_overdue_days"]), (0, 200, 70, 270, 45))
        self.assertEqual((by_currency[self.usd]["not_due"], by_currency[self.usd]["total"]), (50, 50))
        totals = {r["currency"]: r["total"] for r in rows if r.get("is_total")}
        self.assertEqual(totals, {self.uah: 270, self.usd: 50})

    def test_credit_line_usage(self):
        from beeone_app.settlements.report.credit_line_usage import credit_line_usage as report
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        make_customer_settlements_row(self.customer, self.contract, 250)
        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "direction": "Customers"})
        self.assertEqual(
            [(r["contract"], r["currency"], r["credit_limit"], r["debt"], r["free"], r["used_percent"], r["overdue_days"],
              r["allowed_overdue_days"], r["exceeded"]) for r in rows],
            [(self.contract, self.uah, 1000, 250, 750, 25, 45, 10, 1)],
        )
        _columns, rows = report.execute({"as_of_date": "2026-06-15", "organization": self.org, "direction": "Suppliers"})
        self.assertEqual(rows, [])

    def test_overdue_widget(self):
        from beeone_app.desk_widgets import overdue

        with self.on_date("2026-06-15"):
            data = overdue.overdue_payments({"organization": self.org})
        self.assertEqual([(t["currency"], t["amount"], t["count"]) for t in data["totals"]], [(self.uah, 270, 2)])
        self.assertEqual([(i["days"], i["amount"]) for i in data["items"]], [(45, 70), (5, 200)])
        self.assertEqual(data["open"]["report"], "Payment Schedule Report")
        with self.on_date("2026-06-15"):
            self.assertEqual(overdue.overdue_payments({"organization": self.org, "direction": "suppliers"}), {"empty": 1})
        from beeone_app.desk_widgets import beeone_widgets

        self.assertIn("beeone_app.overdue_payments", [t["type"] for t in beeone_widgets()["types"]])

    def test_reminder_to_responsible(self):
        from beeone_app.settlements import reminders
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.payroll import make_employee

        user = make_user().name
        employee = make_employee(user=user).name
        frappe.db.set_value("Counterparty", self.customer, "responsible", employee)
        self.assertEqual(reminders.send_payment_reminders("2026-06-15"), 1)
        self.assertEqual(reminders.send_payment_reminders("2026-06-15"), 0)  # one a day
        log = frappe.get_all("Notification Log", filters={"for_user": user}, fields=["subject", "email_content"])
        self.assertEqual(len(log), 1)
        self.assertTrue(log[0].subject.startswith("Платежі за графіком: 2 етапів, прострочено 2"))
        self.assertIn("SH-1", log[0].email_content)


class TestBulkSetup(BeeOneTestCase):
    def test_preview_then_apply_by_segment(self):
        from beeone_app.settlements.page.payment_terms_bulk_setup import payment_terms_bulk_setup as page

        uah = make_currency("UAH").name
        org = make_organization().name
        members = [make_counterparty(is_customer=1).name for _i in range(2)]
        outsider = make_counterparty(is_customer=1).name
        contracts = [make_counterparty_contract(counterparty=c, organization=org, contract_kind="with_customer",
                                                settlement_currency=uah).name for c in members]
        foreign = make_counterparty_contract(counterparty=outsider, organization=org, contract_kind="with_customer",
                                             settlement_currency=uah).name
        # one contract already has a line in UAH: it is changed, not duplicated
        doc = frappe.get_doc(CONTRACT, contracts[1])
        doc.append("credit_lines", {"currency": uah, "credit_limit": 5, "control_mode": "warning"})
        doc.save()
        segment = frappe.get_doc({"doctype": "Counterparty Segment", "segment_name": "Сегмент T-2779", "segment_kind": "static",
                                  "combine_mode": "all", "members": [{"counterparty": c} for c in members]}).insert(ignore_permissions=True)
        terms = make_terms([("credit", 100, "document_date", 21)]).name
        selection = {"segment": segment.name}
        changes = {"payment_terms": terms, "currency": uah, "credit_limit": 5000, "control_mode": "block",
                   "control_overdue": 1, "allowed_overdue_days": 7}
        rows = page.preview(selection, changes)
        self.assertEqual(sorted(r["contract"] for r in rows), sorted(contracts))
        texts = {r["contract"]: " | ".join(r["changes"]) for r in rows}
        self.assertIn(f"Кредитна лінія {uah}: додати", texts[contracts[0]])
        self.assertIn(f"Кредитна лінія {uah}: змінити", texts[contracts[1]])
        self.assertIn("Умови оплати:", texts[contracts[0]])
        # the preview writes nothing
        self.assertIsNone(frappe.db.get_value(CONTRACT, contracts[0], "payment_terms"))
        result = page.apply(selection, changes)
        self.assertEqual((sorted(result["changed"]), result["errors"]), (sorted(contracts), []))
        for name in contracts:
            contract = frappe.get_doc(CONTRACT, name)
            self.assertEqual((contract.payment_terms, contract.payment_term_days), (terms, 21))
            self.assertEqual([(l.currency, l.credit_limit, l.control_mode, l.control_overdue, l.allowed_overdue_days)
                              for l in contract.credit_lines], [(uah, 5000, "block", 1, 7)])
        self.assertIsNone(frappe.db.get_value(CONTRACT, foreign, "payment_terms"))
        self.assertTrue(all(r["changes"] == ["без змін"] for r in page.preview(selection, changes)))
        with self.assertRaises(frappe.ValidationError):
            page.preview({}, changes)
        with self.assertRaises(frappe.ValidationError):
            page.preview(selection, {})
