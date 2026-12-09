"""The two-tier header of the accounting reports, as in 1C (`beeone_app.ledger.report.bands`): a band (`bo_band`) over
the columns of one balance or turnover with the short labels «Дебет» | «Кредит» under it, a column without a band
takes both rows; «one under another» keeps the band; the Excel and PDF files of a report with its own export merge
the cells of the header the same way."""

from io import BytesIO

import frappe
from frappe.translate import clear_cache
from openpyxl import load_workbook

from beeone_app.finance.report.trial_balance import trial_balance as finance_tb
from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.general_ledger import general_ledger as gl
from beeone_app.ledger.report.ledger_account_analysis import ledger_account_analysis as analysis
from beeone_app.ledger.report.ledger_account_card import ledger_account_card as card
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as account_tb
from beeone_app.ledger.report.ledger_account_turnover import ledger_account_turnover as turnover
from beeone_app.ledger.report.ledger_chess_sheet import ledger_chess_sheet as chess
from beeone_app.ledger.report.ledger_journal import ledger_journal as journal
from beeone_app.ledger.report.ledger_subconto_analysis import ledger_subconto_analysis as subconto_analysis
from beeone_app.ledger.report.ledger_subconto_card import ledger_subconto_card as subconto_card
from beeone_app.ledger.report.ledger_subconto_trial_balance import ledger_subconto_trial_balance as subconto_tb
from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as osv
from beeone_app.tests.base import BeeOneTestCase

OPENING, TURNOVER, CLOSING = "Сальдо на початок періоду", "Обороти за період", "Сальдо на кінець періоду"
STACKED = {"resource_layout": "stacked", "groupings": [], "hidden_resources": []}


def head(columns):
    """[(fieldname, band, label)] of the columns."""
    return [(c["fieldname"], c.get("bo_band"), c["label"]) for c in columns]


