# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2336 (layer 2): the DATA of the reports over the reference set of posted documents.

The documents are in ``reference_dataset.py`` (D1…D15, one organization, November 2026). The expected values are counted by hand
from the documents of ``docs/`` (the rules of the postings: ``docs/бухоблік/проводки-документів.md``; the reports: the
``docs/<subsystem>/звіт-*.md`` files named next to each value) and NOT read from what the reports show. A report that disagrees
with the docs is a defect of the report: its test is marked ``expectedFailure`` and listed in DEFECTS below (report, expected from
the docs, actual); the code of the reports is not changed here.

Already covered elsewhere (not repeated, only referred to): the postings of every document kind — ``tests/ledger/test_t2267_posting_*``;
the trade cycle balances — ``tests/ledger/test_t2267_trade_cycle.py``; the structure of the reports (columns, filters, variants) —
the ``BUH-*``, ``SKL-*``, ``GRO-*``, ``ZAR-*`` structure tests of the subsystems; that every report builds without an error —
``tests/reports/test_reports_smoke.py`` (T-2335).

Hand count of the period 01–30.11.2026 (Дт − Кт; amounts in UAH, the entries are in the docstring of ``reference_dataset``):

====== ========= ======== ========= ============ =========================================================================
 acc.  opening   turn Дт  turn Кт   closing      from the documents
====== ========= ======== ========= ============ =========================================================================
 104   Дт 1 200      0        0      Дт 1 200     D11 (October)
 131        0        0      100      Кт 100       D12: 1 200 / 12 months
 152        0        0        0      0            Дт D8 1 200 and Кт D11 1 200, both in October
 281        0     1 200      600      Дт 600       Дт: D1 1 000 + D5 200; Кт: D3 400 + D5 200
 301        0       300      250      Дт 50        Дт D6 300; Кт D7 100 + D10 150
 311        0       500      400      Дт 100       Дт D4 500; Кт D2 400
 312        0     4 000        0      Дт 4 000     D13
 361        0       864      800      Дт 64        Дт D3 4 × 180 × 1.2; Кт D4 500 + D6 300
 401   Кт 1 200       0    4 000      Кт 5 200     D8 (October) and D13
 631        0       500    1 200      Кт 700       Кт D1 1 200; Дт D2 400 + D7 100
 641        0       200    1 944      Кт 1 744     Кт D14 144 + D9 PIT 1 800; Дт D15 200
 642        0         0      500      Кт 500       D9 military levy 5 % of 10 000
 643        0       144      144      0            Дт D14; Кт D3 (ВН-3)
 644        0       200      200      0            Дт D1 (ПН-3); Кт D15 (ПДВ-4)
 651        0         0    2 200      Кт 2 200     D9: 22 % of 10 000
 661        0     2 450   10 000      Кт 7 550     Кт D9; Дт PIT 1 800 + levy 500 + D10 150
 702        0       144      864      Кт 720       Кт D3 864; Дт D3 144 (ВН-3)
 902        0       400        0      Дт 400       D3: 4 pcs at the cost 100
  92        0    12 300        0      Дт 12 300    D9: 10 000 + 2 200; D12: 100
====== ========= ======== ========= ============ =========================================================================

(152: D8 gives Дт 152 / Кт 401 1 200 and D11 Дт 104 / Кт 152 1 200 in October, so 152 is 0 and is not shown in the ОСВ.)
Turnover of the month, both sides: 23 202 (D1 1 200 + D2 400 + D3 1 408 + D4 500 + D5 200 + D6 300 + D7 100 + D9 14 500 + D10 150 +
D12 100 + D13 4 000 + D14 144 + D15 200), 19 entries.

DEFECTS: all fixed — DEF-1…4 and DEF-6 (T-2502), DEF-5 (the nine reports implemented, T-2513); no test is marked
``expectedFailure`` (the record of the defects is kept below):

 DEF-1  «Оборотно-сальдова відомість», row «Разом» (``docs/бухоблік/звіт-осв.md`` § Перевірка правильності): opening Дт and Кт must
        be the sums of the first-level rows (1 200 / 1 200: Дт 104, Кт 401), actual 0 / 0 (the signed balances are added, so the
        two sides cancel). Test: ``test_osv_total_row_is_the_sum_of_the_first_level_rows``.
 DEF-2  «Запаси на складах» (``docs/склад/звіт-запаси-на-складах.md``): must give 4 pcs in warehouse A and 2 in B; actual — the report
        fails with ``UndefinedColumn s.basis_document_type`` (the query reads the column from the register «Запаси на складах»,
        which has no such column). Test: ``test_stock_in_warehouses_report``.
 DEF-3  «Касова книга» (``docs/гроші/звіт-касова-книга.md``): must give the sheets of 08.11 (receipt 300), 09.11 (payment 100) and
        30.11 (payment 150) with the closing 50; actual — ``GroupingError: "tabCash Balance.posting_date" must appear in the GROUP BY``.
        Test: ``test_cash_book``.
 DEF-4  «Банківський журнал» (``docs/гроші/звіт-банківський-журнал.md``): must give the receipt 500 of 06.11 and the payment 400 of
        07.11, the closing 100; actual — ``UndefinedColumn "organization"``. Test: ``test_bank_journal``.
 DEF-5  Stubs: «Розрахунки з покупцями», «Розрахунки з постачальниками», «Розрахунки за документами», «Дебіторка за термінами»,
        «Відомість майна», «Інвентарна картка», «Реєстр податкових накладних», «Закупівлі», «Картка субконто»: must show the figures
        of the dataset (customer 64, supplier 700, the sale D3 864 / paid 800 / balance 64, the asset 1 200 / wear 100, the tax
        invoice D14 720 + 144, the purchase D1 10 pcs / 1 000, the card of 361 of the customer); actual — the report returns the
        columns and no rows (``execute`` is a stub «rows are produced by the behavior tasks»). The tests of the nine reports.
 DEF-6  «Декларація з ПДВ» (``docs/звітність/декларація-пдв.md`` § Показники форми): the registered invoice D15 gives line 13 = 200,
        16 = 200, 17 = 0, 18 = 56; actual 13 = 0, 16 = 0, 17 = 144, 18 = 0. The credit is read with the filter
        ``erpn_reg_number not in ["", None]`` (``vat_return._credit``): on PostgreSQL ``NOT IN (…, NULL)`` is never true, so the query
        returns no rows (checked: the same query with ``!= ""`` returns the 200). Tests: ``test_vat_return_credit_and_balance`` and
        ``test_vat_return_credit_equals_the_turnover_of_644``.

