# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.sales import make_customer_order_state

DOCTYPE = "Customer Order State"

EXPECTED = {
    "state_open": ("Відкрите", "open", "#9e9e9e", 10),
    "state_in_progress": ("В роботі", "in_progress", "#2196f3", 20),
    "state_completed": ("Завершене", "completed", "#4caf50", 30),
    "state_canceled": ("Скасоване", "canceled", "#f44336", 40),
}


def load_setup_module():
    try:
        return importlib.import_module("beeone_app.sales.setup.customer_order_states")
    except ImportError as exc:
        raise AssertionError(
            "beeone_app.sales.setup.customer_order_states is missing (PRD-150)"
        ) from exc


class TestPrd150OrderStatesData(HiveFirmTestCase):
    """Predefined Customer Order State elements (PRD-150)."""

    def setUp(self):
        super().setUp()
        self.mod = load_setup_module()
        # Start every test from a clean slate: no predefined or user states.
        frappe.db.delete(DOCTYPE)
        self.mod.ensure_predefined_states()

    def _by_predefined_id(self):
        rows = frappe.get_all(
            DOCTYPE,
            filters={"predefined_id": ["is", "set"]},
            fields=["name", "title", "state_group", "color", "sort_order", "predefined_id"],
        )
        return {row.predefined_id: row for row in rows}

    def test_four_predefined_created(self):
        rows = self._by_predefined_id()
        self.assertEqual(set(rows), set(EXPECTED))
        for pid, (title, group, _color, _order) in EXPECTED.items():
            with self.subTest(predefined_id=pid):
                self.assertEqual(rows[pid].title, title)
                self.assertEqual(rows[pid].state_group, group)

    def test_colors_by_group(self):
        rows = self._by_predefined_id()
        for pid, (_title, _group, color, order) in EXPECTED.items():
            with self.subTest(predefined_id=pid):
                self.assertEqual(rows[pid].color, color)
                self.assertEqual(rows[pid].sort_order, order)

    def test_idempotent(self):
        self.mod.ensure_predefined_states()
        self.mod.ensure_predefined_states()
        self.assertEqual(frappe.db.count(DOCTYPE, {"predefined_id": ["is", "set"]}), 4)
        self.assertEqual(frappe.db.count(DOCTYPE), 4)

    def test_rename_survives_rerun(self):
        name = self._by_predefined_id()["state_open"].name
        doc = frappe.get_doc(DOCTYPE, name)
        doc.title = "Нове"
        doc.save(ignore_permissions=True)

        self.mod.ensure_predefined_states()

        rows = self._by_predefined_id()
        self.assertEqual(rows["state_open"].title, "Нове")
        self.assertEqual(rows["state_open"].name, name)
        self.assertEqual(frappe.db.count(DOCTYPE), 4)

    def test_predefined_cannot_be_deleted(self):
        name = self._by_predefined_id()["state_open"].name
        with self.assertRaises(Exception):
            frappe.delete_doc(DOCTYPE, name, ignore_permissions=True)
        self.assertTrue(frappe.db.exists(DOCTYPE, name))

    def test_user_state_can_be_deleted(self):
        # Positive control: the deletion ban applies to predefined elements only.
        doc = make_customer_order_state()
        frappe.delete_doc(DOCTYPE, doc.name, ignore_permissions=True)
        self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

    def test_predefined_lookup(self):
        rows = self._by_predefined_id()
        for pid in EXPECTED:
            with self.subTest(predefined_id=pid):
                self.assertEqual(self.mod.predefined(pid), rows[pid].name)
        name = self.mod.predefined("state_in_progress")
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "state_group"), "in_progress")

    def test_first_open_state(self):
        rows = self._by_predefined_id()
        self.assertEqual(self.mod.first_open_state(), rows["state_open"].name)

        custom = make_customer_order_state(state_group="open", sort_order=5)
        self.assertEqual(self.mod.first_open_state(), custom.name)

        custom.db_set("deletion_mark", 1)
        self.assertEqual(self.mod.first_open_state(), rows["state_open"].name)

    def test_first_open_state_ignores_other_groups(self):
        make_customer_order_state(state_group="in_progress", sort_order=1)
        rows = self._by_predefined_id()
        self.assertEqual(self.mod.first_open_state(), rows["state_open"].name)

    def test_in_progress_has_own_group(self):
        name = self.mod.predefined("state_in_progress")
        group = frappe.db.get_value(DOCTYPE, name, "state_group")
        self.assertEqual(group, "in_progress")
        self.assertNotEqual(group, "open")
        open_predefined = frappe.get_all(
            DOCTYPE,
            filters={"predefined_id": ["is", "set"], "state_group": "open"},
            pluck="predefined_id",
        )
        self.assertEqual(open_predefined, ["state_open"])

    def test_after_migrate_restores_missing_states(self):
        frappe.db.delete(DOCTYPE)
        with patch("beeone_app.core.platform.after_migrate"), patch(
            "beeone_app.sales.platform.ensure_customer_order_state_catalog"
        ):
            importlib.import_module("beeone_app.hooks").run_after_migrate()
        self.assertEqual(set(self._by_predefined_id()), set(EXPECTED))

    def test_after_install_restores_missing_states(self):
        install = importlib.import_module("beeone_app.core.install")
        frappe.db.delete(DOCTYPE)
        with patch.object(install, "set_site_language"), patch.object(
            install, "set_time_zone"
        ), patch("beeone_app.ledger.chart.ensure_chart_of_accounts"), patch.object(
            frappe.db, "commit"
        ):
            install.after_install()
        self.assertEqual(set(self._by_predefined_id()), set(EXPECTED))

    def test_english_names_translated(self):
        path = Path(__file__).resolve().parents[2] / "sales" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        for source, (title, *_rest) in zip(
            ("Open", "In progress", "Completed", "Canceled"),
            (EXPECTED[k] for k in ("state_open", "state_in_progress", "state_completed", "state_canceled")),
        ):
            with self.subTest(source=source):
                self.assertEqual(rows.get(source), title)
