"""T-3098: reports on a phone and the captions of the filters.

The shell part (captions over the filters, the phone bar «period, organization [Відбори]»; core/frappe query_report.js and
_compact.scss) is common to every report and is checked in the browser (docs/довідка/звіти.md). The ОСВ stacks amount /
quantity / currency amount in one cell; its stacked columns carry `bo_trim_stack`, so a group row with the amount only is
drawn one line high (the empty trailing «Кількість», «Валютна сума» lines are dropped)."""

import json
import pathlib

from beeone_app.finance.report.trial_balance import trial_balance as osv
from beeone_app.tests.base import BeeOneTestCase


class TestReportFiltersPhone(BeeOneTestCase):
    def test_osv_stacked_columns_carry_the_trim_flag(self):
        columns, _data = osv.execute({})
        stacked = [c for c in columns if isinstance(c, dict) and c.get("bo_stack")]
        self.assertTrue(stacked)
        self.assertTrue(all(c.get("bo_trim_stack") for c in stacked))
        # the parts keep their order: amount first, so the trailing lines are the quantity and the currency amount
        self.assertEqual([p["fieldname"] for p in stacked[0]["bo_stack"]][0].split("_")[0], "opening")

    def test_every_filter_of_the_osv_has_a_label(self):
        js = (pathlib.Path(osv.__file__).parent / "trial_balance.js").read_text()
        for name in ("period_from", "period_to", "organization", "subconto_levels"):
            line = next(ln for ln in js.splitlines() if f'fieldname: "{name}"' in ln)
            self.assertIn("label: __(", line)
        self.assertTrue(json.dumps(osv.get_columns({})))