Not covered (no document of their subsystem in the dataset, so there is no figure to count; the reports of CRM, manufacturing,
pricing, the item catalog, retail, services, budgeting, the counterparty dossier, the activity log, the orders analyses and the
cash-method book of income and expenses): they are checked for building by the smoke test (T-2335); extend the dataset when
the subsystem gets documents here.
"""

import importlib
import itertools
import unittest
from decimal import Decimal

import frappe
from frappe.beeone.registers.query import balance as register_balance
from frappe.beeone.registers.query import turnover as register_turnover_api

from beeone_app.ledger import queries
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.reports import reference_dataset as rd

TO = "2026-11-30"
_savepoints = itertools.count()


def d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


class ReportsDataCase(BeeOneTestCase):
    """One build of the reference set for the whole class; the tests only read, so nothing is rolled back between them."""

    ds = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ds = rd.build()

    @classmethod
    def tearDownClass(cls):
        frappe.db.rollback()
        super().tearDownClass()

    def tearDown(self):
        pass  # keep the reference set between the tests (the class rolls it back)

    # -- helpers ---------------------------------------------------------------------------------------------------

    def run_report(self, path, **filters):
        """(columns, rows, message) of the report ``beeone_app.<path>``; a failed query is rolled back to its savepoint, so the
        next test still reads the reference set."""
        module = importlib.import_module("beeone_app." + path)
        savepoint = f"rep{next(_savepoints)}"
        frappe.db.savepoint(savepoint)
        try:
            with self.on_date(TO):
                result = module.execute(filters)
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            raise
        columns, rows = result[0], result[1]
        return columns, rows, (result[2] if len(result) > 2 else None)

    def period(self, **extra):
        return {"organizations": [self.ds.organization], "organization": self.ds.organization,
                "date_from": rd.PERIOD_FROM, "date_to": rd.PERIOD_TO, **extra}

    def assertAmount(self, actual, expected, message):
        self.assertEqual(d(actual), d(expected), message)

    def ledger_sum(self, account, side, date_from=rd.PERIOD_FROM, date_to=TO):
        """Turnover of the account by the ledger queries (the ledger itself, not a report)."""
        rows = queries.turnover(self.ds.organization, [account], date_from, date_to)
        return sum((d(r["debit" if side == "dr" else "credit"]) for r in rows), Decimal(0))

    def ledger_balance(self, account, on_date):
        rows = queries.balance(self.ds.organization, [account], on_date)
        return sum((d(r["amount"]) for r in rows), Decimal(0))


# ===================================================================================================================
# The reference set itself: every document posts what docs/бухоблік/проводки-документів.md says (AC1)
# ===================================================================================================================


class TestReferenceDataset(ReportsDataCase):
    """The entries of D1…D15 by the rule codes of ``docs/бухоблік/проводки-документів.md`` (counted by hand, see the dataset)."""

    EXPECTED = {
        # ПН-1 Дт 281 Кт 631 10 × 100; ПН-3 Дт 644 Кт 631 VAT 20 %
        "D1": [("ПН-1", "281", "631", 1000), ("ПН-3", "6442", "631", 200)],
        "D2": [("СР-1", "631", "311", 400)],
        # ВН-1 Дт 361 Кт 702 4 × 180 + 20 %; ВН-3 Дт 702 Кт 643 VAT; ВН-4 Дт 902 Кт 281 4 × 100
        "D3": [("ВН-1", "361", "702", 864), ("ВН-3", "702", "6432", 144), ("ВН-4", "902", "281", 400)],
        "D4": [("НР-1", "311", "361", 500)],
        "D5": [("ПЗ-1", "281", "281", 200)],
        "D6": [("ПКО-1", "301", "361", 300)],
        "D7": [("ВКО-1", "631", "301", 100)],
        "D8": [("ОБ", "1521", "401", 1200)],
        # ЗП-1 Дт 92 Кт 661; ЗП-2 PIT 18 %; ЗП-3 military levy 5 %; ЗП-5 ESC 22 % (employer)
        "D9": [("ЗП-1", "92", "661", 10000), ("ЗП-2", "661", "6411", 1800), ("ЗП-3", "661", "642", 500),
               ("ЗП-5", "92", "651", 2200)],
        "D10": [("ВКО-5", "661", "301", 150)],
        "D11": [("ПОМ-2", "104", "1521", 1200)],
        "D12": [("НА-1", "92", "131", 100)],
        "D13": [("ОБ", "312", "401", 4000)],
        "D14": [("ПДВ-1", "6432", "6412", 144)],
        "D15": [("ПДВ-4", "6412", "6442", 200)],
    }

    def test_every_document_posts_the_entries_of_the_docs(self):
        for code, expected in self.EXPECTED.items():
            actual = [(rule, dr, cr, d(amount)) for rule, dr, cr, amount in rd.entries_of(self.ds.documents[code])]
            self.assertEqual(actual, [(rule, dr, cr, d(amount)) for rule, dr, cr, amount in expected], code)

    def test_the_stock_registers_after_the_purchase_sale_and_transfer(self):
        # Запаси на складах: A = 10 − 4 − 2 = 4, B = 2 (docs/склад/регістр-запаси-на-складах.md)
        by_warehouse = {r["warehouse"]: r["qty"] for r in register_balance(
            "Stock In Warehouses", at=TO, filters={"organization": self.ds.organization}, group_by=["warehouse"])}
        self.assertEqual(by_warehouse, {self.ds.warehouse_a: 4, self.ds.warehouse_b: 2})


# ===================================================================================================================
# Ledger reports: the figures of the table in the module docstring (AC2) and the checks between them (AC3)
# ===================================================================================================================

# account: (opening Дт−Кт, turnover Дт, turnover Кт, closing Дт−Кт) — see the table in the docstring of the module
HAND = {
    "104": (1200, 0, 0, 1200),
    "131": (0, 0, 100, -100),
    "152": (0, 0, 0, 0),
    "281": (0, 1200, 600, 600),
    "301": (0, 300, 250, 50),
    "311": (0, 500, 400, 100),
    "312": (0, 4000, 0, 4000),
    "361": (0, 864, 800, 64),
    "401": (-1200, 0, 4000, -5200),
    "631": (0, 500, 1200, -700),
    "641": (0, 200, 1944, -1744),
    "642": (0, 0, 500, -500),
    "643": (0, 144, 144, 0),
    "644": (0, 200, 200, 0),
    "651": (0, 0, 2200, -2200),
    "661": (0, 2450, 10000, -7550),
    "702": (0, 144, 864, -720),
    "902": (0, 400, 0, 400),
    "92": (0, 12300, 0, 12300),
}
TURNOVER_TOTAL = 23202


class TestLedgerReports(ReportsDataCase):
    def osv(self, **extra):
        return self.run_report("ledger.report.ledger_trial_balance.ledger_trial_balance", **self.period(**extra))

    def osv_row(self, code):
        _cols, rows, _msg = self.osv()
        for row in rows:
            if row.get("account_code") == code:
                return row
        # an account without any balance or turnover is not shown (the parameter «hide empty rows»): all its figures are 0
        return {f"{stage}_{side}": 0 for stage in ("opening", "turnover", "closing") for side in ("dr", "cr")}

    @staticmethod
    def net(row, stage):
        return d(row[f"{stage}_dr"]) - d(row[f"{stage}_cr"])

    # -- AC2: concrete rows and totals ------------------------------------------------------------------------------

    def test_osv_rows_of_the_accounts(self):
        """docs/бухоблік/звіт-осв.md § Колонки: opening, turnover Дт/Кт and closing balance per account (expanded balance off the
        first level: each account has only one side here, so the column values are the net balance by side)."""
        for account, (opening, turn_dr, turn_cr, closing) in HAND.items():
            row = self.osv_row(account)
            with self.subTest(account=account):
                self.assertAmount(self.net(row, "opening"), opening, f"ОСВ {account}: opening")
                self.assertAmount(row["turnover_dr"], turn_dr, f"ОСВ {account}: turnover Дт")
                self.assertAmount(row["turnover_cr"], turn_cr, f"ОСВ {account}: turnover Кт")
                self.assertAmount(self.net(row, "closing"), closing, f"ОСВ {account}: closing")

    def test_osv_turnover_total(self):
        """The turnover of the month is 23 202 on both sides (the sum of the amounts of the 19 entries, see the docstring)."""
        _cols, rows, _msg = self.osv()
        total = [r for r in rows if r.get("is_total")][0]
        self.assertAmount(total["turnover_dr"], TURNOVER_TOTAL, "ОСВ Разом: turnover Дт")
        self.assertAmount(total["turnover_cr"], TURNOVER_TOTAL, "ОСВ Разом: turnover Кт")

    # -- AC3: ОСВ debit = credit --------------------------------------------------------------------------------------

    def test_osv_debit_equals_credit_in_every_pair_of_columns(self):
        """docs/бухоблік/звіт-осв.md § Перевірка правильності: Σ Дт = Σ Кт for the opening, the turnover and the closing."""
        _cols, rows, _msg = self.osv()
        total = [r for r in rows if r.get("is_total")][0]
        for stage in ("opening", "turnover", "closing"):
            self.assertAmount(total[f"{stage}_dr"], total[f"{stage}_cr"], f"ОСВ Разом: {stage} Дт ≠ Кт")
        first_level = [r for r in rows if not r.get("indent") and not r.get("is_total") and r.get("account_code")]
        for stage in ("opening", "turnover", "closing"):
            self.assertAmount(sum(d(r[f"{stage}_dr"]) for r in first_level), sum(d(r[f"{stage}_cr"]) for r in first_level),
                              f"ОСВ rows: Σ {stage} Дт ≠ Σ Кт")

    # -- AC3: sum of the detail rows = «Разом» ------------------------------------------------------------------------

    def test_osv_total_row_is_the_sum_of_the_first_level_rows(self):
        """docs/бухоблік/звіт-осв.md § Перевірка правильності: «Разом» = Σ of the first-level accounts in each of the 6 columns.
        Expected opening 1 200 / 1 200 (Дт 104, Кт 401); actual the row shows 0 / 0."""
        _cols, rows, _msg = self.osv()
        total = [r for r in rows if r.get("is_total")][0]
        first_level = [r for r in rows if not r.get("indent") and not r.get("is_total") and r.get("account_code")]
        for column in ("opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr"):
            self.assertAmount(total[column], sum(d(r[column]) for r in first_level), f"ОСВ Разом ≠ Σ rows: {column}")

    # -- AC3: ОСВ = card = general ledger = analysis = turnover of the account -------------------------------------------

    def figures_osv(self, account):
        row = self.osv_row(account)
        return (d(row["turnover_dr"]), d(row["turnover_cr"]), self.net(row, "closing"))

    def figures_card(self, account):
        _cols, rows, _msg = self.run_report("ledger.report.ledger_account_card.ledger_account_card",
                                            **self.period(account=account))
        turnover = [r for r in rows if r.get("registrar") == "Обороти за період"][0]
        closing = [r for r in rows if r.get("registrar") == "Сальдо на кінець"][0]["running_balance"]  # "64,00 Д"
        amount, _, side = closing.rpartition(" ")
        value = d(amount.replace("\xa0", "").replace(" ", "").replace(",", "."))
        return (d(turnover["debit"]), d(turnover["credit"]), value if side != "К" else -value)

    def figures_general_ledger(self, account):
        _cols, rows, _msg = self.run_report("ledger.report.general_ledger.general_ledger", **self.period())
        first_level = account[:2]
        row = [r for r in rows if r.get("drill_account") == first_level and r.get("is_total")][0]
        return (d(row["turnover_dr"]), d(row["turnover_cr"]), d(row["closing_dr"]) - d(row["closing_cr"]))

    def figures_analysis(self, account):
        _cols, rows, _msg = self.run_report("ledger.report.ledger_account_analysis.ledger_account_analysis",
                                            **self.period(account=account))
        turnover = [r for r in rows if r.get("corr_account") == "Обороти за період"][0]
        closing = [r for r in rows if r.get("corr_account") == "Сальдо на кінець"][0]
        value = d(closing.get("closing"))
        return (d(turnover["turnover_dr"]), d(turnover["turnover_cr"]), value if closing.get("balance_side") != "К" else -value)

    def figures_turnover(self, account):
        _cols, rows, _msg = self.run_report("ledger.report.ledger_account_turnover.ledger_account_turnover",
                                            **self.period(account=account))
        total = rows[-1]
        return (d(total["turnover_dr"]), d(total["turnover_cr"]), d(total["closing_dr"]) - d(total["closing_cr"]))

    # the accounts that are alone in their first-level group, so the general ledger (by first-level accounts) is comparable
    COMPARED = ("361", "631", "281", "661", "702")

    def test_osv_equals_the_account_card(self):
        for account in self.COMPARED:
            with self.subTest(account=account):
                self.assertEqual(self.figures_osv(account), self.figures_card(account),
                                 f"«ОСВ» ≠ «Картка рахунку» for {account} (turnover Дт, turnover Кт, closing)")

    def test_osv_equals_the_general_ledger(self):
        for account in self.COMPARED:
            with self.subTest(account=account):
                self.assertEqual(self.figures_osv(account), self.figures_general_ledger(account),
                                 f"«ОСВ» ≠ «Головна книга» for {account}")

    def test_osv_equals_the_account_analysis(self):
        for account in self.COMPARED:
            with self.subTest(account=account):
                self.assertEqual(self.figures_osv(account), self.figures_analysis(account),
                                 f"«ОСВ» ≠ «Аналіз рахунку» for {account}")

    def test_osv_equals_the_account_turnover(self):
        for account in self.COMPARED:
            with self.subTest(account=account):
                self.assertEqual(self.figures_osv(account), self.figures_turnover(account),
                                 f"«ОСВ» ≠ «Обороти рахунку» for {account}")

    def test_the_hand_count_equals_the_ledger(self):
        """The table of the docstring against the ledger itself (not a report): the count of the docs and the books agree."""
        for account, (_opening, turn_dr, turn_cr, closing) in HAND.items():
            with self.subTest(account=account):
                self.assertAmount(self.ledger_sum(account, "dr"), turn_dr, f"ledger {account}: turnover Дт")
                self.assertAmount(self.ledger_sum(account, "cr"), turn_cr, f"ledger {account}: turnover Кт")
                self.assertAmount(self.ledger_balance(account, TO), closing, f"ledger {account}: closing")

    # -- AC2: the other ledger reports ----------------------------------------------------------------------------------

    def test_account_card_lines_of_361(self):
        """docs/бухоблік/звіт-картка-рахунку.md: the lines of 361 in date order with the corresponding account."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_account_card.ledger_account_card", **self.period(account="361"))
        lines = [(str(r["posting_date"]), r["corr_account"], d(r.get("debit")), d(r.get("credit")))
                 for r in rows if r.get("posting_date")]
        self.assertEqual(lines, [("2026-11-05", "702", d(864), d(0)), ("2026-11-06", "311", d(0), d(500)),
                                 ("2026-11-08", "301", d(0), d(300))])

    def test_account_analysis_of_361_by_corresponding_accounts(self):
        """docs/бухоблік/звіт-аналіз-рахунку.md: 361 against 702 (Дт 864), 311 (Кт 500) and 301 (Кт 300)."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_account_analysis.ledger_account_analysis",
                                            **self.period(account="361"))
        by_corr = {r["corr_code"]: (d(r["turnover_dr"]), d(r["turnover_cr"])) for r in rows if r.get("corr_code")}
        self.assertEqual(by_corr, {"702": (d(864), d(0)), "311": (d(0), d(500)), "301": (d(0), d(300))})

    def test_journal_of_postings_has_the_19_entries_of_the_month(self):
        """docs/бухоблік/звіт-журнал-проводок.md: every entry of the month once; the sum of the amounts is 23 202."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_journal.ledger_journal", **self.period())
        entries = [r for r in rows if r.get("registrar_type")]
        total = [r for r in rows if not r.get("registrar_type")][0]
        self.assertEqual(len(entries), 19, "«Журнал проводок»: number of entries")
        self.assertAmount(sum(d(r["amount"]) for r in entries), TURNOVER_TOTAL, "«Журнал проводок»: Σ amount")
        self.assertAmount(total["amount"], sum(d(r["amount"]) for r in entries), "«Журнал проводок»: Разом ≠ Σ rows")

    def test_chess_sheet_total_is_the_turnover_of_the_month(self):
        """docs/бухоблік/звіт-шахова-відомість.md: the matrix Дт × Кт; the total row and the column «total» equal 23 202, the
        sum of the rows equals the total row."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_chess_sheet.ledger_chess_sheet", **self.period())
        total = [r for r in rows if r.get("is_total")][0]
        body = [r for r in rows if not r.get("is_total")]
        self.assertAmount(total["total"], TURNOVER_TOTAL, "«Шахова відомість»: Усього")
        self.assertAmount(sum(d(r["total"]) for r in body), total["total"], "«Шахова відомість»: Σ rows ≠ Усього")
        cr_columns = [k for k in total if k.startswith("cr:")]
        self.assertAmount(sum(d(total[k]) for k in cr_columns), total["total"], "«Шахова відомість»: Σ columns ≠ Усього")

    def test_journal_order_of_361(self):
        """docs/бухоблік/звіт-журнал-ордер.md: the credit turnovers of 361 are 301 → 300, 311 → 500 (800), the debit — 702 → 864."""
        _cols, rows, _msg = self.run_report("ledger.report.journal_order.journal_order", **self.period(account="361"))
        amounts = [d(r["amount"]) for r in rows if r.get("amount") is not None]
        self.assertEqual(amounts, [d(300), d(500), d(800), d(864), d(864)])

    def test_subconto_trial_balance_of_361_by_counterparty(self):
        """docs/бухоблік/звіт-осв-по-субконто.md: the customer owes 64 (Дт 864, Кт 800)."""
        _cols, rows, _msg = self.run_report(
            "ledger.report.ledger_subconto_trial_balance.ledger_subconto_trial_balance",
            **self.period(levels=["counterparty"], accounts=["361"]))
        customer = [r for r in rows if r.get("object_value") == self.ds.customer][0]
        self.assertEqual((d(customer["turnover_dr"]), d(customer["turnover_cr"]), d(customer["closing_dr"])),
                         (d(864), d(800), d(64)), "«ОСВ по субконто» 361 / customer")

    def test_subconto_analysis_by_counterparty_sums_to_the_account(self):
        """docs/бухоблік/звіт-аналіз-субконто.md: for the customer 361 Дт 864 / Кт 800 and 643 Дт 144 / Кт 144."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_subconto_analysis.ledger_subconto_analysis",
                                            **self.period(subconto_kind="counterparty", accounts=["361"]))
        customer_361 = [r for r in rows if r.get("label") == "361" and r.get("subconto_value") == self.ds.customer][0]
        self.assertEqual((d(customer_361["turnover_dr"]), d(customer_361["turnover_cr"])), (d(864), d(800)))

    def test_express_check_lists_the_unclosed_period_only(self):
        """docs/бухоблік/звіт-експрес-перевірка.md § Перевірки: no account has a balance of the wrong side after D8 and D15 (152
        and 644 are 0), no negative cash; the only problem is that November is not closed."""
        _cols, rows, _msg = self.run_report("ledger.report.accounting_express_check.accounting_express_check", **self.period())
        kinds = sorted(r["kind"] for r in rows if r.get("document") and r.get("kind"))
        self.assertEqual(kinds, ["closing_not_done"])

    def test_income_statement_f2_small_form(self):
        """docs/бухоблік/звіт-ф2-фінансові-результати.md (the 2-м folding of § Варіанти звіту): 2000 = ЧК(702) = 864 − 144 = 720;
        2050 = ЧД(902) = 400; 2180 + 2270 = ЧД(92) = 12 300; 2285 = 2050 + 2180 + 2270 = 12 700; 2290 = 2280 − 2285 = −11 980 (the dataset policy is
        the small form: the lines of 2-м, T-2833)."""
        _cols, rows, _msg = self.run_report("ledger.report.income_statement_f2.income_statement_f2",
                                            organization=self.ds.organization, report_date="2026-12-31", unit="грн")
        lines = {r["line_code"]: d(r["current"]) for r in rows}
        self.assertEqual({k: lines[k] for k in ("2000", "2050", "2285", "2290", "2350")},
                         {"2000": d(720), "2050": d(400), "2285": d(12700), "2290": d(-11980), "2350": d(-11980)})
        self.assertEqual(lines["2180"] + lines["2270"], d(12300))
        self.assertNotIn("2165", lines)

    def f1_lines(self, statement_form="full"):
        _cols, rows, message = self.run_report("ledger.report.balance_sheet_f1.balance_sheet_f1",
                                               organization=self.ds.organization, report_date="2026-12-31", unit="грн",
                                               statement_form=statement_form)
        return {r["line_code"]: d(r["closing"]) for r in rows}, message

    def test_balance_sheet_f1_small_form_has_the_lines_of_the_form_only(self):
        """T-2833, НП(С)БО 25 Додаток 1: the lines of the form always, the others folded, the balance still equal."""
        lines, message = self.f1_lines("small")
        for code in ("1101", "1104", "1130", "1166", "1167", "1510", "1515", "1635", "1640", "1660"):
            self.assertNotIn(code, lines)
        for code in ("1000", "1010", "1103", "1165", "1195", "1695"):
            self.assertIn(code, lines)
        self.assertAmount(lines["1100"], 600, "«Ф1-м»: Запаси")
        self.assertAmount(lines["1300"], lines["1900"], "«Ф1-м»: Баланс активу ≠ пасиву")
        self.assertNotIn("Актив не дорівнює пасиву", message or "")
        micro, _message = self.f1_lines("micro")
        self.assertEqual([c for c in micro if c in ("1000", "1001", "1621", "1136")], [])
        self.assertAmount(micro["1300"], lines["1300"], "«Ф1-мс»: Баланс")

    def test_balance_sheet_f1_lines(self):
        """docs/бухоблік/звіт-ф1-баланс.md § Рядки: 1011 = СД(10) = 1 200; 1012 = СК(131) = 100; 1010 = 1 100; 1104 = СД(28) = 600;
        1125 = РСД(361) = 64; 1166 = СД(30) = 50; 1167 = СД(31) = 311 + 312 = 4 100; 1400 = СК(40) = 5 200; 1420 = −(P&L) = −11 980;
        1615 = РСК(631) = 700; 1620 = РСК(641) + РСК(642) = 1 800 (PIT) + 500: the balance of 641 is expanded by the tax kind (РС), so the VAT sub-balance
        Дт 56 (credit 200 − liabilities 144) is not netted against the PIT, it goes to the asset 1135 = РСД(641) = 56;
        1625 = РСК(651) = 2 200; 1630 = РСК(661) = 7 550."""
        lines, _message = self.f1_lines()
        expected = {"1011": 1200, "1012": 100, "1010": 1100, "1104": 600, "1100": 600, "1125": 64, "1166": 50, "1167": 4100,
                    "1165": 4150, "1135": 56, "1195": 4870, "1300": 5970, "1400": 5200, "1420": -11980,
                    "1495": -6780, "1615": 700, "1620": 2300, "1625": 2200, "1630": 7550, "1695": 12750, "1900": 5970}
        self.assertEqual({k: lines[k] for k in expected}, {k: d(v) for k, v in expected.items()})

    def test_balance_sheet_f1_assets_equal_liabilities(self):
        """docs/бухоблік/звіт-ф1-баланс.md § Перевірка правильності: 1300 = 1900 (5 970 = 5 970 here: every account of the dataset
        is on a line of the form) and the red message «Актив не дорівнює пасиву» is absent."""
        lines, message = self.f1_lines()
        self.assertAmount(lines["1300"], lines["1900"], "«Ф1»: Баланс активу ≠ Баланс пасиву")
        self.assertAmount(lines["1300"], 5970, "«Ф1»: Баланс активу")
        self.assertNotIn("Актив не дорівнює пасиву", message or "")

    def test_the_net_result_of_f2_is_the_change_of_line_1420_of_f1(self):
        """docs/бухоблік/звіт-ф1-баланс.md § Перевірка правильності: Δ1420 = 2350 of Ф2 when the capital is changed by no other
        operation (D8 and D13 only touch 401)."""
        lines, _message = self.f1_lines()
        _cols, rows, _msg = self.run_report("ledger.report.income_statement_f2.income_statement_f2",
                                            organization=self.ds.organization, report_date="2026-12-31", unit="грн")
        net = {r["line_code"]: d(r["current"]) for r in rows}["2350"]
        self.assertAmount(lines["1420"], net, "«Ф1» 1420 ≠ «Ф2» 2350")


