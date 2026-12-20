# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC1, AC2: every code of the table «документ → проводки» has a registered posting rule or a documented reason.

Source of truth: docs/бухоблік/проводки-документів.md (the tables of the subsystems, «Документи без проводок»).
The guard reads the docs file itself: a new row in the table without a rule (or a rule without a row) fails here.

Codes without a registered rule, each with the reason the docs give:
- АВР-4 — the row of the table has no entries («Собівартість робіт актом не проводиться»);
- ОБ, ЗПр — the entries of the documents of the subsystem «бухоблік» are written by the documents themselves
  (the rows of «Проводки» of the operation, the steps К1–К5 of the closing).
"""

import importlib
import re
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase

# the document modules that register their rules on import (the others are imported by the platform module of ledger)
DOCUMENT_MODULES = (
    "beeone_app.ledger.platform",
    "beeone_app.money.doctype.bank_payment.bank_payment",
    "beeone_app.assets.doctype.depreciation.depreciation",
)
NO_RULE = {
    "АВР-4": "no entries in the row",
    "ОБ": "rows of the document",
    "ЗПр": "steps of the closing",
}
# posting tests that live next to the subsystem they cover (the entries come with its documents, not from the harness)
OTHER_POSTING_TESTS = (
    "delivery/test_t2788_money.py",  # ЕН-1, ЕН-2, НД-1…НД-3 (T-2788)
    "ledger/test_t2824_fx_loans_leases.py",  # СР-6б, СР-6в, НР-7б, НР-7в (T-2824)
    "ledger/test_t2867_deferred_income.py",  # ДМП-1, ВД-1 (T-2867)
    "assets/test_t2869_asset_impairment.py",  # ЗК-1…ЗК-4 (T-2869)
    "ledger/test_t3027_purchases_accounting.py",  # ВН-К2, ПвП-2, ЗКт-1…ЗКт-3 (T-3027)
    "ledger/test_t3020_retail_automated_report.py",  # ЗРП-7 (T-3020)
)


def _docs() -> str:
    path = Path(frappe.get_app_path("beeone_app")).parent / "docs" / "бухоблік" / "проводки-документів.md"
    return path.read_text(encoding="utf-8")


def _table_section(text: str) -> str:
    start = text.index("## Таблиця «документ → проводки»")
    return text[start : text.index("## Документи без проводок")]


def docs_codes() -> list[str]:
    """First column of every row of the tables of the section «Таблиця „документ → проводки“»."""
    codes = []
    for line in _table_section(_docs()).splitlines():
        match = re.match(r"^\|\s*([^|\s][^|]*?)\s*\|", line)
        if match and match.group(1) not in ("Код", "---") and not match.group(1).startswith("-"):
            codes.append(match.group(1))
    return codes


def registered_codes() -> set[str]:
    for module in DOCUMENT_MODULES:
        importlib.import_module(module)
    from beeone_app.ledger import postings

    return {r.code for r in postings._RULES}


class TestPostingRulesGuard(BeeOneTestCase):
    def test_docs_table_is_read(self):
        codes = docs_codes()
        self.assertGreater(len(codes), 120)
        self.assertEqual(len(codes), len(set(codes)), "a code is repeated in the table")
        for expected in ("ВН-1", "ПН-1", "ПКО-1", "ПДВ-5", "ОБ", "ЗПр"):
            self.assertIn(expected, codes)

    def test_codes_of_docs_equal_registered_rules(self):
        """AC2: the list of codes of the docs equals the list of the registered rules (but the documented exceptions)."""
        expected = set(docs_codes()) - set(NO_RULE)
        registered = registered_codes()
        self.assertEqual(sorted(expected - registered), [], "codes of the docs with no rule")
        self.assertEqual(sorted(registered - expected), [], "rules that are not in the table of the docs")

    def test_exceptions_are_really_exceptions(self):
        """AC1: a code without a rule is only the one the docs mark as a document without entries."""
        text = _table_section(_docs())
        self.assertRegex(text, r"\| АВР-4 \|[^\n]*\| — \| — \| — \| — \| — \|")
        self.assertRegex(text, r"\| ОБ \|[^\n]*рядки ТЧ «Проводки»")
        self.assertRegex(text, r"\| ЗПр \|[^\n]*кроки К1–К5")
        self.assertTrue(registered_codes().isdisjoint({"ОБ", "ЗПр", "АВР-4"}))

    def test_documents_without_entries_have_no_rules(self):
        """AC1: a DocType of «Документи без проводок» has no rule."""
        from beeone_app.ledger import postings

        silent = {
            "Customer Order", "Invoice For Payment", "Supplier Order", "Supplier Invoice For Payment", "Stock Count",
            "Stock Reservation", "Warehouse Receipt Order", "Warehouse Issue Order", "Production Order", "Time Sheet Entry",
            "Piecework Order", "POS Receipt", "POS Shift", "Payment Order", "Payment Request", "Reconciliation Act",
            "Payroll Statement", "Asset Transfer", "Asset Count", "Budget",
        }
        registered_codes()
        for rule in postings._RULES:
            self.assertNotIn(rule.doctype, silent, f"{rule.code}: {rule.doctype} writes no entries")

    def test_every_rule_names_a_known_doctype(self):
        from beeone_app.ledger import postings

        registered_codes()
        for rule in postings._RULES:
            self.assertTrue(frappe.db.exists("DocType", rule.doctype), f"{rule.code}: no DocType {rule.doctype}")
            self.assertTrue(
                frappe.get_meta(rule.doctype).has_field("reflect_in_ledger"),
                f"{rule.code}: {rule.doctype} has no «Відображати в бухобліку»",
            )


class TestEveryRuleHasATest(BeeOneTestCase):
    def test_every_registered_rule_is_named_in_a_posting_test(self):
        """AC3: each rule has a per-document test (the files test_t2267_posting_*.py, and the posting tests of the later tasks
        test_t*_postings.py, name its code)."""
        folder = Path(__file__).parent
        files = sorted({*folder.glob("test_t2267_posting_*.py"), *folder.glob("test_t*_postings.py"), *(folder.parent / f for f in OTHER_POSTING_TESTS)})
        text = "".join(path.read_text(encoding="utf-8") for path in files)
        missing = sorted(code for code in registered_codes() if f'"{code}"' not in text)
        self.assertEqual(missing, [], "rules without a posting test")
