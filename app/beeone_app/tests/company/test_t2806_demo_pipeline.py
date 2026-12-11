"""T-2806: демодані воронки — ліди на всіх етапах з історією в регістрі, наступними кроками, виграні й втрачені.

На сайті з уже згенерованим демо (`bench beeone demo --app beeone_app --scale medium`) перевіряються його ліди; інакше
сценарій `crm` повного демонабору запускається тут же, у транзакції тесту (відкочується), на стандартних етапах.
"""

from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime, nowdate

from beeone_app.company.demo_data import CRM_LEADS, Scenarios
from beeone_app.crm import pipeline
from beeone_app.crm.setup.lead_stages import ensure_predefined_stages
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.payroll import make_working_employee


def working_employee():
    from beeone_app.payroll.employee_history import refresh_current_fields

    employee = make_working_employee().name
    refresh_current_fields(employee)
    return frappe._dict(name=employee)


class TestDemoPipeline(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        if not frappe.db.exists("Lead", {"code": "ДЕМО-001"}):
            frappe.db.delete("Lead Stage")
            ensure_predefined_stages()
            demo = frappe._dict(start=nowdate(), staff=[working_employee(), working_employee()])
            Scenarios(demo).crm()
        self.leads = frappe.get_all("Lead", filters={"code": ["like", "ДЕМО-%"]},
            fields=["name", "stage", "status", "lost_reason", "counterparty", "created_on"])
        self.kinds = dict(frappe.get_all("Lead Stage", fields=["name", "stage_kind"], as_list=True))

    def open_leads(self):
        return [lead for lead in self.leads if self.kinds[lead.stage] == "open"]

    def test_all_demo_leads_are_created(self):
        self.assertEqual(len(self.leads), len(CRM_LEADS))

    def test_leads_stand_on_at_least_four_open_stages_most_after_new(self):
        by_stage = {}
        for lead in self.open_leads():
            by_stage.setdefault(lead.stage, 0)
            by_stage[lead.stage] += 1
        self.assertGreaterEqual(len(by_stage), 4, by_stage)
        self.assertEqual(set(by_stage), {"Новий", "Кваліфікація", "Комерційна пропозиція", "Переговори"})
        self.assertGreater(sum(by_stage.values()) - by_stage["Новий"], by_stage["Новий"])

    def test_the_board_shows_four_filled_columns(self):
        board = pipeline.get_board(search="")
        filled = [c["title"] for c in board["columns"] if c["count"]]
        self.assertGreaterEqual(len(filled), 4, filled)

    def test_won_and_lost_leads(self):
        won = [lead for lead in self.leads if lead.status == "converted"]
        lost = [lead for lead in self.leads if lead.status == "lost"]
        self.assertGreaterEqual(len(won), 2)
        self.assertTrue(all(lead.counterparty and self.kinds[lead.stage] == "won" for lead in won))
        # `--reset` видаляє демоджерела раніше за контрагентів: виграний клієнт демо не тримає посилання на джерело
        self.assertFalse(frappe.db.exists("Counterparty", {"name": ["in", [lead.counterparty for lead in won]],
            "lead_source": ["is", "set"]}))
        self.assertGreaterEqual(len(lost), 2)
        self.assertTrue(all((lead.lost_reason or "").strip() and self.kinds[lead.stage] == "lost" for lead in lost))

    def test_every_passed_stage_is_in_the_funnel_register_in_order_of_time(self):
        order = dict(frappe.get_all("Lead Stage", fields=["name", "sort_order"], as_list=True))
        for lead in self.leads:
            rows = frappe.get_all("Lead Stage Register", filters={"lead": lead.name}, fields=["stage", "period"],
                order_by="period asc")
            stages = []
            for row in rows:
                if not stages or stages[-1] != row.stage:
                    stages.append(row.stage)
            self.assertEqual(stages[0], "Новий", lead.name)
            self.assertEqual(stages[-1], lead.stage, lead.name)
            self.assertEqual([order[s] for s in stages], sorted(order[s] for s in stages), lead.name)
            if self.kinds[lead.stage] != "lost":
                passed = [s for s, kind in self.kinds.items() if kind == "open" and order[s] <= order.get(lead.stage, 0)]
                self.assertLessEqual(set(passed), set(stages), lead.name)
            # the history runs from the creation of the lead, not from the moment of generation
            self.assertLessEqual(abs(get_datetime(rows[0].period) - get_datetime(lead.created_on)), timedelta(minutes=1))
            self.assertLess(get_datetime(rows[-1].period), now_datetime())

    def test_average_cycle_is_about_fifteen_days(self):
        cycle = pipeline.avg_cycle_days()
        self.assertIsNotNone(cycle)
        self.assertGreaterEqual(cycle, 10)
        self.assertLessEqual(cycle, 20)

    def test_next_steps_are_overdue_today_and_future_and_some_have_none(self):
        steps = pipeline.next_steps([lead.name for lead in self.open_leads()])
        lights = [pipeline.light(steps.get(lead.name)) for lead in self.open_leads()]
        self.assertIn("green", lights)
        self.assertIn("yellow", lights)
        overdue = [s for s in steps.values() if get_datetime(s["at"]) < now_datetime()]
        self.assertTrue(overdue, "є прострочений крок")
        self.assertTrue(any(lead.name not in steps for lead in self.open_leads()), "є лід без кроку")