# ===================================================================================================================
# Inventory reports vs the register «Запаси» / «Запаси на складах» (Balance API)
# ===================================================================================================================


class TestInventoryReports(ReportsDataCase):
    def warehouse_rows(self):
        _cols, rows, _msg = self.run_report("inventory.report.stock_balance_report.stock_balance_report",
                                            organization=self.ds.organization, date_from=rd.PERIOD_FROM, date_to=TO)
        titles = {w: frappe.db.get_value("Business Unit", w, "title") or w for w in (self.ds.warehouse_a, self.ds.warehouse_b)}
        by_title = {r["group"]: r for r in rows if r.get("indent") == 0}
        return {w: by_title[title] for w, title in titles.items() if title in by_title}, titles

    def test_stock_balance_by_warehouse(self):
        """docs/склад/звіт-залишки-запасів.md: A — receipt 10 (D1), expense 6 (sale 4 + transfer 2), closing 4 at the cost 100 = 400;
        B — receipt 2 (D5), closing 2 = 200 (ПЗ-1 moves the cost 100 per piece)."""
        rows, _titles = self.warehouse_rows()
        a, b = rows[self.ds.warehouse_a], rows[self.ds.warehouse_b]
        self.assertEqual((a["opening_qty"], a["receipt_qty"], a["expense_qty"], a["closing_qty"]), (0, 10, 6, 4), "warehouse A, qty")
        self.assertEqual((a["receipt_cost"], a["expense_cost"], a["closing_cost"]), (1000, 600, 400), "warehouse A, cost")
        self.assertEqual((b["opening_qty"], b["receipt_qty"], b["expense_qty"], b["closing_qty"]), (0, 2, 0, 2), "warehouse B, qty")
        self.assertEqual((b["receipt_cost"], b["closing_cost"]), (200, 200), "warehouse B, cost")

    def test_stock_balance_report_equals_the_register(self):
        """«Залишки запасів» = the balances of the registers «Запаси на складах» (qty) and «Запаси» (cost) by the Balance API."""
        rows, _titles = self.warehouse_rows()
        qty = {r["warehouse"]: r["qty"] for r in register_balance(
            "Stock In Warehouses", at=TO, filters={"organization": self.ds.organization}, group_by=["warehouse"])}
        cost = {r["warehouse"]: r["amount"] for r in register_balance(
            "Stock", at=TO, filters={"organization": self.ds.organization}, group_by=["warehouse"])}
        for warehouse, row in rows.items():
            with self.subTest(warehouse=warehouse):
                self.assertEqual(row["closing_qty"], qty[warehouse], "«Залишки запасів» closing qty ≠ register «Запаси на складах»")
                self.assertEqual(row["closing_cost"], cost[warehouse], "«Залишки запасів» closing cost ≠ register «Запаси»")

    def test_stock_balance_cost_equals_the_ledger_281(self):
        """«Залишки запасів» closing cost (400 + 200) = the closing balance of 281 in the ОСВ (600)."""
        rows, _titles = self.warehouse_rows()
        self.assertAmount(sum(d(r["closing_cost"]) for r in rows.values()), self.ledger_balance("281", TO),
                          "«Залишки запасів» ≠ «ОСВ» 281")

    def test_stock_in_warehouses_report(self):
        """docs/склад/звіт-запаси-на-складах.md: 4 pcs in A, 2 in B (= the register «Запаси на складах»). The report fails."""
        _cols, rows, _msg = self.run_report("inventory.report.warehouse_stock_report.warehouse_stock_report",
                                            organization=self.ds.organization, date=TO)
        quantities = sorted(r["qty"] for r in rows if r.get("qty"))
        self.assertIn(4, quantities)
        self.assertIn(2, quantities)

    def test_reservations_report_shows_the_free_stock(self):
        """docs/склад/звіт-резерви.md: nothing is reserved or ordered, so the free stock of the item is 4 + 2 = 6."""
        _cols, rows, _msg = self.run_report("inventory.report.stock_reservations_report.stock_reservations_report",
                                            organization=self.ds.organization)
        item = [r for r in rows if r.get("indent") == 0][0]
        self.assertEqual((item["demand_qty"], item["reserved_qty"], item["free_qty"]), (0, 0, 6))