class TestReportGroupedHeaders(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        clear_cache()

    def tearDown(self):
        frappe.local.lang = self.previous_lang
        super().tearDown()

    def assertSixBalances(self, columns, infix="", dr="Дебет", cr="Кредит"):
        """The six Dr / Cr columns of the balances and the turnover under their bands."""
        by_name = {c["fieldname"]: c for c in columns}
        for stage, band in (("opening", OPENING), ("turnover", TURNOVER), ("closing", CLOSING)):
            for side, label in (("dr", dr), ("cr", cr)):
                column = by_name[f"{stage}{infix}_{side}"]
                self.assertEqual((column["bo_band"], column["label"]), (band, label), f"{stage}{infix}_{side}")

    # ------------------------------------------------------------------ trial balances

    def test_osv_rahunok_takes_both_rows_and_the_bands_stand_over_debit_and_credit(self):
        columns = osv.columns(frappe._dict())
        self.assertEqual(head(columns)[:3], [
            ("account", None, "Рахунок"),
            ("opening_dr", OPENING, "Дебет"),
            ("opening_cr", OPENING, "Кредит"),
        ])
        self.assertEqual([c["fieldname"] for c in columns], [
            "account", "opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr",
        ])
        self.assertSixBalances(columns)

    def test_osv_with_quantity_and_currency_keeps_the_bands(self):
        columns = osv.columns(frappe._dict(with_quantity=1, by_currency=1))
        self.assertSixBalances(columns)
        self.assertSixBalances(columns, "_qty", "Кількість Дт", "Кількість Кт")
        self.assertSixBalances(columns, "_cur", "Валютна сума Дт", "Валютна сума Кт")

    def test_osv_one_under_another_band_over_debit_with_the_quantity_under_it(self):
        declared = osv.get_report_structure(frappe._dict())
        columns, rows = structure.apply_layout(
            osv.columns(frappe._dict(with_quantity=1)), [{"opening_dr": 5, "opening_qty_dr": 2}], declared, STACKED
        )
        stacked = {c["fieldname"]: c for c in columns if c.get("bo_stack")}
        self.assertEqual(list(stacked), [
            "opening__dr", "opening__cr", "turnover__dr", "turnover__cr", "closing__dr", "closing__cr",
        ])
        self.assertEqual(stacked["opening__dr"]["bo_band"], OPENING)
        self.assertEqual(stacked["closing__cr"]["bo_band"], CLOSING)
        self.assertEqual([p["label"] for p in stacked["opening__dr"]["bo_stack"]], ["Дебет", "Кількість"])
        self.assertEqual([p["label"] for p in stacked["opening__cr"]["bo_stack"]], ["Кредит", "Кількість"])
        self.assertEqual(rows[0]["opening__dr"], [5, 2])

    def test_account_and_subconto_trial_balances(self):
        columns = account_tb.get_columns(frappe._dict(with_quantity=1, by_corr=1))
        self.assertEqual([(c["fieldname"], c.get("bo_band")) for c in columns[:2]], [
            ("group_value", None), ("corr_account", None),
        ])
        self.assertSixBalances(columns)
        self.assertSixBalances(columns, "_qty", "Кількість Дт", "Кількість Кт")
        columns = subconto_tb.get_columns(frappe._dict(currency="USD"))
        self.assertIsNone(columns[0].get("bo_band"))
        self.assertSixBalances(columns)
        self.assertSixBalances(columns, "_cur", "Валютна сума Дт", "Валютна сума Кт")
        self.assertSixBalances(subconto_analysis.get_columns())

    def test_finance_trial_balance(self):
        columns = finance_tb.get_columns({})
        self.assertEqual([c.get("bo_band") for c in columns[:2]], [None, None])
        by_name = {c["fieldname"]: c for c in columns}
        self.assertEqual((by_name["opening_debit"]["bo_band"], by_name["opening_debit"]["label"]), (OPENING, "Дебет"))
        self.assertEqual((by_name["closing_credit"]["bo_band"], by_name["closing_credit"]["label"]), (CLOSING, "Кредит"))
        self.assertEqual(
            (by_name["quantity_turnover_debit"]["bo_band"], by_name["quantity_turnover_debit"]["label"]),
            (TURNOVER, "Кількість Дт"),
        )
        only_turnover = finance_tb.get_columns({"show": finance_tb.SHOW_TURNOVER})
        self.assertEqual({c.get("bo_band") for c in only_turnover[2:]}, {TURNOVER})

    # ------------------------------------------------------------------ cards

    def test_account_card_as_1c(self):
        columns = card.get_columns(frappe._dict())
        self.assertEqual(head(columns), [
            ("posting_date", None, "Період"),
            ("registrar", None, columns[1]["label"]),
            ("content", None, columns[2]["label"]),
            ("analytics_dr", None, "Аналітика Дт"),
            ("analytics_cr", None, "Аналітика Кт"),
            ("account_dr", "Дебет", "Рахунок"),
            ("debit", "Дебет", "Сума"),
            ("account_cr", "Кредит", "Рахунок"),
            ("credit", "Кредит", "Сума"),
            ("running_balance", None, "Поточне сальдо"),
        ])

    def test_account_card_with_quantity_one_under_another(self):
        columns = card.get_columns(frappe._dict(with_quantity=1))
        self.assertEqual([(c["fieldname"], c.get("bo_band")) for c in columns[5:]], [
            ("account_dr", "Дебет"), ("debit", "Дебет"), ("qty_dr", "Дебет"),
            ("account_cr", "Кредит"), ("credit", "Кредит"), ("qty_cr", "Кредит"),
            ("running_balance", "Поточне сальдо"), ("running_qty", "Поточне сальдо"),
        ])
        out, _rows = structure.apply_layout(columns, [], card.get_report_structure(), STACKED)
        self.assertEqual([(c["fieldname"], c.get("bo_band")) for c in out[5:]], [
            ("account_dr", "Дебет"), ("__dr", "Дебет"),
            ("account_cr", "Кредит"), ("__cr", "Кредит"),
            ("running_balance", "Поточне сальдо"), ("running_qty", "Поточне сальдо"),
        ])
        self.assertEqual([p["fieldname"] for p in out[6]["bo_stack"]], ["debit", "qty_dr"])
        self.assertEqual([p["label"] for p in out[6]["bo_stack"]], ["Сума", "Кількість"])

    def test_card_debit_and_credit_are_never_one_under_another(self):
        out, _rows = structure.apply_layout(card.get_columns(frappe._dict()), [], card.get_report_structure(), STACKED)
        self.assertFalse([c for c in out if c.get("bo_stack")])
        self.assertIn("debit", [c["fieldname"] for c in out])
        self.assertIn("credit", [c["fieldname"] for c in out])

    def test_subconto_card(self):
        self.assertEqual([(c["fieldname"], c.get("bo_band"), c["label"]) for c in subconto_card.get_columns()[3:]], [
            ("account_dr", "Дебет", "Рахунок"),
            ("debit", "Дебет", "Сума"),
            ("account_cr", "Кредит", "Рахунок"),
            ("credit", "Кредит", "Сума"),
            ("balance_dr", "Поточне сальдо", "Дебет"),
            ("balance_cr", "Поточне сальдо", "Кредит"),
        ])

    # ------------------------------------------------------------------ the other ledger reports

    def test_turnover_analysis_general_ledger_chess_journal(self):
        columns = turnover.get_columns(frappe._dict(corr_accounts=["631"]))
        self.assertSixBalances(columns)
        self.assertEqual(head(columns)[-2:], [
            ("corr:631:dr", "Кор. рахунок 631", "Дебет"), ("corr:631:cr", "Кор. рахунок 631", "Кредит"),
        ])

        columns = analysis.get_columns(frappe._dict(currency="USD"))
        self.assertEqual([(c["fieldname"], c.get("bo_band")) for c in columns], [
            ("corr_account", None), ("opening", None), ("turnover_dr", TURNOVER), ("turnover_cr", TURNOVER),
            ("closing", None), ("balance_side", None), ("cur_dr", TURNOVER), ("cur_cr", TURNOVER),
        ])
        self.assertEqual(columns[1]["label"], OPENING)

        columns = gl.columns(frappe._dict(), ["361"])
        self.assertSixBalances(columns)
        self.assertEqual(head(columns)[4], ("corr:361", "Дебет з кредиту рахунків", "361"))

        columns = chess.get_columns({"off_balance": 1}, {"361": {"701": 1}})
        self.assertEqual(head(columns), [
            ("account_dr", None, "Дебет"),
            ("cr:701", "Кредит", "701"),
            ("total", None, columns[2]["label"]),
            ("off_dr", "Позабалансові обороти", "Дебет"),
            ("off_cr", "Позабалансові обороти", "Кредит"),
        ])

        columns = {c["fieldname"]: c for c in journal.get_columns(False)}
        self.assertEqual((columns["account_dr"]["bo_band"], columns["account_dr"]["label"]), ("Дебет", "Рахунок"))
        self.assertEqual((columns["currency_amount_cr"]["bo_band"]), "Кредит")
        self.assertIsNone(columns["amount"].get("bo_band"))

    # ------------------------------------------------------------------ files

    def table(self):
        return {
            "title": "ОСВ",
            "lines": ["Організації: ВІМАКС"],
            "columns": bands.table_columns(
                osv.columns(frappe._dict()), lambda c: "text" if c["fieldname"] == "account" else "money"
            ),
            "rows": [{"kind": "item", "level": 0, "cells": {"account": "361", "opening_dr": 10.0, "closing_dr": 10.0}}],
            "message": None,
        }

    def test_the_header_rows_of_the_table_model(self):
        top, bottom = bands.header_rows(self.table()["columns"])
        self.assertEqual([(h["label"], h["colspan"], h["rowspan"]) for h in top], [
            ("Рахунок", 1, 2), (OPENING, 2, 1), (TURNOVER, 2, 1), (CLOSING, 2, 1),
        ])
        self.assertEqual([h["label"] for h in bottom], ["Дебет", "Кредит"] * 3)
        self.assertIsNone(bands.header_rows([{"key": "a", "label": "A"}]))

    def test_excel_merges_the_bands_and_the_columns_without_a_band(self):
        ws = load_workbook(BytesIO(bands.to_xlsx(self.table()))).active
        r = 4  # the title, one line, an empty row
        self.assertEqual(
            sorted(str(m) for m in ws.merged_cells.ranges), sorted(["A4:A5", "B4:C4", "D4:E4", "F4:G4"])
        )
        self.assertEqual([ws.cell(r, i).value for i in (1, 2, 4, 6)], ["Рахунок", OPENING, TURNOVER, CLOSING])
        self.assertEqual([ws.cell(r + 1, i).value for i in range(2, 8)], ["Дебет", "Кредит"] * 3)
        self.assertEqual((ws.cell(r + 2, 1).value, ws.cell(r + 2, 2).value), ("361", 10.0))
        self.assertEqual(ws.freeze_panes, "A6")

    def test_pdf_html_has_the_two_tier_header(self):
        from frappe.beeone import report_export

        html = report_export.to_html(bands.with_header(self.table()))
        self.assertIn(f'<th colspan="2" rowspan="1">{OPENING}</th>', html)
        self.assertIn('<th colspan="1" rowspan="2">Рахунок</th>', html)
