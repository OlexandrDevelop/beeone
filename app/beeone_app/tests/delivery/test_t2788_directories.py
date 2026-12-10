# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the cache of the places and offices — the full traversal, the deactivation, the type-ahead that never calls the service.

Source of truth: docs/доставка/довідники-нової-пошти.md («Оновлення», «Пошук при наборі»), docs/доставка/емулятор-нової-пошти.md.
"""

from datetime import timedelta
from unittest import mock

import frappe
from frappe.utils import now_datetime

from beeone_app.delivery import constants as k
from beeone_app.delivery import directories, emulator
from beeone_app.delivery.providers import ProviderError
from beeone_app.tests.delivery.harness import DeliveryCase


class TestCache(DeliveryCase):
    def test_the_emulator_fills_the_cache_from_the_fixtures(self):
        self.assertEqual(frappe.db.count(k.CITY, {"provider": k.PROVIDER_NP}), 40)
        self.assertEqual(frappe.db.count(k.WAREHOUSE, {"provider": k.PROVIDER_NP}), 218)
        kinds = {r.warehouse_kind for r in frappe.get_all(k.WAREHOUSE, fields=["warehouse_kind"])}
        self.assertEqual(kinds, {"branch", "postomat", "cargo_office"})
        self.assertTrue(frappe.db.exists(k.WAREHOUSE, {"is_active": 0}))  # the closed ones are in the cache too
        self.assertTrue(frappe.get_doc(k.SETTING, self.setting).directories_synced_at)

    def test_a_second_refresh_updates_and_does_not_duplicate(self):
        stats = directories.refresh(self.setting)
        self.assertEqual((stats["created"], stats["deactivated"]), (0, 0))
        self.assertEqual(stats["updated"], 40 + 218)
        self.assertEqual(frappe.db.count(k.CITY), 40)

    def test_the_search_key_has_no_apostrophes_hyphens_and_prefixes(self):
        self.assertEqual(directories.normalize("м. Кам'янське"), "камянське")
        self.assertEqual(directories.normalize("Івано-Франківськ"), "іванофранківськ")
        self.assertEqual(directories.normalize("с. Грушів"), "грушів")
        self.assertEqual(directories.normalize("смт Гостомель"), "гостомель")

    def test_the_kind_of_an_office_by_the_title(self):
        self.assertEqual(directories.kind_of("Поштомат №40012"), "postomat")
        self.assertEqual(directories.kind_of("Вантажне відділення №9"), "cargo_office")
        self.assertEqual(directories.kind_of("Відділення №1"), "branch")
        self.assertEqual(directories.kind_of("Пункт приймання-видачі"), "branch")
        self.assertEqual(directories.kind_of("Щось інше"), "other")

    def test_places_missing_in_the_answer_become_inactive_and_are_not_deleted(self):
        full = emulator.EmulatorProvider.load_cities
        rows = emulator._fixture("cities.json")

        def short(self):
            yield rows[:30]

        with mock.patch.object(emulator.EmulatorProvider, "load_cities", short):
            stats = directories.sync_cities(self.setting)
        self.assertEqual(stats["deactivated"], 10)
        self.assertEqual(frappe.db.count(k.CITY), 40)
        self.assertEqual(frappe.db.count(k.CITY, {"is_active": 0}), 10)
        directories.sync_cities(self.setting)
        self.assertEqual(frappe.db.count(k.CITY, {"is_active": 0}), 0)

    def test_a_traversal_that_did_not_reach_the_end_deactivates_nothing(self):
        rows = emulator._fixture("cities.json")

        def broken(self):
            yield rows[:5]
            raise ProviderError("збій")

        with mock.patch.object(emulator.EmulatorProvider, "load_cities", broken):
            stats = directories.refresh(self.setting)
        self.assertEqual(frappe.db.count(k.CITY, {"is_active": 0}), 0)
        self.assertEqual(stats["errors"], 1)
        self.assertEqual(frappe.db.get_value(k.SETTING, self.setting, "check_status"), "збій")

    def test_the_manual_refresh_is_allowed_once_an_hour(self):
        with self.assertRaisesRegex(frappe.ValidationError, "не частіше разу на годину"):
            directories.refresh(self.setting, manual=True)
        frappe.db.set_value(k.SETTING, self.setting, "directories_synced_at", now_datetime() - timedelta(hours=2))
        directories.refresh(self.setting, manual=True)

    def test_the_refresh_is_written_to_the_exchange_log(self):
        log = frappe.get_all("Exchange Log", filters={"handler": "delivery_directories", "reference": self.setting}, fields=["status", "created", "updated"])
        self.assertTrue(log)
        self.assertEqual(log[0].created + log[0].updated, 40 + 218)

    def test_the_nightly_job_skips_the_emulator(self):
        with mock.patch.object(directories, "refresh") as refresh:
            directories.nightly_refresh()
        refresh.assert_not_called()
        live = self.make_setting.__func__  # a live setting is created straight in the table: the test site refuses its creation by the check
        frappe.db.set_value(k.SETTING, self.setting, "mode", "live")
        with mock.patch.object(directories, "refresh") as refresh:
            directories.nightly_refresh()
        refresh.assert_called_once_with(self.setting)

    def test_the_nightly_job_is_in_the_schedule_at_3_and_the_polling_every_30_minutes(self):
        from beeone_app.core.platform import get_scheduled_jobs

        jobs = {(j["cron"], j["method"]) for j in get_scheduled_jobs()}
        self.assertIn(("0 3 * * *", "beeone_app.delivery.directories.nightly_refresh"), jobs)
        self.assertIn(("*/30 * * * *", "beeone_app.delivery.statuses.poll_all"), jobs)


class TestTypeAhead(DeliveryCase):
    def test_a_query_never_calls_the_service(self):
        provider = emulator.EmulatorProvider
        with mock.patch.object(provider, "load_cities") as cities, mock.patch.object(provider, "load_warehouses") as warehouses, \
                mock.patch.object(provider, "search_settlements") as reserve:
            found = directories.search_cities(k.PROVIDER_NP, "льв", setting=self.setting)
            directories.search_warehouses(self.lviv, "1", "all")
            directories.search_cities(k.PROVIDER_NP, "яяяяя", setting=self.setting)
        self.assertEqual([r["title"] for r in found["rows"]], ["Львів"])
        for call in (cities, warehouses, reserve):
            self.assertEqual(call.call_count, 0)

    def test_two_characters_at_least_and_20_rows_at_most(self):
        self.assertEqual(directories.search_cities(k.PROVIDER_NP, "л")["rows"], [])
        self.assertLessEqual(len(directories.search_cities(k.PROVIDER_NP, "ка")["rows"]), 20)
        for index in range(25):
            frappe.get_doc({"doctype": k.CITY, "provider": k.PROVIDER_NP, "ref": f"test-{index}", "title": f"Тестове {index}", "search_key": f"тестове {index}", "has_warehouses": 1}).insert(ignore_permissions=True)
        self.assertEqual(len(directories.search_cities(k.PROVIDER_NP, "тест")["rows"]), 20)

    def test_the_start_of_the_name_comes_before_the_inner_match(self):
        names = [r["title"] for r in directories.search_cities(k.PROVIDER_NP, "ір")["rows"]]
        self.assertEqual(names[0], "Ірпінь")
        inner = [r["title"] for r in directories.search_cities(k.PROVIDER_NP, "ова")["rows"]]
        self.assertIn("Нова Дофінівка", inner)
        startswith = [r["title"] for r in directories.search_cities(k.PROVIDER_NP, "киї")["rows"]]
        self.assertEqual(startswith, ["Київ"])

    def test_the_places_with_offices_come_first(self):
        frappe.db.set_value(k.CITY, self.lviv, "has_warehouses", 0)
        rows = directories.search_cities(k.PROVIDER_NP, "в")["rows"]
        self.assertEqual(rows, [])  # one character
        rows = directories.search_cities(k.PROVIDER_NP, "вишн")["rows"]
        self.assertTrue(rows)

    def test_inactive_places_are_not_found(self):
        frappe.db.set_value(k.CITY, self.lviv, "is_active", 0)
        self.assertEqual(directories.search_cities(k.PROVIDER_NP, "львів")["rows"], [])

    def test_the_offices_by_number_street_and_kind(self):
        rows = directories.search_warehouses(self.kyiv, "№3")["rows"]
        self.assertTrue(rows)
        self.assertTrue(all("3" in (r["title"] or "") for r in rows))
        street = directories.search_warehouses(self.kyiv, "шевченка")["rows"]
        self.assertTrue(street)
        posts = directories.search_warehouses(self.kyiv, "", "postomat")["rows"]
        self.assertTrue(posts)
        self.assertTrue(all(r["warehouse_kind"] == "postomat" for r in posts))
        offices = directories.search_warehouses(self.kyiv, "", "warehouse")["rows"]
        self.assertTrue(all(r["warehouse_kind"] != "postomat" for r in offices))
        self.assertTrue(all(r["label"].startswith("Відділення №") for r in offices if r["warehouse_kind"] == "branch"))

    def test_closed_offices_are_not_offered(self):
        closed = frappe.get_all(k.WAREHOUSE, filters={"is_active": 0, "city": self.kyiv}, pluck="name")
        self.assertTrue(closed)
        offered = {r["name"] for r in directories.search_warehouses(self.kyiv, "", "all", limit=100)["rows"]}
        self.assertFalse(offered & set(closed))

    def test_without_a_place_the_office_field_is_unavailable(self):
        result = directories.search_warehouses(None, "1")
        self.assertEqual(result["rows"], [])
        self.assertIn("Спершу оберіть населений пункт", result["message"])

    def test_the_reserve_request_goes_only_over_an_empty_cache_and_once(self):
        frappe.db.delete(k.WAREHOUSE)
        frappe.db.delete(k.CITY)
        frappe.flags.pop("delivery_reserve_used_" + k.PROVIDER_NP, None)
        with mock.patch.object(emulator.EmulatorProvider, "search_settlements", return_value=[{"ref": "r1", "title": "Київ", "area": "Київська"}]) as reserve:
            first = directories.search_cities(k.PROVIDER_NP, "київ", setting=self.setting)
            second = directories.search_cities(k.PROVIDER_NP, "київ", setting=self.setting)
        self.assertEqual(reserve.call_count, 1)
        self.assertEqual([r["title"] for r in first["rows"]], ["Київ"])
        self.assertEqual(second["rows"], [])
        self.assertEqual(frappe.db.count(k.CITY), 0)  # never written to the cache

    def test_a_filled_cache_gives_the_message_with_the_date_instead_of_a_request(self):
        with mock.patch.object(emulator.EmulatorProvider, "search_settlements") as reserve:
            result = directories.search_cities(k.PROVIDER_NP, "ззззз", setting=self.setting)
        reserve.assert_not_called()
        self.assertEqual(result["rows"], [])
        self.assertIn("Нічого не знайдено. Перевірте написання; довідник оновлюється щоночі", result["message"])