# ===================================================================================================================
# Settlements: the registers and the reports against 361 / 631 / 371 / 681
# ===================================================================================================================


class TestSettlementsReports(ReportsDataCase):
    def register(self, name, counterparty):
        rows = register_balance(name, at=TO, filters={"organization": self.ds.organization, "counterparty": counterparty},
                                group_by=["counterparty"])
        return d(rows[0]["amount"]) if rows else d(0)

    def test_customer_settlements_register_equals_361(self):
        """docs/взаєморозрахунки/регістр-розрахунки-з-покупцями.md: the customer's debt 864 − 500 − 300 = 64 = the closing Дт 361."""
        self.assertAmount(self.register("Customer Settlements", self.ds.customer), 64, "register «Розрахунки з покупцями»")
        self.assertAmount(self.register("Customer Settlements", self.ds.customer), self.ledger_balance("361", TO),
                          "«Розрахунки з покупцями» ≠ «ОСВ» 361")

    def test_supplier_settlements_register_equals_631(self):
        """docs/взаєморозрахунки/регістр-розрахунки-з-постачальниками.md: 1 200 − 400 − 100 = 700 = the closing Кт 631."""
        self.assertAmount(self.register("Supplier Settlements", self.ds.supplier), 700, "register «Розрахунки з постачальниками»")
        self.assertAmount(self.register("Supplier Settlements", self.ds.supplier), -self.ledger_balance("631", TO),
                          "«Розрахунки з постачальниками» ≠ «ОСВ» 631")

    def test_no_advances_371_681(self):
        """There are no advances: 371 and 681 are 0 in the ledger, and the registers hold no advance rows."""
        self.assertAmount(self.ledger_balance("371", TO), 0, "ОСВ 371")
        self.assertAmount(self.ledger_balance("681", TO), 0, "ОСВ 681")

    def test_customer_settlements_report(self):
        """docs/взаєморозрахунки/звіт-розрахунки-з-покупцями.md: the customer, closing debt 64 (turnover Дт 864, Кт 800)."""
        _cols, rows, _msg = self.run_report("settlements.report.customer_settlements_report.customer_settlements_report",
                                            **self.period(period_from=rd.PERIOD_FROM, period_to=rd.PERIOD_TO))
        self.assertEqual(len(rows), 1, "«Розрахунки з покупцями»: one customer expected")
        self.assertEqual(tuple(d(rows[0][k]) for k in ("debt_opening", "receipt", "expense", "debt_closing")),
                         (d(0), d(864), d(800), d(64)))

    def test_supplier_settlements_report(self):
        """docs/взаєморозрахунки/звіт-розрахунки-з-постачальниками.md: the supplier, closing debt 700 (Кт 1 200, Дт 500)."""
        _cols, rows, _msg = self.run_report("settlements.report.supplier_settlements_report.supplier_settlements_report",
                                            **self.period(period_from=rd.PERIOD_FROM, period_to=rd.PERIOD_TO))
        self.assertEqual(len(rows), 1, "«Розрахунки з постачальниками»: one supplier expected")
        self.assertAmount(rows[0]["debt_closing"], 700, "«Розрахунки з постачальниками»: closing debt")

    def test_settlements_by_documents_report(self):
        """docs/взаєморозрахунки/звіт-за-документами.md: the sale D3 — amount 864, paid 800, balance 64."""
        _cols, rows, _msg = self.run_report("settlements.report.settlements_by_documents.settlements_by_documents",
                                            **self.period(counterparty=self.ds.customer))
        self.assertTrue(any(d(r.get("document_amount")) == 864 and d(r.get("balance")) == 64 for r in rows))

    def test_receivables_aging_report(self):
        """docs/взаєморозрахунки/звіт-дебіторка-за-термінами.md: the customer's debt 64 in the column «Разом»."""
        _cols, rows, _msg = self.run_report("settlements.report.receivables_aging.receivables_aging",
                                            organization=self.ds.organization, as_of_date="2026-11-20")
        self.assertAmount(sum(d(r["total"]) for r in rows), 64, "«Дебіторка за термінами»: Разом")


