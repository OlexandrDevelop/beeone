"""The parameter «Сума» of the accounting reports (`structure.with_amount`, user 2026-12-09): the amount is an
indicator as «Кількість» and «Валюта» are — on by default; off, the report has no amount columns (in columns and «one
under another»), the bands of the two-tier header stand over the quantity alone, the Excel/PDF header follows; with no
indicator at all the report asks to turn one on."""

from io import BytesIO

import frappe
from frappe.translate import clear_cache
from openpyxl import load_workbook

from beeone_app.finance.report.trial_balance import trial_balance as finance_tb
from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.ledger_account_card import ledger_account_card as card
from beeone_app.ledger.report.ledger_account_card import ledger_account_card_form as card_form
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as account_tb
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance_form as account_tb_form
from beeone_app.ledger.report.ledger_subconto_trial_balance import ledger_subconto_trial_balance as subconto_tb
from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as osv
from beeone_app.tests.base import BeeOneTestCase

OPENING, TURNOVER, CLOSING = "Сальдо на початок періоду", "Обороти за період", "Сальдо на кінець періоду"
STACKED = {"resource_layout": "stacked", "groupings": [], "hidden_resources": []}
COLUMNS = {"resource_layout": "columns", "groupings": [], "hidden_resources": []}
SIX = ("opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr")
QTY_ONLY = frappe._dict(with_amount=0, with_quantity=1)


def names(columns):
    return [c["fieldname"] for c in columns]


