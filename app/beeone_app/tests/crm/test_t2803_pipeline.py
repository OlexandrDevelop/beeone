# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2803: the server API of the workplace «Воронка продажів» (docs/crm/робоче-місце-воронка.md).

Every test isolates its leads by a unique tag in the name: `get_board(search=tag)` sees only them, whatever other leads
the site holds.
"""

from datetime import timedelta

import frappe
from frappe.utils import add_days, get_datetime, now_datetime

from beeone_app.crm import pipeline
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.crm import make_lead, make_lead_source, make_lead_stage
from beeone_app.tests.factories.payroll import make_working_employee


def working_employee(**values):
    from beeone_app.payroll.employee_history import refresh_current_fields

    employee = make_working_employee(**values).name
    refresh_current_fields(employee)
    return employee


def ensure_stage(kind):
    name = pipeline._first_stage(kind)
    if name:
        return name
    return make_lead_stage(title=f"{kind} {make_tag()}", stage_kind=kind, sort_order=900 if kind == "won" else 950).name


class Pipeline(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.set_user, "Administrator")
        self.tag = make_tag(10)
        self.source = make_lead_source().name
        self.employee = working_employee()
        self.first = make_lead_stage(title=f"P1 {self.tag}", sort_order=700, probability=20).name
        self.second = make_lead_stage(title=f"P2 {self.tag}", sort_order=710, probability=50, color="#123456").name
        self.won = ensure_stage("won")
        self.lost = ensure_stage("lost")

    def lead(self, amount=0, stage=None, **values):
        values.setdefault("lead_name", f"{self.tag} {make_tag()}")
        return make_lead(source=self.source, responsible=values.pop("responsible", self.employee),
                         stage=stage or self.first, expected_amount=amount, **values)

    def board(self, **kw):
        return pipeline.get_board(search=self.tag, **kw)

    def task(self, lead, due, state="new"):
        return frappe.get_doc({
            "doctype": "Task Entry", "subject": f"Крок {make_tag()}", "posting_date": min(now_datetime(), due),
            "due_date": due, "author_employee": self.employee, "assignee": self.employee, "priority": "normal",
            "state": state, "lead": lead,
        }).insert(ignore_permissions=True)

    def user_with_employee(self, role):
        user = frappe.get_doc({"doctype": "User", "email": f"{make_tag(8)}@example.com", "first_name": "P",
                               "last_name": "Pipeline", "send_welcome_email": 0,
                               "roles": [{"role": role}]}).insert(ignore_permissions=True)
        return user.name, working_employee(user=user.name)

    def card(self, board, lead):
        return next(c for c in board["cards"] if c["name"] == lead)


class TestColumnsAndKpi(Pipeline):
    def test_columns_are_open_active_stages_with_count_amount_probability_share(self):
        inactive = make_lead_stage(title=f"P3 {self.tag}", sort_order=720, is_inactive=1).name
        self.lead(1000, self.first)
        self.lead(3000, self.second)
        self.lead(0, self.second)
        board = self.board()
        names = [c["name"] for c in board["columns"]]
        self.assertIn(self.first, names)
        self.assertIn(self.second, names)
        self.assertNotIn(inactive, names)
        self.assertNotIn(self.won, names)
        self.assertNotIn(self.lost, names)
        orders = [frappe.db.get_value("Lead Stage", n, "sort_order") for n in names]
        self.assertEqual(orders, sorted(orders), "columns follow sort_order")
        second = next(c for c in board["columns"] if c["name"] == self.second)
        self.assertEqual((second["count"], second["amount"], second["probability"], second["color"]),
                         (2, 3000, 50, "#123456"))
        self.assertAlmostEqual(second["share"], 75.0)

    def test_kpi_count_amount_weighted_forecast(self):
        self.lead(1000, self.first)
        self.lead(3000, self.second)
        kpi = self.board()["kpi"]
        self.assertEqual(kpi["open_count"], 2)
        self.assertEqual(kpi["amount"], 4000)
        # Σ amount × probability of the stage: 1000 × 20 % + 3000 × 50 %
        self.assertAlmostEqual(kpi["weighted"], 1700)

    def test_closed_and_deleted_leads_are_not_on_the_board(self):
        lost = self.lead(500)
        pipeline.move_lead(lost.name, self.lost, lost_reason="Дорого")
        deleted = self.lead(700)
        frappe.db.set_value("Lead", deleted.name, "deletion_mark", 1)
        open_lead = self.lead(100)
        self.assertEqual([c["name"] for c in self.board()["cards"]], [open_lead.name])

    def test_average_cycle_from_created_on_to_won_in_the_register(self):
        lead = self.lead(100)
        frappe.db.set_value("Lead", lead.name, "created_on", now_datetime() - timedelta(days=4))
        pipeline.move_lead(lead.name, self.won)
        other = self.lead(100)
        frappe.db.set_value("Lead", other.name, "created_on", now_datetime() - timedelta(days=2))
        pipeline.move_lead(other.name, self.won)
        self.assertAlmostEqual(self.board()["kpi"]["avg_cycle_days"], 3.0, places=1)

    def test_average_cycle_is_empty_without_won_leads(self):
        self.lead(100)
        self.assertIsNone(self.board()["kpi"]["avg_cycle_days"])

    def test_search_by_phone_email_contact_and_source(self):
        tail = "".join(str(i % 10) for i in range(len(self.tag), len(self.tag) + 7))
        lead = self.lead(10, main_phone=f"+38 (067) {tail}", main_email=f"x{self.tag}@example.test",
                         is_company=1, contact_name=f"Contact {self.tag}")
        self.lead(10)
        self.assertEqual([c["name"] for c in pipeline.get_board(search=f"067{tail}")["cards"]
                          if c["name"] == lead.name], [lead.name])
        found = pipeline.get_board(search=f"x{self.tag}@EXAMPLE")["cards"]
        self.assertEqual([c["name"] for c in found], [lead.name])
        found = pipeline.get_board(search=f"contact {self.tag}")["cards"]
        self.assertEqual([c["name"] for c in found], [lead.name])
        source_title = frappe.db.get_value("Lead Source", self.source, "title")
        self.assertEqual(len(pipeline.get_board(search=source_title)["cards"]), 2)

    def test_quick_filters_large_and_counts(self):
        for amount in (100, 200, 300, 400, 5000):
            self.lead(amount)
        board = self.board(quick="large")
        # 75th percentile of 100…400, 5000 (linear) = 400
        self.assertEqual(board["large_threshold"], 400)
        self.assertEqual(sorted(c["expected_amount"] for c in board["cards"]), [400, 5000])
        self.assertEqual(board["counts"]["all"], 5)
        self.assertEqual(board["counts"]["large"], 2)
        self.assertEqual(board["kpi"]["open_count"], 2, "KPI follow the quick filter")

    def test_source_filter(self):
        mine = self.lead(1)
        make_lead(lead_name=f"{self.tag} other", stage=self.first, responsible=self.employee)
        self.assertEqual([c["name"] for c in self.board(source=self.source)["cards"]], [mine.name])


class TestMove(Pipeline):
    def register(self, lead):
        return frappe.get_all("Lead Stage Register", filters={"lead": lead}, fields=["stage", "previous_stage", "status"],
                              order_by="period asc, creation asc")

    def test_move_changes_stage_and_writes_register(self):
        lead = self.lead(100)
        before = len(self.register(lead.name))
        answer = pipeline.move_lead(lead.name, self.second)
        self.assertEqual(answer["stage"], self.second)
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "stage"), self.second)
        rows = self.register(lead.name)
        self.assertEqual(len(rows), before + 1)
        self.assertEqual((rows[-1].stage, rows[-1].previous_stage), (self.second, self.first))
        self.assertEqual(answer["card"]["stage"], self.second)

    def test_lost_without_reason_is_rejected(self):
        lead = self.lead(100)
        with self.assertRaises(frappe.ValidationError) as caught:
            pipeline.move_lead(lead.name, self.lost)
        self.assertIn("Вкажіть причину втрати", str(caught.exception))

    def test_lost_with_reason_closes_the_lead(self):
        lead = self.lead(100)
        answer = pipeline.move_lead(lead.name, self.lost, lost_reason="Обрали конкурента")
        self.assertEqual((answer["status"], answer["stage"]), ("lost", self.lost))
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "lost_reason"), "Обрали конкурента")
        self.assertEqual(self.register(lead.name)[-1].status, "lost")

    def test_won_runs_the_conversion(self):
        lead = self.lead(100)
        answer = pipeline.move_lead(lead.name, self.won)
        self.assertEqual(answer["status"], "converted")
        self.assertTrue(answer["counterparty"])
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "stage"), self.won)
        self.assertEqual(self.register(lead.name)[-1].status, "converted")

    def test_server_error_keeps_the_stage(self):
        lead = self.lead(100)
        inactive = make_lead_stage(title=f"P9 {self.tag}", sort_order=730, is_inactive=1).name
        with self.assertRaises(frappe.ValidationError):
            pipeline.move_lead(lead.name, inactive)
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "stage"), self.first)

    def test_move_needs_write_permission(self):
        lead = self.lead(100)
        with self.as_user(["Менеджер з продажу"]):
            with self.assertRaises(frappe.PermissionError):
                pipeline.move_lead(lead.name, self.second)


class TestLostReasonBlank(Pipeline):
    def test_blank_reason_is_rejected(self):
        lead = self.lead(100)
        with self.assertRaises(frappe.ValidationError):
            pipeline.move_lead(lead.name, self.lost, lost_reason="   ")
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "status"), "new")


class TestTrafficLight(Pipeline):
    def test_light_rules(self):
        now = get_datetime("2026-12-11 12:00:00")
        self.assertEqual(pipeline.light(None, now), "red")
        self.assertEqual(pipeline.light({"at": get_datetime("2026-12-11 11:59:00")}, now), "red")
        self.assertEqual(pipeline.light({"at": get_datetime("2026-12-11 18:00:00")}, now), "yellow")
        self.assertEqual(pipeline.light({"at": get_datetime("2026-12-12 09:00:00")}, now), "green")

    def test_card_light_from_tasks_and_events(self):
        none = self.lead(1)
        overdue = self.lead(1)
        self.task(overdue.name, now_datetime() - timedelta(hours=2))
        future = self.lead(1)
        self.task(future.name, add_days(now_datetime(), 3))
        # a done task is not a next step
        self.task(future.name, now_datetime() - timedelta(days=1), state="cancelled")
        event = self.lead(1)
        start = add_days(now_datetime(), 2)
        frappe.get_doc({
            "doctype": "CRM Event", "subject": "Зустріч", "event_kind": "meeting", "state": "planned",
            "start_at": start, "end_at": start + timedelta(hours=1), "lead": event.name, "responsible": self.employee,
        }).insert(ignore_permissions=True)
        board = self.board()
        lights = {c["name"]: c["light"] for c in board["cards"]}
        self.assertEqual(lights, {none.name: "red", overdue.name: "red", future.name: "green", event.name: "green"})
        self.assertEqual(self.card(board, event.name)["next_step"]["kind"], "event")
        self.assertEqual(board["counts"]["overdue"], 2)
        self.assertEqual({c["name"] for c in self.board(quick="overdue")["cards"]}, {none.name, overdue.name})

    def test_nearest_step_wins(self):
        lead = self.lead(1)
        self.task(lead.name, add_days(now_datetime(), 5))
        near = self.task(lead.name, now_datetime() - timedelta(minutes=5))
        card = self.card(self.board(), lead.name)
        self.assertEqual((card["next_step"]["name"], card["light"]), (near.name, "red"))

    def test_set_next_step_creates_and_closes_a_task(self):
        lead = self.lead(1)
        answer = pipeline.set_next_step(lead.name, subject="Подзвонити", due_date=str(add_days(now_datetime(), 1)))
        self.assertEqual(answer["card"]["light"], "green")
        task = frappe.get_doc("Task Entry", answer["created"])
        self.assertEqual((task.lead, task.assignee, task.state), (lead.name, self.employee, "new"))
        with self.assertRaises(frappe.ValidationError):
            pipeline.set_next_step(lead.name, close_task=task.name)  # «Опишіть результат завдання»
        answer = pipeline.set_next_step(lead.name, close_task=task.name, result="Домовились")
        self.assertEqual(frappe.db.get_value("Task Entry", task.name, "state"), "done")
        self.assertEqual(answer["card"]["light"], "red")
        # a done task of the lead is its first activity (A3)
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "status"), "in_progress")


class TestDrawer(Pipeline):
    def test_lead_details_feed_and_composer(self):
        lead = self.lead(100, utm_source="google", utm_campaign="winter")
        pipeline.add_activity(lead.name, "note", "Клієнт просить прайс")
        pipeline.add_activity(lead.name, "call", "Обговорили умови")
        pipeline.add_activity(lead.name, "task", "Надіслати КП", due_date=str(add_days(now_datetime(), 1)))
        data = pipeline.get_lead(lead.name)
        kinds = sorted((r["doctype"], r["kind"]) for r in data["feed"])
        self.assertEqual(kinds, [("CRM Event", "call"), ("CRM Event", "other"), ("Task Entry", "task")])
        self.assertEqual(data["marketing"]["utm_campaign"], "winter")
        self.assertTrue(data["can_write"])
        self.assertIsNone(data["debt"])
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "status"), "in_progress")

    def test_update_field_through_lead_save(self):
        lead = self.lead(100)
        data = pipeline.update_lead(lead.name, "expected_amount", "2500")
        self.assertEqual(data["values"]["expected_amount"], 2500)
        with self.assertRaises(frappe.ValidationError):
            pipeline.update_lead(lead.name, "expected_amount", "-1")
        with self.assertRaises(frappe.ValidationError):
            pipeline.update_lead(lead.name, "status", "converted")

    def test_converted_lead_is_read_only_and_offers_an_order(self):
        lead = self.lead(100)
        pipeline.move_lead(lead.name, self.won)
        data = pipeline.get_lead(lead.name)
        self.assertFalse(data["can_write"])
        self.assertTrue(data["counterparty"])
        self.assertTrue(data["can_order"])
        self.assertEqual(data["debt"], 0)


class TestUnsorted(Pipeline):
    def captured(self, **values):
        lead = self.lead(0, capture_channel="form", utm_source="fb", **values)
        return lead

    def test_queue_holds_new_captured_leads(self):
        captured = self.captured()
        self.lead(0)  # entered by hand: not in the queue
        names = [c["name"] for c in pipeline.get_unsorted(search=self.tag)]
        self.assertEqual(names, [captured.name])
        self.assertEqual(self.board()["counts"]["unsorted"], 1)

    def test_take_in_work(self):
        seller, seller_employee = self.user_with_employee("Менеджер з продажу")
        head, head_employee = self.user_with_employee("Керівник")
        captured = self.captured()
        frappe.set_user(seller)
        # the sales manager sees only own leads (RLS of Lead): the request of another manager is not in the queue
        self.assertEqual(pipeline.get_unsorted(search=self.tag), [])
        frappe.set_user(head)
        self.assertEqual(pipeline.take_in_work(captured.name), "in_progress")
        self.assertEqual(frappe.db.get_value("Lead", captured.name, "responsible"), head_employee)
        self.assertEqual(pipeline.get_unsorted(search=self.tag), [])

    def test_merge_into_existing_lead(self):
        email = f"dup{self.tag}@example.test"
        main = self.lead(0, main_email=email)
        captured = self.captured(main_email=email.upper())
        task = self.task(captured.name, add_days(now_datetime(), 1))
        self.assertEqual([d.name for d in pipeline.get_duplicates(captured.name)], [main.name])
        self.assertEqual(pipeline.merge_lead(captured.name, main.name), main.name)
        self.assertEqual(frappe.db.get_value("Task Entry", task.name, "lead"), main.name)
        repeat = frappe.get_all("CRM Event", filters={"lead": main.name, "subject": "Повторна заявка"}, pluck="name")
        self.assertEqual(len(repeat), 1)
        status, reason = frappe.db.get_value("Lead", captured.name, ["status", "lost_reason"])
        self.assertEqual(status, "lost")
        self.assertIn(main.code, reason)
        self.assertEqual(frappe.db.get_value("Lead", main.name, "status"), "new", "a repeated request keeps the status")
        with self.assertRaises(frappe.ValidationError):
            pipeline.merge_lead(main.name, main.name)

    def test_reject_needs_reason(self):
        captured = self.captured()
        with self.assertRaises(frappe.ValidationError):
            pipeline.reject_lead(captured.name, " ")
        self.assertEqual(pipeline.reject_lead(captured.name, "Спам"), "lost")


class TestMine(Pipeline):
    def test_mine_is_the_employee_of_the_user(self):
        user, mine = self.user_with_employee("Керівник")
        own = self.lead(1, responsible=mine)
        self.lead(1)
        frappe.set_user(user)
        board = self.board(quick="mine")
        self.assertEqual([c["name"] for c in board["cards"]], [own.name])
        self.assertEqual(board["counts"]["mine"], 1)
        self.assertEqual(board["employee"], mine)

    def test_create_lead_on_a_chosen_stage(self):
        name = pipeline.create_lead(f"{self.tag} new", self.source, responsible=self.employee, phone="+380671112233",
                                    expected_amount=900, stage=self.second)
        self.assertEqual(frappe.db.get_value("Lead", name, ["stage", "expected_amount"]), (self.second, 900))
        self.assertEqual(len(frappe.get_all("Lead Stage Register", filters={"lead": name})), 2)


class TestMenu(BeeOneTestCase):
    def test_workplace_is_in_clients_and_crm_and_follows_use_crm(self):
        from frappe.beeone.shell import get_sections

        from beeone_app.core import desk
        from beeone_app.tests.factories.company import enable_options

        self.assertTrue(frappe.db.exists("Page", "lead-pipeline"))
        self.assertEqual(desk.item_options({"target": "lead-pipeline"}), ["use_crm"])
        enable_options("use_crm")
        found = [(s["id"], c["group"], c["label"]) for s in get_sections("Administrator") for c in s["commands"]
                 if c["target"] == "lead-pipeline"]
        self.assertEqual(found, [("sales", "Клієнти та CRM", "Воронка продажів")])