# ===================================================================================================================
# Money
# ===================================================================================================================


class TestMoneyReports(ReportsDataCase):
    def cash_balance_rows(self):
        _cols, rows, _msg = self.run_report("money.report.cash_balance_report.cash_balance_report",
                                            organization=self.ds.organization, period_from=rd.PERIOD_FROM, period_to=TO,
                                            amount_in="base_currency")
        return rows

    def test_cash_balance_report_rows_and_total(self):
        """docs/гроші/звіт-грошові-кошти.md: cash — receipt 300 (D6), expense 250 (D7 100 + D10 150), closing 50; bank — receipt 500
        (D4), expense 400 (D2), closing 100; «Разом»: 800 / 650 / 150."""
        rows = {r["label"]: r for r in self.cash_balance_rows()}
        for label, expected in (("Готівка", (0, 300, 250, 50)), ("Безготівкові", (0, 500, 400, 100)), ("Разом", (0, 800, 650, 150))):
            row = rows[label]
            self.assertEqual((d(row["opening"]), d(row["receipt"]), d(row["expense"]), d(row["closing"])),
                             tuple(d(v) for v in expected), f"«Залишки грошових коштів»: {label}")

    def test_cash_balance_report_equals_301_and_311(self):
        """«Залишки грошових коштів» cash = Дт 301 (50), bank = Дт 311 (100) in the ОСВ (312 is entered by hand, D13, and is not
        a cash document)."""
        rows = {r["label"]: r for r in self.cash_balance_rows()}
        self.assertAmount(rows["Готівка"]["closing"], self.ledger_balance("301", TO), "«Залишки грошових коштів» ≠ «ОСВ» 301")
        self.assertAmount(rows["Безготівкові"]["closing"], self.ledger_balance("311", TO), "«Залишки грошових коштів» ≠ «ОСВ» 311")

    def test_cash_balance_report_equals_the_register(self):
        by_kind = {r["cash_kind"]: d(r["amount"]) for r in register_balance(
            "Cash Balance", at=TO, filters={"organization": self.ds.organization}, group_by=["cash_kind"])}
        rows = {r["label"]: r for r in self.cash_balance_rows()}
        self.assertAmount(rows["Готівка"]["closing"], by_kind["cash"], "«Залишки грошових коштів» ≠ регістр «Грошові кошти» (cash)")
        self.assertAmount(rows["Безготівкові"]["closing"], by_kind["bank"], "«Залишки грошових коштів» ≠ регістр «Грошові кошти» (bank)")

    def test_cash_flow_report_total(self):
        """docs/гроші/звіт-рух-грошових-коштів.md: receipts 500 + 300 = 800, payments 400 + 100 + 150 = 650; the net 150 = the money."""
        _cols, rows, _msg = self.run_report("money.report.cash_flow_report.cash_flow_report", **self.period(
            period_from=rd.PERIOD_FROM, period_to=TO))
        total = [r for r in rows if r.get("row_type") == "total"][0]
        self.assertEqual((d(total["receipt"]), d(total["payment"]), d(total["net"])), (d(800), d(650), d(150)))

    def test_cash_flow_report_items_sum_to_the_total(self):
        """The rows of the items add up to «Разом» (receipt, payment)."""
        _cols, rows, _msg = self.run_report("money.report.cash_flow_report.cash_flow_report", **self.period(
            period_from=rd.PERIOD_FROM, period_to=TO))
        total = [r for r in rows if r.get("row_type") == "total"][0]
        items = [r for r in rows if r.get("row_type") == "item"]
        self.assertAmount(sum(d(r["receipt"]) for r in items), total["receipt"], "«Рух грошових коштів»: Σ receipt ≠ Разом")
        self.assertAmount(sum(d(r["payment"]) for r in items), total["payment"], "«Рух грошових коштів»: Σ payment ≠ Разом")

    def test_cash_book(self):
        """docs/гроші/звіт-касова-книга.md: a sheet for each day with an operation: 08.11 (receipt 300), 09.11 (payment 100), 30.11
        (payment 150); the balance at the end of the last day is 50. D10 is not posted with a future date: before 30.11 it is
        dated today (reference_dataset.py), and its sheet is on that day."""
        _cols, rows, _msg = self.run_report("money.report.cash_book.cash_book", **self.period(
            cash_box=self.ds.cash_box, currency="UAH"))
        days = [r for r in rows if r.get("sheet")]
        self.assertEqual([(str(r["date"]), d(r["receipt"]), d(r["payment"])) for r in days],
                         [("2026-11-08", d(300), d(0)), ("2026-11-09", d(0), d(100)),
                          (str(min(frappe.utils.getdate(TO), frappe.utils.getdate(frappe.utils.today()))), d(0), d(150))])
        self.assertAmount(days[-1]["closing"], 50, "«Касова книга»: closing")

    def test_bank_journal(self):
        """docs/гроші/звіт-банківський-журнал.md: receipt 500 on 06.11 (D4), payment 400 on 07.11 (D2), the closing balance 100."""
        _cols, rows, _msg = self.run_report("money.report.bank_journal.bank_journal", **self.period(bank_account=self.ds.bank))
        documents = [r for r in rows if r.get("document")]  # the account and day rows carry the totals of the documents
        self.assertAmount(sum(d(r.get("receipt")) for r in documents), 500, "«Банківський журнал»: receipt")
        self.assertAmount(sum(d(r.get("payment")) for r in documents), 400, "«Банківський журнал»: payment")


