"""T-2533: «Залишки та доступність» (Stock Balance Report) — the tab «Структура» of the report settings and the header.

Source: docs/склад/звіт-залишки-запасів.md («Групування», «Колонки»), docs/05-платформа.md («Звіти: вкладка «Структура»»).
The register reading is replaced by fixed rows: the tests check what the report builds from them — the levels chosen
in the variant of the user, the resources «one under another» (screen and Excel) and the labels of the columns.
"""

from unittest.mock import patch

import frappe
from frappe.beeone import report_variants
from frappe.translate import clear_cache

from beeone_app.inventory.report.stock_balance_report import stock_balance_report as sbr
from beeone_app.tests.base import HiveFirmTestCase

FILTERS = {"date_from": "2026-11-01", "date_to": "2026-11-22", "only_nonzero": 1, "show_cost": 1, "show_reserve": 0}


def register_row(warehouse, item, item_variant, opening=(0, 0), receipt=(0, 0), expense=(0, 0)):
    return {
        "organization": "ORG", "warehouse": warehouse, "item": item, "item_variant": item_variant, "batch": None,
        "category": "CAT", "item_name": item,
        "opening_qty": opening[0], "opening_cost": opening[1], "receipt_qty": receipt[0], "receipt_cost": receipt[1],
        "expense_qty": expense[0], "expense_cost": expense[1], "reserve_qty": 0,
    }


ROWS = [
    register_row("W1", "A", None, opening=(1, 10), receipt=(5, 50), expense=(2, 20)),
    register_row("W1", "B", "red", receipt=(3, 30)),
    register_row("W2", "A", "blue", opening=(4, 40)),
]


