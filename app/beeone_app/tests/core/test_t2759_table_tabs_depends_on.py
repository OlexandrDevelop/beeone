# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2759: a posted Customer Order of the kind «Продаж» showed the tabs of the work-order tables («Роботи і послуги»,
«Матеріали», «Виконавці»). Frappe triggers "form-refresh" (the BeeOne form draws the table tabs there) before
refresh_fields runs refresh_dependency, and a posted document is not drawn again; so the table tabs of the BeeOne
form evaluate the depends_on of each table themselves.
"""

import re
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase

WORK_ORDER_TABLES = ["works", "materials", "performers"]


def core_source(*parts) -> str:
    return Path(frappe.get_app_path("frappe", "public", *parts)).read_text(encoding="utf-8")


def render_tp_tabs_filter() -> str:
    """The filter of the available table tabs in F.render_tp of the core form template."""
    body = re.search(r"F\.render_tp = function \(frm\) \{(.*?)\n\t\};", core_source("js", "beeone", "form", "index.js"), re.S).group(1)
    return re.search(r"const available = .*?\}\);", body, re.S).group(0)


class TestT2759TableTabsDependsOn(BeeOneTestCase):
    def test_render_tp_evaluates_depends_on(self):
        """goal: a table whose depends_on is false has no tab, whatever the state of its wrapper at "form-refresh"."""
        tabs = render_tp_tabs_filter()
        self.assertIn("f.df.depends_on", tabs)
        self.assertIn("frm.layout.evaluate_depends_on_value(f.df.depends_on)", tabs)

    def test_form_refresh_comes_before_refresh_dependency(self):
        """The order that makes the check of the wrapper (hide-control) too early for a posted document."""
        form = core_source("js", "frappe", "form", "form.js")
        self.assertLess(form.index('$(document).trigger("form-refresh", [this])'), form.index("() => this.refresh_fields()"))

    def test_customer_order_work_order_tables_depend_on_the_kind(self):
        """The tables of the tabs: the work-order ones only for «Заказ-наряд», «Запаси» only for «Продаж»."""
        meta = frappe.get_meta("Customer Order")
        for fieldname in WORK_ORDER_TABLES:
            self.assertEqual(meta.get_field(fieldname).depends_on, "eval:doc.operation_kind=='work_order'", fieldname)
        self.assertEqual(meta.get_field("inventory").depends_on, "eval:doc.operation_kind=='sale'")
