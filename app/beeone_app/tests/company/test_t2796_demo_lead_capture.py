"""T-2796: прийом заявок (T-2795) у демоданих — форми, ліди з UTM, повторна заявка, наявний клієнт, Meta через емулятор.

Перевірки йдуть на сайті з уже згенерованим демо (`bench beeone demo --app beeone_app --scale medium`); без нього — skip.
Інвентар і структура списку очищення перевіряються завжди.
"""

import unittest

import frappe

from beeone_app.company import first_run
from beeone_app.company.demo_data.coverage import SERVICE, inventory, report
from beeone_app.company.first_run import DEMO_TAG

NEW = ("Lead Capture Form", "Lead Capture Log", "Meta Lead Ads Settings")


def has_demo() -> bool:
    return bool(frappe.db.exists("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}))


class TestDemoLeadCaptureLists(unittest.TestCase):
    def test_new_doctypes_are_not_service_and_are_cleaned_on_reset(self):
        self.assertFalse(set(NEW) & set(SERVICE))
        order = [d for d, _tree in first_run.DEMO_CATALOGS]
        for doctype in NEW:
            self.assertIn(doctype, order)
        # журнал → ліди → форма й підключення Meta → джерела: посилання не заважають видаленню
        for first, second in (("Lead Capture Log", "Lead"), ("Lead", "Lead Capture Form"), ("Lead Capture Form", "Lead Source"),
                ("Lead Capture Log", "Meta Lead Ads Settings"), ("Meta Lead Ads Settings", "Lead Source")):
            self.assertLess(order.index(first), order.index(second), (first, second))


class TestDemoLeadCapture(unittest.TestCase):
    def setUp(self):
        if not has_demo():
            self.skipTest("Потрібен сайт із демонабором medium (bench beeone demo --app beeone_app --scale medium)")

    def test_inventory_counts_the_new_doctypes_as_data(self):
        rows = {r["doctype"]: r for r in inventory()}
        for doctype in NEW:
            self.assertEqual(rows[doctype]["status"], "data", doctype)

    def test_forms_with_sources_and_responsible(self):
        forms = frappe.get_all("Lead Capture Form", fields=["name", "source", "distribution", "responsible", "token", "is_active"])
        self.assertGreaterEqual(len(forms), 2)
        self.assertTrue(all(f.source and f.token and f.is_active for f in forms))
        self.assertEqual({f.distribution for f in forms}, {"single", "round_robin"})
        self.assertTrue(all(f.responsible for f in forms if f.distribution == "single"))

    def test_leads_with_utm_and_a_journal_row_each(self):
        rows = report()["lead_capture"]
        self.assertGreaterEqual(rows["utm_leads"], 5)
        utm = {(r.utm_source, r.utm_medium) for r in frappe.get_all("Lead", filters={"capture_channel": ["is", "set"]}, fields=["utm_source", "utm_medium"])}
        self.assertTrue({("google", "cpc"), ("facebook", "paid")} <= utm, utm)
        self.assertTrue(any(source == "instagram" for source, _medium in utm), utm)
        # кожен лід прийому має запис журналу «created» (і форма/підключення його джерела)
        for lead in frappe.get_all("Lead", filters={"capture_channel": ["is", "set"]}, pluck="name"):
            self.assertTrue(frappe.db.exists("Lead Capture Log", {"lead": lead, "result": "created"}), lead)
        self.assertGreaterEqual(rows["logs"].get("created", 0), 7)
        self.assertEqual(rows["logs"].get("rejected", 0), 0)
        # цими лідами користуються звіти «Аналіз джерел лідів» і «Воронка продажів»: джерело й етап заповнені
        self.assertFalse(frappe.db.exists("Lead", {"capture_channel": ["is", "set"], "source": ["is", "not set"]}))

    def test_repeated_request_is_an_event_on_the_open_lead(self):
        self.assertGreaterEqual(report()["lead_capture"]["repeats"], 1)
        event = frappe.get_all("CRM Event", filters={"subject": "Повторна заявка"}, fields=["lead"], limit_page_length=1)[0]
        self.assertTrue(frappe.db.get_value("Lead", event.lead, "capture_channel"))
        self.assertTrue(frappe.db.exists("Lead Capture Log", {"lead": event.lead, "result": "appended"}))
        # повторна заявка не створює другого ліда: один лід на один телефон
        self.assertEqual(frappe.db.count("Lead", {"lead_name": "Крамниця «Свіжий мед»"}), 1)

    def test_request_of_an_existing_client_links_the_counterparty(self):
        leads = frappe.get_all("Lead", filters={"capture_channel": ["is", "set"], "existing_client": 1}, fields=["counterparty"])
        self.assertGreaterEqual(len(leads), 1)
        self.assertTrue(all(l.counterparty and frappe.db.exists("Counterparty", l.counterparty) for l in leads))

    def test_meta_leads_through_the_emulator_only(self):
        settings = frappe.get_all("Meta Lead Ads Settings", fields=["mode", "is_active"])
        self.assertGreaterEqual(len(settings), 1)
        self.assertEqual({s.mode for s in settings}, {"emulator"})
        self.assertEqual(report()["lead_capture"]["live_meta"], 0)
        leads = frappe.get_all("Lead", filters={"capture_channel": "meta"}, fields=["utm_source", "utm_medium", "name"])
        self.assertGreaterEqual(len(leads), 2)
        self.assertEqual({l.utm_source for l in leads}, {"facebook", "instagram"})
        for lead in leads:
            self.assertTrue(frappe.db.exists("Lead Capture Log", {"lead": lead.name, "channel": "meta", "result": "created"}))
            self.assertTrue(frappe.db.exists("Task Entry", {"lead": lead.name}))
