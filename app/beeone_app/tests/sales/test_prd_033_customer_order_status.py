# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-033: Customer Order — state machine: groups, allowed moves, roles, field locks, commands.

Source of truth is docs/продажі/замовлення-покупця.md (sections «Статуси», «Поведінка полів › Стан замовлення»,
«Замовлення-наряд › Додаткові стани»).

Where the task text is silent, the tests fix these points (decisions of the Test Writer):
- the machine is read through the BeeOne hook (`frappe.beeone.status.get_machine("Customer Order")`); its moves are keyed by
  the groups `open`, `in_progress`, `completed`, `canceled` of `Customer Order State.state_group`, a rule holds `roles` and `command`;
- `transition_allowed(from_state, to_state, roles)` takes names of `Customer Order State` and returns a bool;
- the error of a forbidden move is thrown when an existing order is saved with a changed `order_state`;
- the commands are run by `run_command(order_name, command)` in `customer_order_status.py`, it returns the order;
- «і вище» for the right of «Менеджер з продажу»: roles are not inherited, so the rule lists «Керівник» as well.

Deferred without stubs, because the object the check needs does not exist yet (movements of the order, PRD-031/032):
- `test_canceled_has_no_movements`, `test_completed_closes_order_and_releases_reserve`, `test_reopen_restores_movements`.
"""

import importlib

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Customer Order"
STATE = "Customer Order State"
SALES_MANAGER = "Менеджер з продажу"
HEAD = "Керівник"
STOREKEEPER = "Комірник"
GROUPS = {"open", "in_progress", "completed", "canceled"}


def _status_module():
    try:
        return importlib.import_module("beeone_app.sales.doctype.customer_order.customer_order_status")
    except ImportError as exc:
        raise AssertionError("beeone_app.sales.doctype.customer_order.customer_order_status is missing (PRD-033)") from exc


def _make_order(**values):
    from beeone_app.tests.factories.sales import make_customer_order

    return make_customer_order(**values)


class TestPrd033CustomerOrderStatus(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

        ensure_predefined_states()
        self.open = self._predefined("state_open")
        self.in_progress = self._predefined("state_in_progress")
        self.completed = self._predefined("state_completed")
        self.canceled = self._predefined("state_canceled")

    # ---------------------------------------------------------------- helpers

    def _predefined(self, predefined_id):
        name = frappe.db.get_value(STATE, {"predefined_id": predefined_id}, "name")
        self.assertTrue(name, f"predefined state {predefined_id} is missing")
        return name

    def _title(self, state):
        return frappe.db.get_value(STATE, state, "title")

    def _user(self, role):
        from beeone_app.tests.factories.company import make_user

        return make_user(roles=[role]).name

    def _owned_order(self, user, **values):
        """An order made by the administrator and owned by `user` (a manager writes only own documents)."""
        order = _make_order(**values)
        frappe.db.set_value(DOCTYPE, order.name, "owner", user)
        return order

    def _save_as(self, user, name, **changes):
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            doc = frappe.get_doc(DOCTYPE, name)
            doc.update(changes)
            doc.save()
            return doc
        finally:
            frappe.set_user(previous)

    def _save(self, name, **changes):
        doc = frappe.get_doc(DOCTYPE, name)
        doc.update(changes)
        doc.save()
        return doc

    def _rejected(self, message, fn, *args, **kwargs):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn(*args, **kwargs)
        self.assertIn(message, str(ctx.exception))

    def _move_text(self, a, b):
        return f"Перехід зі стану „{self._title(a)}“ у „{self._title(b)}“ недоступний"

    # ---------------------------------------------------------------- machine

    def test_machine_registered_in_hook(self):
        from frappe.beeone import status

        status.clear_cache()
        machine = status.get_machine(DOCTYPE)
        self.assertIsNotNone(machine, "beeone_status_machines has no «Customer Order»")
        pairs = set(machine.transitions)
        self.assertEqual({group for pair in pairs for group in pair}, GROUPS)
        for pair in [
            ("open", "in_progress"),
            ("in_progress", "completed"),
            ("open", "canceled"),
            ("in_progress", "canceled"),
            ("canceled", "open"),
            ("completed", "in_progress"),
        ]:
            self.assertIn(pair, pairs)
        for pair in [("open", "completed"), ("completed", "canceled"), ("canceled", "in_progress")]:
            self.assertNotIn(pair, pairs)
        self.assertTrue({SALES_MANAGER, HEAD} <= machine.roles("canceled", "open"))
        self.assertEqual(machine.roles("completed", "in_progress"), {HEAD})
        self.assertEqual(machine.command("open", "in_progress"), "Взяти в роботу")
        self.assertEqual(machine.command("in_progress", "completed"), "Завершити")
        self.assertEqual(machine.command("open", "canceled"), "Скасувати")
        self.assertEqual(machine.command("canceled", "open"), "Відкрити знову")

    # ---------------------------------------------------------------- moves

    def test_open_to_in_progress_to_completed_allowed(self):
        allowed = _status_module().transition_allowed
        self.assertTrue(allowed(self.open, self.in_progress, [SALES_MANAGER]))
        self.assertTrue(allowed(self.in_progress, self.completed, [SALES_MANAGER]))
        user = self._user(SALES_MANAGER)
        order = self._owned_order(user, order_state=self.open)
        self._save_as(user, order.name, order_state=self.in_progress)
        self._save_as(user, order.name, order_state=self.completed)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.completed)

    def test_open_to_completed_directly_rejected(self):
        self.assertFalse(_status_module().transition_allowed(self.open, self.completed, [SALES_MANAGER, HEAD]))
        order = _make_order(order_state=self.open)
        self._rejected("Перехід зі стану „Відкрите“ у „Завершене“ недоступний", self._save, order.name, order_state=self.completed)

    def test_any_except_completed_to_canceled(self):
        allowed = _status_module().transition_allowed
        for source in (self.open, self.in_progress):
            with self.subTest(source=source):
                self.assertTrue(allowed(source, self.canceled, [SALES_MANAGER]))
                order = _make_order(order_state=source)
                self._save(order.name, order_state=self.canceled)
                self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.canceled)
        self.assertFalse(allowed(self.completed, self.canceled, [SALES_MANAGER, HEAD]))
        order = _make_order(order_state=self.completed)
        self._rejected("Перехід зі стану „Завершене“ у „Скасоване“ недоступний", self._save, order.name, order_state=self.canceled)

    def test_canceled_to_open_for_sales_manager(self):
        allowed = _status_module().transition_allowed
        self.assertTrue(allowed(self.canceled, self.open, [SALES_MANAGER]))
        self.assertFalse(allowed(self.canceled, self.open, [STOREKEEPER]))
        user = self._user(SALES_MANAGER)
        order = self._owned_order(user, order_state=self.canceled)
        self._save_as(user, order.name, order_state=self.open)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.open)

    def test_completed_to_in_progress_only_for_head(self):
        allowed = _status_module().transition_allowed
        self.assertTrue(allowed(self.completed, self.in_progress, [HEAD]))
        self.assertFalse(allowed(self.completed, self.in_progress, [SALES_MANAGER]))
        manager = self._user(SALES_MANAGER)
        order = self._owned_order(manager, order_state=self.completed)
        self._rejected(
            "Перехід зі стану „Завершене“ у „В роботі“ недоступний", self._save_as, manager, order.name, order_state=self.in_progress
        )
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.completed)
        head = self._user(HEAD)
        self._save_as(head, order.name, order_state=self.in_progress)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.in_progress)

    def test_transition_within_same_group_allowed(self):
        from beeone_app.tests.factories.sales import make_customer_order_state

        own = make_customer_order_state(state_group="in_progress", title=f"У виробництві {make_tag(4)}").name
        allowed = _status_module().transition_allowed
        self.assertTrue(allowed(own, self.in_progress, [SALES_MANAGER]))
        self.assertTrue(allowed(self.in_progress, own, [SALES_MANAGER]))
        order = _make_order(order_state=own)
        self._save(order.name, order_state=self.in_progress)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.in_progress)

    # ---------------------------------------------------------------- choice

    def _choices(self, user, order):
        from beeone_app.core.choice import choice_filters

        previous = frappe.session.user
        frappe.set_user(user)
        try:
            doc = frappe.get_doc(DOCTYPE, order.name)
            return set(frappe.get_all(STATE, filters=choice_filters(doc, "order_state"), pluck="name"))
        finally:
            frappe.set_user(previous)

    def test_state_choice_offers_only_allowed(self):
        from beeone_app.tests.factories.sales import make_customer_order_state

        other_open = make_customer_order_state(state_group="open").name
        manager = self._user(SALES_MANAGER)
        offered = self._choices(manager, _make_order(order_state=self.open))
        self.assertTrue({self.open, self.in_progress, self.canceled, other_open} <= offered)
        self.assertNotIn(self.completed, offered)
        # from «Завершене» only the head may go back to work
        done = _make_order(order_state=self.completed)
        self.assertNotIn(self.in_progress, self._choices(manager, done))
        self.assertIn(self.in_progress, self._choices(self._user(HEAD), done))

    def test_work_order_states_filter(self):
        from beeone_app.tests.factories.sales import make_customer_order_state

        for_work = make_customer_order_state(state_group="open", for_work_orders=1).name
        manager = self._user(SALES_MANAGER)
        sale = _make_order(order_state=self.open)
        self.assertNotIn(for_work, self._choices(manager, sale))
        work_order = _make_order(operation_kind="work_order", order_state=for_work)
        self.assertIn(for_work, self._choices(manager, work_order))

    # ---------------------------------------------------------------- locks

    def test_in_progress_locks_inventory_rows(self):
        text = "У стані „В роботі“ рядки змінювати не можна"
        order = _make_order(order_state=self.in_progress)

        def change_qty():
            doc = frappe.get_doc(DOCTYPE, order.name)
            doc.inventory[0].qty = 5
            doc.save()

        def add_row():
            doc = frappe.get_doc(DOCTYPE, order.name)
            doc.append("inventory", {**doc.inventory[0].as_dict(), "name": None, "idx": None})
            doc.save()

        def remove_row():
            doc = frappe.get_doc(DOCTYPE, order.name)
            doc.remove(doc.inventory[0])
            doc.save()

        for action in (change_qty, add_row, remove_row):
            with self.subTest(action=action.__name__):
                self._rejected(text, action)
        self._save(order.name, comment="Коментар у роботі")
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "comment"), "Коментар у роботі")

    def test_open_leaves_inventory_rows_editable(self):
        order = _make_order(order_state=self.open)
        doc = frappe.get_doc(DOCTYPE, order.name)
        row = doc.inventory[0]
        rate = frappe.db.get_value("VAT Rate", row.vat_rate, "rate") or 0
        row.qty = 5
        row.amount = round(5 * row.price, 2)
        row.vat_amount = round(row.amount * rate / 100, 2)
        row.total = round(row.amount + row.vat_amount, 2)
        doc.save()
        self.assertEqual(frappe.db.get_value("Customer Order Inventory", {"parent": order.name}, "qty"), 5)

    def test_work_order_in_progress_edit_rules(self):
        order = _make_order(operation_kind="work_order", order_state=self.in_progress)
        from beeone_app.tests.forms import change_row

        # the quantity is changed as in the form: A2 recounts the amount (PRD-026 checks amount = qty × price − discount)
        doc = frappe.get_doc(DOCTYPE, order.name)
        change_row(doc, "works", 0, "qty", 3)
        doc.save()
        self.assertEqual(frappe.db.get_value("Customer Order Work", {"parent": order.name}, "qty"), 3)

        doc = frappe.get_doc(DOCTYPE, order.name)
        doc.works[0].price = 999
        with self.assertRaises(frappe.ValidationError):
            doc.save()

        doc = frappe.get_doc(DOCTYPE, order.name)
        change_row(doc, "materials", 0, "qty", 4)
        # «Годин» is counted by the server from the interval (docs/продажі/замовлення-покупця.md, «Годин»), which stays
        # within the works (09:00–11:00 of the factory): the performer's interval is shortened to one hour
        performer = doc.performers[0]
        change_row(doc, "performers", 0, "line_end", frappe.utils.add_to_date(performer.line_start, hours=1, as_string=True))
        doc.save()
        self.assertEqual(frappe.db.get_value("Customer Order Material", {"parent": order.name}, "qty"), 4)
        self.assertEqual(frappe.db.get_value("Customer Order Performer", {"parent": order.name}, "hours"), 1)

    def test_completed_only_state_and_comment_editable(self):
        order = _make_order(order_state=self.completed)
        from beeone_app.tests.factories.counterparties import make_counterparty

        other = make_counterparty().name
        self._rejected(
            "У стані „Завершене“ можна змінювати лише стан і коментар", self._save, order.name, counterparty=other
        )
        self._save(order.name, comment="Закрито")
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "comment"), "Закрито")
        self._save(order.name, order_state=self.in_progress)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.in_progress)

    def test_canceled_only_state_and_comment_editable(self):
        from beeone_app.tests.factories.counterparties import make_counterparty

        order = _make_order(order_state=self.canceled)
        self._rejected(
            "У стані „Скасоване“ можна змінювати лише стан і коментар",
            self._save,
            order.name,
            counterparty=make_counterparty().name,
        )
        self._save(order.name, comment="Скасовано")
        self._save(order.name, order_state=self.open)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), self.open)

    # ---------------------------------------------------------------- commands

    def test_commands_set_first_state_of_group(self):
        from beeone_app.sales.setup.customer_order_states import ensure_predefined_states
        from beeone_app.tests.factories.sales import make_customer_order_state

        # a clean catalog: the first state of a group by `sort_order` must not depend on records of other tests
        frappe.db.delete(STATE)
        ensure_predefined_states()
        in_progress = self._predefined("state_in_progress")
        completed = self._predefined("state_completed")
        early_completed = make_customer_order_state(state_group="completed", sort_order=5, title=f"Закрите {make_tag(4)}").name
        run_command = _status_module().run_command

        order = _make_order(order_state=self._predefined("state_open"))
        run_command(order.name, "Взяти в роботу")
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), in_progress)
        run_command(order.name, "Завершити")
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "order_state"), early_completed)
        self.assertNotEqual(early_completed, completed)
