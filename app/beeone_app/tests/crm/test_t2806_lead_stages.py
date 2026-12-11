# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2806: the standard lead stages (docs/crm/етапи-воронки.md, «Стандартні етапи») and the patch for existing sites.

Each test starts from its own set of stages: the table is emptied inside the test transaction (rolled back afterwards).
"""

from unittest.mock import patch

import frappe

from beeone_app.crm.setup import lead_stages
from beeone_app.patches import t2806_standard_lead_stages
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.crm import make_lead_stage

STANDARD = [
    ("Новий", "open", 10, 10.0, "#9e9e9e"),
    ("Кваліфікація", "open", 20, 25.0, "#2f54eb"),
    ("Комерційна пропозиція", "open", 30, 50.0, "#e8590c"),
    ("Переговори", "open", 40, 75.0, "#7a5af8"),
    ("Виграно", "won", 900, 100.0, "#4caf50"),
    ("Втрачено", "lost", 910, 0.0, "#f44336"),
]
FIELDS = ["name", "title", "stage_kind", "sort_order", "probability", "color", "is_inactive", "modified"]


def snapshot():
    return [tuple(row) for row in frappe.get_all("Lead Stage", fields=FIELDS, order_by="sort_order asc, name asc", as_list=True)]


def standard_of(rows):
    return [(r[1], r[2], r[3], float(r[4]), r[5]) for r in rows]


def run_patch():
    # the patch commits; inside a test the transaction must stay open for the rollback
    with patch.object(frappe.db, "commit"):
        t2806_standard_lead_stages.execute()


class StagesCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.delete("Lead Stage")

    def old_default(self):
        """The stages a site got before T-2806: «Новий», «Виграно», «Втрачено» only."""
        for title, kind, order, probability, color in (STANDARD[0], STANDARD[4], STANDARD[5]):
            make_lead_stage(title=title, code=f"OLD{order}", stage_kind=kind, sort_order=order, probability=probability,
                            color=color)


class TestNewSite(StagesCase):
    def test_a_new_site_gets_the_six_standard_stages(self):
        lead_stages.ensure_predefined_stages()
        self.assertEqual(standard_of(snapshot()), STANDARD)

    def test_the_open_stages_are_between_new_and_the_final_ones_with_growing_probability(self):
        lead_stages.ensure_predefined_stages()
        open_rows = [r for r in snapshot() if r[2] == "open"]
        self.assertEqual([r[1] for r in open_rows], ["Новий", "Кваліфікація", "Комерційна пропозиція", "Переговори"])
        self.assertEqual([float(r[4]) for r in open_rows], sorted(float(r[4]) for r in open_rows))
        self.assertTrue(all(0 < float(r[4]) < 100 for r in open_rows))


class TestPatch(StagesCase):
    def test_the_patch_adds_the_missing_stages_to_the_old_default(self):
        self.old_default()
        before = {r[1]: r for r in snapshot()}
        run_patch()
        rows = snapshot()
        self.assertEqual(standard_of(rows), STANDARD)
        # the three stages that existed are kept as they were (same values, not saved again)
        for row in rows:
            if row[1] in before:
                self.assertEqual(row, before[row[1]])

    def test_the_patch_is_idempotent(self):
        self.old_default()
        run_patch()
        first = snapshot()
        run_patch()
        run_patch()
        self.assertEqual(snapshot(), first)

    def test_own_open_stages_of_a_client_are_not_changed_and_nothing_is_added(self):
        self.old_default()
        make_lead_stage(title="Демонстрація", code="OWN1", sort_order=15, probability=30, color="#123456")
        make_lead_stage(title="Переговори", code="OWN2", sort_order=60, probability=60, color="#654321")
        before = snapshot()
        run_patch()
        self.assertEqual(snapshot(), before)
        self.assertFalse(frappe.db.exists("Lead Stage", {"title": "Кваліфікація"}))
        self.assertFalse(frappe.db.exists("Lead Stage", {"title": "Комерційна пропозиція"}))

    def test_an_inactive_own_open_stage_also_counts_as_the_client_funnel(self):
        self.old_default()
        make_lead_stage(title="Старий етап", code="OWN3", sort_order=50, probability=40, is_inactive=1)
        before = snapshot()
        run_patch()
        self.assertEqual(snapshot(), before)

    def test_a_renamed_or_recoloured_new_stage_is_kept(self):
        self.old_default()
        frappe.db.set_value("Lead Stage", "Новий", {"probability": 5, "color": "#000000"})
        run_patch()
        new = frappe.db.get_value("Lead Stage", "Новий", ["probability", "color"], as_dict=True)
        self.assertEqual((float(new.probability), new.color), (5.0, "#000000"))
        self.assertTrue(frappe.db.exists("Lead Stage", {"title": "Переговори", "stage_kind": "open"}))

    def test_missing_predefined_final_stage_is_restored_without_touching_own_stages(self):
        make_lead_stage(title="Новий", code="OLD10", sort_order=10, probability=10)
        make_lead_stage(title="Виграно", code="OLD900", stage_kind="won", sort_order=900)
        make_lead_stage(title="Дзвінок", code="OWN4", sort_order=20, probability=20)
        run_patch()
        self.assertTrue(frappe.db.exists("Lead Stage", {"stage_kind": "lost"}))
        self.assertEqual(frappe.db.count("Lead Stage", {"stage_kind": "open"}), 2)

    def test_the_patch_is_registered(self):
        from frappe.modules.patch_handler import get_patches_from_app

        self.assertIn("beeone_app.patches.t2806_standard_lead_stages", get_patches_from_app("beeone_app"))