# ===================================================================================================================
# VAT and the budget
# ===================================================================================================================


class TestVatReports(ReportsDataCase):
    def vat_lines(self):
        _cols, rows, _msg = self.run_report("tax_reporting.report.vat_return.vat_return", organization=self.ds.organization,
                                            year=2026, period_number=11, periodicity="month")
        return {r["line"]: r for r in rows if r.get("line")}

    def test_vat_return_liabilities(self):
        """docs/звітність/декларація-пдв.md § Показники форми: 1 = 4 × 180 = 720; 6.1 = 20 % = 144; 10.1 = Σ 6.* = 144."""
        lines = self.vat_lines()
        self.assertAmount(lines["1"]["base"], 720, "«Декларація ПДВ» рядок 1")
        for code, expected in (("6.1", 144), ("6.7", 0), ("6.14", 0), ("10.1", 144)):
            self.assertAmount(lines[code]["vat_amount"], expected, f"«Декларація ПДВ» рядок {code}")

    def test_vat_return_credit_and_balance(self):
        """docs/звітність/декларація-пдв.md: 13 = Σ credit_vat of the registered invoice D15 = 200; 16 = 200; 17 = max(10.1 − 16, 0) = 0;
        18 = max(16 − 10.1, 0) = 56; 20 = 0. Actual 13 = 0, 16 = 0, 17 = 144, 18 = 0."""
        lines = self.vat_lines()
        for code, expected in (("13", 200), ("16", 200), ("17", 0), ("18", 56), ("19", 0), ("20", 0)):
            self.assertAmount(lines[code]["vat_amount"], expected, f"«Декларація ПДВ» рядок {code}")

    def test_vat_return_liabilities_equal_the_turnover_of_643(self):
        """docs/звітність/декларація-пдв.md VAT-5: 10.1 = the credit turnover of 643 (ВН-3 144), which ПДВ-1 moves to 641."""
        self.assertAmount(self.vat_lines()["10.1"]["vat_amount"], self.ledger_sum("643", "cr"),
                          "«Декларація ПДВ» 10.1 ≠ «ОСВ» Кт 643")

    def test_vat_return_credit_equals_the_turnover_of_644(self):
        """docs/звітність/декларація-пдв.md VAT-5: 16 = the credit turnover of 644 (ПДВ-4 Дт 641 Кт 644 200). Actual 0."""
        self.assertAmount(self.vat_lines()["16"]["vat_amount"], self.ledger_sum("644", "cr"),
                          "«Декларація ПДВ» 16 ≠ «ОСВ» Кт 644")

    def test_budget_settlements_equal_the_ledger(self):
        """docs/звітність/звіт-розрахунки-з-бюджетом.md: accrued by the taxes — PIT 1 800 and VAT 144 (Кт 641), military levy 500
        (Кт 642), ESC 2 200 (Кт 651); «other» of the VAT 200 (the credit, Дт 641); the closing — PIT 1 800, levy 500, ESC 2 200,
        VAT −56 (overpaid). Σ accrued = Кт 641 + 642 + 651 = 4 644; Σ closing = the closing Кт 641 + 642 + 651 = 4 444."""
        _cols, rows, _msg = self.run_report("tax_reporting.report.budget_settlements_report.budget_settlements_report",
                                            **self.period())
        taxes = {r["tax"]: r for r in rows if r.get("tax") in ("pit", "military_levy", "ssc", "vat")}
        self.assertEqual({k: (d(v["accrued"]), d(v["other"]), d(v["closing"])) for k, v in taxes.items()},
                         {"pit": (d(1800), d(0), d(1800)), "military_levy": (d(500), d(0), d(500)),
                          "ssc": (d(2200), d(0), d(2200)), "vat": (d(144), d(200), d(-56))})
        # the ledger report rows carry no bold (T-2579): the total of the organization is its own row, the last one
        from beeone_app.tax_reporting.report.budget_settlements_report.budget_settlements_report import TOTAL_LABEL

        total = [r for r in rows if r.get("tax") == frappe._(TOTAL_LABEL)]
        self.assertEqual(len(total), 1, "«Розрахунки з бюджетом»: one total row")
        self.assertIs(total[0], rows[-1], "«Розрахунки з бюджетом»: the total row is the last")
        total = total[0]
        self.assertAmount(total["accrued"], sum(self.ledger_sum(a, "cr") for a in ("641", "642", "651")),
                          "«Розрахунки з бюджетом» Σ accrued ≠ «ОСВ» Кт 641 + 642 + 651")
        self.assertAmount(total["closing"], -sum(self.ledger_balance(a, TO) for a in ("641", "642", "651")),
                          "«Розрахунки з бюджетом» Σ closing ≠ «ОСВ» 641 + 642 + 651")

    def test_tax_invoice_register(self):
        """docs/пдв/звіт-реєстр-пн.md: the tax invoice D14 — base 720, VAT 144, the customer's TIN 1234567890."""
        _cols, rows, _msg = self.run_report("vat.report.tax_invoice_register.tax_invoice_register", **self.period())
        issued = [r for r in rows if r["direction"] == "issued"]  # the received D15 is in the register too (direction «both»)
        self.assertEqual([(d(r["base"]), d(r["vat_amount"])) for r in issued], [(d(720), d(144))])


