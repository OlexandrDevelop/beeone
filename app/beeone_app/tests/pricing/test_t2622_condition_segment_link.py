"""T-2622: the column «Сегмент» of the conditions of an Automatic Discount is a link to Counterparty Segment.

docs/ціноутворення/автоматичні-знижки.md: «Сегмент | segment | Посилання: Сегменти контрагентів». The patch
beeone_app.pricing.patches.t2622_condition_segment_link matches the free-text values of the former Data column with the
segments by name and clears (and logs) the ones with no segment; a second run changes nothing.
"""

from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.pricing.patches.t2622_condition_segment_link import execute
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.counterparties import make_counterparty_segment
from beeone_app.tests.factories.pricing import make_automatic_discount

CHILD = "Automatic Discount Condition"


def _condition(segment):
    return {"condition_kind": "counterparty_segment", "segment": segment}


class TestT2622ConditionSegmentLink(HiveFirmTestCase):
    def _discount(self, segment, *rows):
        doc = make_automatic_discount(conditions=[_condition(segment.name) for _ in range(len(rows))])
        # the stored free text of the former Data column, written past the link check
        for row, value in zip(doc.conditions, rows):
            frappe.db.set_value(CHILD, row.name, "segment", value, update_modified=False)
        return doc

    def _segments(self, doc):
        return frappe.get_all(CHILD, filters={"parent": doc.name}, pluck="segment", order_by="idx")

    def test_field_is_a_link_and_patch_registered(self):
        field = frappe.get_meta(CHILD).get_field("segment")
        self.assertEqual(field.fieldtype, "Link")
        self.assertEqual(field.options, "Counterparty Segment")
        patches = Path(frappe.get_app_path("beeone_app", "patches.txt")).read_text(encoding="utf-8").split()
        self.assertIn("beeone_app.pricing.patches.t2622_condition_segment_link", patches)

    def test_values_matched_by_name_unknown_cleared_and_logged(self):
        segment = make_counterparty_segment()
        other = make_counterparty_segment()
        loose = f"  {segment.name.upper()} "
        doc = self._discount(segment, segment.name, loose, "No such segment T2622", other.name)
        modified = frappe.db.get_value(CHILD, {"parent": doc.name, "idx": 1}, "modified")
        with patch("frappe.log_error") as log:
            cleared = execute()
        self.assertEqual(self._segments(doc), [segment.name, segment.name, None, other.name])
        self.assertEqual([(row.parent, row.idx, row.segment) for row in cleared if row.parent == doc.name],
                         [(doc.name, 3, "No such segment T2622")])
        log.assert_called_once()
        self.assertIn("No such segment T2622", log.call_args.kwargs["message"])
        self.assertIn(doc.name, log.call_args.kwargs["message"])
        self.assertEqual(frappe.db.get_value(CHILD, {"parent": doc.name, "idx": 1}, "modified"), modified)
        # the matched segments are references: the link check of the document passes on save
        saved = frappe.get_doc("Automatic Discount", doc.name)
        saved.conditions = [row for row in saved.conditions if row.segment]
        saved.save(ignore_permissions=True)
        self.assertEqual(self._segments(doc), [segment.name, segment.name, other.name])

    def test_ambiguous_name_is_cleared(self):
        base = make_counterparty_segment()
        # the form forbids a name repeated in another case; older data may have one
        twin = base.name.lower()
        frappe.db.sql('UPDATE "tabCounterparty Segment" SET "name" = %s, "segment_name" = %s WHERE "name" = %s',
                      (twin, twin, make_counterparty_segment().name))
        doc = self._discount(base, base.name.title() + " ", base.name, twin)
        with patch("frappe.log_error"):
            execute()
        self.assertEqual(self._segments(doc), [None, base.name, twin])

    def test_patch_is_repeatable(self):
        segment = make_counterparty_segment()
        doc = self._discount(segment, segment.name.lower(), "Unknown T2622")
        with patch("frappe.log_error"):
            execute()
        first = self._segments(doc)
        count = frappe.db.count(CHILD)
        with patch("frappe.log_error") as log:
            self.assertEqual([row for row in execute() if row.parent == doc.name], [])
        self.assertEqual(self._segments(doc), first)
        self.assertEqual(frappe.db.count(CHILD), count)
        self.assertFalse(any(doc.name in str(call) for call in log.call_args_list))

    def test_unknown_segment_rejected_on_save(self):
        segment = make_counterparty_segment()
        doc = make_automatic_discount(conditions=[_condition(segment.name)])
        doc.conditions[0].segment = "No such segment T2622"
        with self.assertRaises(frappe.LinkValidationError):
            doc.save(ignore_permissions=True)