class TestReportAmountToggle(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        clear_cache()

    def tearDown(self):
        frappe.local.lang = self.previous_lang
        super().tearDown()

    def assertQuantityUnderBands(self, columns):
        by_name = {c["fieldname"]: c for c in columns}
        for stage, band in (("opening", OPENING), ("turnover", TURNOVER), ("closing", CLOSING)):
            for side, label in (("dr", "Кількість Дт"), ("cr", "Кількість Кт")):
                column = by_name[f"{stage}_qty_{side}"]
                self.assertEqual((column["bo_band"], column["label"]), (band, label))

    # ------------------------------------------------------------------ the parameter

    def test_amount_is_on_unless_turned_off(self):
        for value in (None, "", 1, "1", True):
            self.assertTrue(structure.with_amount({"with_amount": value}), value)
        self.assertTrue(structure.with_amount({}))
        self.assertTrue(structure.with_amount(None))
        for value in (0, "0", False):
            self.assertFalse(structure.with_amount({"with_amount": value}), value)

    def test_without_any_indicator_the_report_asks_to_turn_one_on(self):
        structure.check_indicators({"with_amount": 0}, 1)
        structure.check_indicators({}, 0, 0)
        with self.assertRaises(frappe.ValidationError) as caught:
            structure.check_indicators({"with_amount": 0}, 0, False)
        self.assertIn("«Сума»", str(caught.exception))
        with self.assertRaises(frappe.ValidationError):
            osv.execute({"with_amount": 0, "with_quantity": 0, "by_currency": 0})

    def test_the_main_variant_turns_the_amount_back_on(self):
        self.assertEqual(osv.variant_values(osv.VARIANT_MAIN)["with_amount"], 1)
        self.assertEqual(osv.defaults()["with_amount"], 1)

    def test_an_account_without_quantity_and_currency_turns_the_amount_on(self):
        for form in (card_form, account_tb_form):
            filters = frappe._dict(with_amount=0, with_quantity=1)
            form.on_account_change(filters, None)
            self.assertEqual((filters.with_quantity, filters.with_amount), (0, 1), form.__name__)

    # ------------------------------------------------------------------ ОСВ: columns, «one under another», files

    def test_osv_quantity_only_in_columns(self):
        columns = osv.columns(QTY_ONLY)
        self.assertEqual(names(columns), ["account", *(f.replace("_", "_qty_") for f in SIX)])
        self.assertQuantityUnderBands(columns)
        # the default and the saved variants without the parameter keep the amount
        self.assertEqual(names(osv.columns(frappe._dict(with_quantity=1)))[1:7], list(SIX))
        out, _rows = structure.apply_layout(columns, [], osv.get_report_structure(QTY_ONLY), COLUMNS)
        self.assertEqual(names(out), names(columns))

    def test_osv_one_under_another_without_the_amount(self):
        declared = osv.get_report_structure(frappe._dict())
        # the quantity alone: one line a cell, the column keeps its band and its label
        out, rows = structure.apply_layout(osv.columns(QTY_ONLY), [{"opening_qty_dr": 2.0}], declared, STACKED)
        self.assertFalse([c for c in out if c.get("bo_stack")])
        self.assertQuantityUnderBands(out)
        self.assertEqual(rows[0]["opening_qty_dr"], 2.0)
        # the quantity and the currency amount one under another under the band, no amount line
        filters = frappe._dict(with_amount=0, with_quantity=1, by_currency=1)
        out, rows = structure.apply_layout(
            osv.columns(filters), [{"opening_qty_dr": 2.0, "opening_cur_dr": 7.0, "opening_dr": 99.0}], declared, STACKED
        )
        stacked = {c["fieldname"]: c for c in out if c.get("bo_stack")}
        self.assertEqual(list(stacked), [
            "opening__dr", "opening__cr", "turnover__dr", "turnover__cr", "closing__dr", "closing__cr",
        ])
        self.assertEqual(stacked["turnover__cr"]["bo_band"], TURNOVER)
        self.assertEqual([p["fieldname"] for p in stacked["opening__dr"]["bo_stack"]], ["opening_qty_dr", "opening_cur_dr"])
        self.assertEqual([p["label"] for p in stacked["opening__dr"]["bo_stack"]], ["Кількість Дт", "Валютна сума Дт"])
        self.assertEqual(rows[0]["opening__dr"], [2.0, 7.0])

    def table(self):
        return {
            "title": "ОСВ",
            "lines": ["Організації: ВІМАКС"],
            "columns": bands.table_columns(
                osv.columns(QTY_ONLY), lambda c: "text" if c["fieldname"] == "account" else "qty"
            ),
            "rows": [{"kind": "item", "level": 0, "cells": {"account": "281", "opening_qty_dr": 3.0}}],
            "message": None,
        }

    def test_export_header_of_the_quantity_only(self):
        top, bottom = bands.header_rows(self.table()["columns"])
        self.assertEqual([(h["label"], h["colspan"], h["rowspan"]) for h in top], [
            ("Рахунок", 1, 2), (OPENING, 2, 1), (TURNOVER, 2, 1), (CLOSING, 2, 1),
        ])
        self.assertEqual([h["label"] for h in bottom], ["Кількість Дт", "Кількість Кт"] * 3)
        ws = load_workbook(BytesIO(bands.to_xlsx(self.table()))).active
        self.assertEqual(
            sorted(str(m) for m in ws.merged_cells.ranges), sorted(["A4:A5", "B4:C4", "D4:E4", "F4:G4"])
        )
        self.assertEqual([ws.cell(5, i).value for i in range(2, 8)], ["Кількість Дт", "Кількість Кт"] * 3)
        self.assertEqual((ws.cell(6, 1).value, ws.cell(6, 2).value), ("281", 3.0))

    # ------------------------------------------------------------------ the other reports

    def test_account_and_subconto_trial_balances(self):
        columns = account_tb.get_columns(frappe._dict(with_amount=0, with_quantity=1, by_corr=1))
        # the correspondence is an amount: it goes with «Сума»
        self.assertEqual(names(columns), ["group_value", *(f.replace("_", "_qty_") for f in SIX)])
        self.assertQuantityUnderBands(columns)
        self.assertIn("corr_account", names(account_tb.get_columns(frappe._dict(with_quantity=1, by_corr=1))))
        columns = subconto_tb.get_columns(frappe._dict(with_amount=0, currency="USD"))
        self.assertEqual(names(columns), ["group_value", *(f.replace("_", "_cur_") for f in SIX)])
        self.assertEqual((columns[1]["bo_band"], columns[1]["label"]), (OPENING, "Валютна сума Дт"))

    def test_account_card_without_the_amount(self):
        columns = card.get_columns(QTY_ONLY)
        self.assertEqual([(c["fieldname"], c.get("bo_band"), c["label"]) for c in columns[5:]], [
            ("account_dr", "Дебет", "Рахунок"),
            ("qty_dr", "Дебет", "Кількість"),
            ("account_cr", "Кредит", "Рахунок"),
            ("qty_cr", "Кредит", "Кількість"),
            ("running_qty", None, "Поточне сальдо"),  # one indicator: one column on both rows of the header
        ])
        out, _rows = structure.apply_layout(columns, [], card.get_report_structure(), STACKED)
        self.assertFalse([c for c in out if c.get("bo_stack")])
        self.assertEqual(names(out), names(columns))
        columns = card.get_columns(frappe._dict(with_amount=0, with_quantity=1, currency="USD"))
        self.assertEqual([(c["fieldname"], c.get("bo_band")) for c in columns[-2:]], [
            ("running_qty", "Поточне сальдо"), ("running_cur", "Поточне сальдо"),
        ])
        out, _rows = structure.apply_layout(columns, [], card.get_report_structure(), STACKED)
        stacked = [c for c in out if c.get("bo_stack")]
        self.assertEqual([(c["fieldname"], c["bo_band"]) for c in stacked], [("__dr", "Дебет"), ("__cr", "Кредит")])
        self.assertEqual([p["fieldname"] for p in stacked[0]["bo_stack"]], ["qty_dr", "cur_dr"])

    def test_finance_trial_balance(self):
        columns = finance_tb.get_columns({"with_amount": 0})
        self.assertNotIn("opening_debit", names(columns))
        self.assertEqual(names(columns)[:4], ["account", "subconto", "quantity_opening_debit", "quantity_opening_credit"])
        self.assertIn("opening_debit", names(finance_tb.get_columns({})))