class TestStockBalanceStructure(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.delete("Report Variant", {"report": sbr.REPORT})
        self.previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        clear_cache()
        for target, value in (("_query", lambda filters: [dict(r) for r in ROWS]), ("_display_names", lambda d, l: {}),
                              ("self_check", lambda filters: []), ("has_cost_right", lambda user=None: True),
                              ("reservation_enabled", lambda: False)):
            patcher = patch.object(sbr, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        frappe.local.lang = self.previous_lang
        frappe.db.delete("Report Variant", {"report": sbr.REPORT})
        super().tearDown()

    def run_report(self, **extra):
        columns, data, _message = sbr.execute({**FILTERS, **extra})
        return columns, data

    def test_the_header_names_both_costs_and_dates_the_balances(self):
        """AC5: «Собівартість надходження» / «Собівартість витрат», «Залишок на <дата>» at the start and at the end."""
        report_variants.save_structure(sbr.REPORT, [], "columns")  # the default is «one under another»
        columns, _data = self.run_report()
        labels = {c["fieldname"]: c["label"] for c in columns}
        self.assertEqual(
            [labels[k] for k in ("opening_qty", "receipt_qty", "expense_qty", "closing_qty")],
            ["Залишок на 01.11.2026", "Надходження", "Витрата", "Залишок на 22.11.2026"],
        )
        self.assertEqual(
            [labels[k] for k in ("opening_cost", "receipt_cost", "expense_cost", "closing_cost")],
            ["Собівартість на 01.11.2026", "Собівартість надходження", "Собівартість витрат", "Собівартість на 22.11.2026"],
        )
        self.assertEqual(len(set(labels.values())), len(labels), "every column has a label of its own")

    def test_one_under_another_by_default_and_resources_turned_off(self):
        """User 2026-11-23: «one under another» with no settings; a resource turned off drops its columns."""
        columns, _data = self.run_report()
        names = [c["fieldname"] for c in columns]
        self.assertIn("opening", names)
        self.assertNotIn("opening_qty", names)
        report_variants.save_structure(sbr.REPORT, [], "stacked", hidden_resources=["receipt", "expense"])
        names = [c["fieldname"] for c in self.run_report()[0]]
        self.assertIn("opening", names)
        self.assertFalse({"receipt", "receipt_qty", "expense", "expense_cost"} & set(names))

    def test_the_report_declares_its_dimensions_and_resources(self):
        structure = report_variants.report_structure(sbr.REPORT, FILTERS)
        self.assertEqual(
            [(d["key"], d["label"]) for d in structure["dimensions"]],
            [("organization", "Організація"), ("warehouse", "Склад"), ("category", "Категорія номенклатури"),
             ("item", "Номенклатура"), ("item_variant", "Характеристика"), ("batch", "Партія"),
             ("registrar", "Документ-реєстратор")],
        )
        self.assertEqual((structure["default"], structure["max_levels"]), (["warehouse", "item", "item_variant"], 3))
        self.assertEqual(
            [(r["key"], r["label"], [p["key"] for p in r["parts"]]) for r in structure["resources"]],
            [("opening", "Залишок на 01.11.2026", ["opening_qty", "opening_cost"]),
             ("receipt", "Надходження", ["receipt_qty", "receipt_cost"]),
             ("expense", "Витрата", ["expense_qty", "expense_cost"]),
             ("closing", "Залишок на 22.11.2026", ["closing_qty", "closing_cost"])],
        )

    def test_default_levels_are_warehouse_item_variant(self):
        _columns, data = self.run_report()
        self.assertEqual(max(r["indent"] for r in data), 2)
        self.assertEqual([r["group"] for r in data if r["indent"] == 0], ["W1", "W2"])

    def test_a_level_turned_off_and_the_order_changed(self):
        """AC2: the variant without «Характеристика», Номенклатура → Склад."""
        report_variants.save_structure(sbr.REPORT, ["item", "warehouse"], "columns")
        _columns, data = self.run_report()
        self.assertEqual(
            [(r["indent"], r["group"], r["closing_qty"]) for r in data],
            [(0, "A", 8), (1, "W1", 4), (1, "W2", 4), (0, "B", 3), (1, "W1", 3)],
        )
        # the predefined variant gives its grouping, the choice of the user replaces it
        _columns, data = self.run_report(variant="Вартість запасів")
        self.assertEqual([r["group"] for r in data if r["indent"] == 0], ["A", "B"])
        # a grouping given to the report explicitly stays
        _columns, data = self.run_report(grouping=["warehouse"])
        self.assertEqual([(r["indent"], r["group"]) for r in data], [(0, "W1"), (0, "W2")])
        # «Скинути»: the default levels again
        report_variants.save_structure(sbr.REPORT, [], "columns")
        _columns, data = self.run_report()
        self.assertEqual(max(r["indent"] for r in data), 2)

    def test_resources_one_under_another(self):
        """AC3: the quantity and the cost of a measure in one column, two lines; the parts stay in the row."""
        report_variants.save_structure(sbr.REPORT, ["warehouse", "item"], "stacked")
        columns, data = self.run_report()
        self.assertEqual([c["fieldname"] for c in columns], ["group", "opening", "receipt", "expense", "closing", "avg_cost"])
        opening = columns[1]
        self.assertEqual(opening["bo_band"], "Залишок на 01.11.2026")
        self.assertEqual([p["label"] for p in opening["bo_stack"]], ["Кількість", "Собівартість"])
        w1 = [r for r in data if r["group"] == "W1"][0]
        self.assertEqual((w1["opening"], w1["receipt"], w1["expense"], w1["closing"]), ([1, 10], [8, 80], [2, 20], [7, 70]))
        self.assertEqual(w1["drill_targets"]["receipt"], w1["drill_targets"]["receipt_qty"])
        # without the cost a measure has one part: the columns stay as they are
        columns, _data = self.run_report(show_cost=0)
        self.assertEqual([c["fieldname"] for c in columns], ["group", "opening_qty", "receipt_qty", "expense_qty", "closing_qty"])

    def test_excel_is_built_with_the_same_structure(self):
        """AC2/AC3: the export re-runs the report for the user: the same levels and the stacked cells, as text lines."""
        from frappe.desk.query_report import build_xlsx_data

        report_variants.save_structure(sbr.REPORT, ["warehouse", "item"], "stacked")
        columns, data = self.run_report()
        result, _widths, _styles = build_xlsx_data(frappe._dict(columns=columns, result=data, report_name=sbr.REPORT))
        self.assertEqual(result[0][1].split("\n"), ["Залишок на 01.11.2026", "Кількість", "Собівартість"])
        first = result[1]
        self.assertEqual(first[0], "W1")
        self.assertEqual(first[1].split("\n"), ["1.000", "10.00"])
        self.assertEqual(first[2].split("\n"), ["8.000", "80.00"])