# ===================================================================================================================
# Payroll
# ===================================================================================================================


class TestPayrollReports(ReportsDataCase):
    def summary_row(self):
        _cols, rows, _msg = self.run_report("payroll.report.payroll_summary.payroll_summary",
                                            organization=self.ds.organization, period=["2026-11-01", TO], group_by="employee")
        return [r for r in rows if r.get("employee") == self.ds.employee][0]

    def test_payroll_summary_of_the_employee(self):
        """docs/зарплата/звіт-зведення-нарахувань.md: accrued 10 000; withheld 1 800 + 500 = 2 300; net 7 700; the employer's ESC
        2 200; the total cost 12 200; paid 150; the balance at the end 7 700 − 150 = 7 550."""
        row = self.summary_row()
        for column, expected in (("accrued", 10000), ("withheld", 2300), ("net", 7700), ("employer_contribution", 2200),
                                 ("total_cost", 12200), ("paid", 150), ("balance_close", 7550)):
            self.assertAmount(row[column], expected, f"«Зведення нарахувань»: {column}")

    def test_payroll_summary_equals_the_ledger_661_and_651(self):
        """«Зведення нарахувань» = the turnovers 661 / 651 in the ОСВ: accrued = Кт 661, withheld + paid = Дт 661, ESC = Кт 651,
        balance = the closing Кт 661."""
        row = self.summary_row()
        self.assertAmount(row["accrued"], self.ledger_sum("661", "cr"), "«Зведення нарахувань» accrued ≠ «ОСВ» Кт 661")
        self.assertAmount(d(row["withheld"]) + d(row["paid"]), self.ledger_sum("661", "dr"),
                          "«Зведення нарахувань» withheld + paid ≠ «ОСВ» Дт 661")
        self.assertAmount(row["employer_contribution"], self.ledger_sum("651", "cr"), "«Зведення нарахувань» ESC ≠ «ОСВ» Кт 651")
        self.assertAmount(row["balance_close"], -self.ledger_balance("661", TO), "«Зведення нарахувань» balance ≠ «ОСВ» 661")

    def test_payslip(self):
        """docs/зарплата/звіт-розрахунковий-листок.md: for the employee net accrued 7 700, paid 150, closing 7 550."""
        _cols, rows, _msg = self.run_report("payroll.report.payslip.payslip", organization=self.ds.organization,
                                            employee=self.ds.employee, pay_period="2026-11-01")
        settlements = [r for r in rows if r.get("section") == "settlements"][0]
        self.assertEqual((d(settlements["net_accrued"]), d(settlements["paid"]), d(settlements["balance_close"])),
                         (d(7700), d(150), d(7550)))


# ===================================================================================================================
# Property
# ===================================================================================================================


class TestAssetReports(ReportsDataCase):
    def test_asset_register_equals_the_ledger(self):
        """docs/майно/регістр-майно.md: cost 1 200 and the wear 100 of the register «Майно» = Дт 104 and Кт 131 in the ОСВ."""
        row = register_balance("Asset Balance", at=TO, filters={"organization": self.ds.organization, "asset": self.ds.asset},
                               group_by=["asset"])[0]
        self.assertAmount(row["cost"], 1200, "register «Майно»: cost")
        self.assertAmount(row["depreciation"], 100, "register «Майно»: wear")
        self.assertAmount(row["cost"], self.ledger_balance("104", TO), "register «Майно» cost ≠ «ОСВ» 104")
        self.assertAmount(row["depreciation"], -self.ledger_balance("131", TO), "register «Майно» wear ≠ «ОСВ» 131")

    def test_asset_register_report(self):
        """docs/майно/звіт-відомість-майна.md: the asset — cost 1 200, wear 100, residual 1 100."""
        _cols, rows, _msg = self.run_report("assets.report.asset_register_report.asset_register_report",
                                            organization=self.ds.organization, period_from=rd.PERIOD_FROM, period_to=TO)
        self.assertEqual(len(rows), 1, "«Відомість майна»: one asset expected")
        self.assertAmount(rows[0]["cost_closing"], 1200, "statement cost")
        self.assertAmount(rows[0]["dep_closing"], 100, "statement depreciation")
        self.assertAmount(rows[0]["residual_closing"], 1100, "statement residual")

    def test_fixed_asset_card(self):
        """docs/майно/звіт-інвентарна-картка.md: the card of the asset shows the cost 1 200 and the depreciation of November 100."""
        _cols, rows, _msg = self.run_report("assets.report.fixed_asset_card.fixed_asset_card",
                                            organization=self.ds.organization, asset=self.ds.asset, report_date=TO)
        self.assertTrue(rows, "«Інвентарна картка»: no rows")
        self.assertEqual(len(rows), 1)
        self.assertAmount(rows[0]["initial_cost"], 1200, "card cost")
        self.assertAmount(rows[0]["accumulated_depreciation"], 100, "card depreciation")
        self.assertAmount(rows[0]["residual_value"], 1100, "card residual")


# ===================================================================================================================
# Sales and purchases
# ===================================================================================================================


class TestSalesAndPurchasesReports(ReportsDataCase):
    def test_sales_report_total(self):
        """docs/продажі/звіт-продажі.md: the sale D3 — 4 pcs, the amount without VAT 4 × 180 = 720, VAT 144, with VAT 864."""
        _cols, rows, _msg = self.run_report("sales.report.sales_report.sales_report", **self.period())
        total = [r for r in rows if r.get("kind") == "total"][0]
        self.assertEqual((d(total["qty"]), d(total["amount"]), d(total["vat_amount"]), d(total["amount_with_vat"])),
                         (d(4), d(720), d(144), d(864)))

    def test_sales_report_equals_the_ledger_702(self):
        """«Продажі» amount (720) = the net credit turnover of 702 in the ОСВ (Кт 864 − Дт 144, ВН-1 and ВН-3)."""
        _cols, rows, _msg = self.run_report("sales.report.sales_report.sales_report", **self.period())
        total = [r for r in rows if r.get("kind") == "total"][0]
        self.assertAmount(total["amount"], self.ledger_sum("702", "cr") - self.ledger_sum("702", "dr"),
                          "«Продажі» ≠ «ОСВ» 702")

    def test_sales_report_equals_the_register(self):
        _cols, rows, _msg = self.run_report("sales.report.sales_report.sales_report", **self.period())
        total = [r for r in rows if r.get("kind") == "total"][0]
        register = register_turnover("Sales Register", {"organization": self.ds.organization})
        self.assertAmount(total["amount"], register["amount"], "«Продажі» ≠ регістр «Продажі» (amount)")
        self.assertAmount(total["qty"], register["qty"], "«Продажі» ≠ регістр «Продажі» (qty)")

    def test_gross_profit_report_of_an_open_month(self):
        """docs/продажі/звіт-валовий-прибуток.md § Оформлення and regіstр-продажі.md: the shipment writes the cost at posting
        (FIFO, T-2542): 4 pcs at 100, so the report gives revenue 720, cost 400, profit 320, 4 pcs, 80 per piece."""
        _cols, rows, _msg = self.run_report("sales.report.gross_profit_report.gross_profit_report", **self.period())
        row = rows[0]
        self.assertEqual((d(row["revenue"]), d(row["cost"]), d(row["gross_profit"]), d(row["qty"]), d(row["profit_per_unit"])),
                         (d(720), d(400), d(320), d(4), d(80)))

    def test_sales_documents_journal(self):
        """docs/продажі/журнал-документів-продажу.md: one document — the shipment D3 for 864 with VAT, posted."""
        _cols, rows, _msg = self.run_report("sales.report.sales_documents_journal.sales_documents_journal", **self.period())
        self.assertEqual([(r["doctype"], r["name"], d(r["document_amount"])) for r in rows],
                         [("Sales Shipment", self.ds.documents["D3"].name, d(864))])

    def test_purchases_report(self):
        """docs/закупівлі/звіт-закупівлі.md: the receipt D1 — 10 pcs, the amount 1 000, VAT 200, with VAT 1 200."""
        _cols, rows, _msg = self.run_report("purchases.report.purchases_report.purchases_report", **self.period())
        self.assertTrue(rows, "«Закупівлі»: no rows")
        total = rows[-1]
        self.assertEqual((d(total["qty"]), d(total["amount"]), d(total["vat_amount"])), (d(10), d(1000), d(200)))

    def test_subconto_card_of_the_customer(self):
        """docs/бухоблік/звіт-картка-субконто.md: the card of 361 by the customer has the 3 lines of the card of the account."""
        _cols, rows, _msg = self.run_report("ledger.report.ledger_subconto_card.ledger_subconto_card", **self.period(
            accounts=["361"], subconto_filters={"counterparty": [self.ds.customer]}))  # the parameters of the docs
        self.assertEqual(len([r for r in rows if r.get("posting_date")]), 3)


