# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Режим ФОП T1: у меню лише 6 розділів ФОП, «Розширений режим» повертає звичайне меню."""

import frappe

from beeone_app.company import fop_mode
from beeone_app.company.settings import clear_settings_cache
from beeone_app.core.desk import FOP_HUBS, HUBS, beeone_sections
from beeone_app.tests.base import BeeOneTestCase

FOP_LABELS = ["Мій ФОП", "Доходи", "Рахунки й акти", "Податки", "Звіти", "Налаштування"]


class TestFopMenu(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        # the settings cache lives outside the rolled back transaction
        self.addCleanup(clear_settings_cache)

    def switch(self, value):
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", value)
        clear_settings_cache()

    def test_fop_mode_has_six_sections(self):
        self.switch(1)
        sections = beeone_sections()
        self.assertEqual([s["label"] for s in sections], FOP_LABELS)
        self.assertEqual(len(FOP_HUBS), 6)
        labels = {s["label"] for s in sections}
        for gone in ("Закупівлі та Склад", "Зарплата"):
            self.assertNotIn(gone, labels)
        home = sections[0]["commands"][0]
        self.assertEqual(home["target"], "beeone-desktop")

    def test_extended_mode_restores_usual_sections(self):
        self.switch(1)
        fop_mode.disable()
        sections = beeone_sections()
        self.assertNotEqual([s["label"] for s in sections], FOP_LABELS)
        self.assertGreater(len(sections), 6)
        self.assertEqual(sections[0]["label"], HUBS[0][1])