def register_turnover(register, filters):
    """The turnover of all the resources of the register in November, over every row of the organization."""
    rows = register_turnover_api(register, rd.PERIOD_FROM, TO, filters=filters, group_by=[])
    return {k: d(v) for k, v in rows[0].items()} if rows else {}


# ===================================================================================================================
# Management accounting (finance)
# ===================================================================================================================


class TestFinanceReports(ReportsDataCase):
    def management(self, path):
        return self.run_report(path, organization=self.ds.organization, period_from=rd.PERIOD_FROM, period_to=TO)

    def test_profit_and_loss_totals(self):
        """docs/фінанси/звіт-прибутки-і-збитки.md + регістр-доходи-і-витрати.md: the income is the sale 720; the expenses are the cost of
        the goods 400 written by the shipment at posting (FIFO, T-2542), the payroll 10 000 + ESC 2 200 and the depreciation 100
        = 12 700; the net result 720 − 12 700 = −11 980."""
        _cols, rows, _msg = self.management("finance.report.profit_and_loss.profit_and_loss")
        total = [r for r in rows if r.get("row_label") == "Усього"]
        start = rows.index(total[0])
        block = rows[start:]
        by_group = {r["result_group"]: d(r["amount"]) for r in block if r.get("is_group_row") and r.get("result_group")}
        self.assertEqual({k: by_group.get(k) for k in ("income", "cost_of_goods", "direct_expense")},
                         {"income": d(720), "cost_of_goods": d(400), "direct_expense": d(12300)})
        net = [r for r in block if r.get("row_label") == "Чистий фінансовий результат"][0]
        self.assertAmount(net["amount"], -11980, "«Прибутки і збитки»: net result")

    def test_profit_and_loss_equals_the_register(self):
        """«Прибутки і збитки» Σ = the register «Доходи і витрати»: income 720, expense 12 700 (cost of goods 400 + 12 300)."""
        register = register_turnover("Income Expense", {"organization": self.ds.organization})
        self.assertAmount(register["income"], 720, "register «Доходи і витрати»: income")
        self.assertAmount(register["expense"], 12700, "register «Доходи і витрати»: expense")

    def test_management_trial_balance(self):
        """Independent count of D1–D15 management entries (регістр-управлінський.md).

        Turnovers (Дт = Кт = 18 514): purchase 1200 + supplier bank payment 400 + shipment 864 +
        customer bank receipt 500 + cash receipt 300 + cash payment 100 + payroll
        payment 150 + depreciation 100 + cost of the shipment 400 (70/20.1 at
        posting, T-2542) + the payroll accrual D9 (УП-НЗ-1 Дт 70 Кт 33 10 000; УП-НЗ-2 Дт 33 Кт 34
        1 800 + 500; УП-НЗ-3 Дт 70 Кт 34 2 200 = 14 500; T-2840). The asset acquisition D11 credits 45
        (УП-ПОМ-2, T-2842), not 60. Closing debit: 40:1200 + 10.1:50 + 10.2:100 + 20.1:600 + 30.1:64 +
        70:12 700 = 14 714. The source documents and per-account checks below
        keep this independent of the report's actual totals.
        """
        _cols, rows, _msg = self.management("finance.report.trial_balance.trial_balance")
        by_account = {r["account"]: r for r in rows if r.get("account") and not r.get("is_group")}
        expected = {
            "10.1": (0, 0, 300, 250),
            "10.2": (0, 0, 500, 400),
            "20.1": (0, 0, 1000, 400),
            "30.1": (0, 0, 864, 800),
            "31.1": (0, 0, 500, 1200),
            "33": (0, 0, 2450, 10000),  # УП-НЗ-1 Кт 10 000; УП-НЗ-2 Дт 1 800 + 500; УП-ВКО-4 Дт 150
            "34": (0, 0, 200, 4644),  # Дт ПДВ-4 200; Кт ПДВ-1 144 + УП-НЗ-2 2 300 + УП-НЗ-3 2 200
            "40": (1200, 0, 0, 0),
            "41": (0, 0, 0, 100),
            "45": (0, 1200, 0, 0),  # УП-ПОМ-2 Кт 45 (T-2842, замість 60): капітальне вкладення 1 200 у жовтні
            "60": (0, 0, 0, 720),
            "70": (0, 0, 12700, 0),  # собівартість 400 + амортизація 100 + УП-НЗ-1 10 000 + УП-НЗ-3 2 200
        }
        for account, (op_dr, op_cr, turn_dr, turn_cr) in expected.items():
            row = by_account[account]
            self.assertEqual((d(row["opening_debit"]), d(row["opening_credit"]), d(row["turnover_debit"]), d(row["turnover_credit"])),
                             tuple(d(v) for v in (op_dr, op_cr, turn_dr, turn_cr)), f"«ОСВ (управлінська)» {account}")
        total = [r for r in rows if r.get("is_total")][0]
        for stage in ("opening", "turnover", "closing"):
            self.assertAmount(total[f"{stage}_debit"], total[f"{stage}_credit"], f"«ОСВ (управлінська)» Разом: {stage} Дт ≠ Кт")
        self.assertEqual((d(total["opening_debit"]), d(total["turnover_debit"]), d(total["closing_debit"])),
                         (d(1200), d(18514), d(14714)))

    def test_management_balance_sheet_is_balanced(self):
        """docs/фінанси/звіт-баланс.md: net assets 1100 + stock 600 (1000 − the cost
        of the shipment 400) + cash 150 + receivables 64 = 1914 (34 «Розрахунки з бюджетом» is active-passive and, after the
        payroll withholdings and ESC, has a credit balance 4 444, so it is a liability, not the VAT asset 56, звіт-баланс.md
        line 30); liabilities 700 + 33: 7 550 + 34: 4 444 + 45: 1 200 + 60: 720 − the expenses 12 700 = 1914.
        """
        _cols, rows, _msg = self.management("finance.report.management_balance_sheet.management_balance_sheet")
        # the ledger report rows carry no bold (T-2579): the totals and the control row are found by their labels
        by_label = {r["label"]: d(r["balance"]) for r in rows if r.get("label") in ("Σ Актив", "Σ Пасив", "Актив − Пасив")}
        self.assertEqual((by_label["Σ Актив"], by_label["Σ Пасив"], by_label["Актив − Пасив"]), (d(1914), d(1914), d(0)))
