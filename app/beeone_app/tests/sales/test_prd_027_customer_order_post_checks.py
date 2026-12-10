"""PRD-027: Customer Order — checks on posting: filled rows, reserve, contract currency, credit limit, state move, period.

Source of truth is docs/продажі/замовлення-покупця.md (section «Перевірки при записі і проведенні», fields Номенклатура,
Характеристика, Кількість, Ціна, Ставка ПДВ, Резерв, Стан замовлення). Where the task text differs from the docs:
- the docs end the period message with « (до {дата заборони})», the task has the bare text: the tests look for the bare text,
  which the docs form contains;
- `item` and `vat_rate` are mandatory columns of the child table `Customer Order Inventory`, so a row without them is
  stopped by the platform with its own text before the post check can run, and the folder of that child table is outside the
  write set of the task. The tests need the docs text («Не заповнено колонку …») from the insert or from the posting,
  wherever the row is first refused; Developer chooses how (a save check or a lighter structure);
- the test list gives `free_balance` as a substitute: the tests patch `beeone_app.inventory.stock_queries.free_balance`
  (module attribute), so the check must call it as `stock_queries.free_balance(...)`;
- the role of the right «Відвантаження понад ліміт» is the existing role «Credit Limit Override» (sales/platform.py);
- `test_state_transition_not_allowed`: the move is already refused on save by PRD-033 (`check_state`) with the same text, so it
  can be green before the work; it guards the contract of check 7 on posting.
Deferred without stubs: nothing; the payment calendar check (Σ % = 100) belongs to PRD-025.
"""

import re
from unittest.mock import patch

import frappe

from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Customer Order"
FREE_BALANCE = "beeone_app.inventory.stock_queries.free_balance"
MANAGER = "Менеджер з продажу"
HEAD = "Керівник"
OVERRIDE = "Credit Limit Override"


def _make_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return make_customer_order(**values)


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _vat_rate(rate=20.0):
    from beeone_app.tests.factories.products import make_vat_rate

    existing = frappe.db.get_value("VAT Rate", {"rate": rate, "vat_kind": "taxable", "disabled": 0}, "name")
    return existing or make_vat_rate(rate=rate).name


def _row(item, qty=1, price=250, **extra):
    """A consistent row of «Запаси» (VAT 20 % on top of the amount: qty 1 × price 250 → total 300)."""
    vat_rate = extra.pop("vat_rate", _vat_rate(20.0))
    rate = frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0 if vat_rate else 0
    amount = round(qty * price, 2)
    vat_amount = round(amount * rate / 100, 2)
    row = {
        "item": item.name if item else None,
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": (item.stock_uom if item else frappe.db.get_value("UOM", {}, "name")),
        "conversion_factor": 1,
        "price": price,
        "discount_percent": 0,
        "discount_amount": 0,
        "amount": amount,
        "vat_rate": vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }
    row.update(extra)
    return row


def _states():
    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

    ensure_predefined_states()
    names = {}
    for key in ("open", "in_progress", "completed", "canceled"):
        names[key] = frappe.db.get_value("Customer Order State", {"predefined_id": f"state_{key}"}, "name")
    return names


def _messages():
    return "\n".join(str(entry) for entry in (frappe.local.message_log or []))


class TestPrd027CustomerOrderPostChecks(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.states = _states()
        frappe.local.message_log = []

    # ---------------------------------------------------------------- helpers

    def _order(self, rows, **values):
        values.setdefault("order_state", self.states["open"])
        return _make_order(inventory=rows, **values)

    def assertPostRejected(self, rows, message, **values):
        """The order is refused with `message` on insert or on posting (never silently posted)."""
        with self.assertRaises(frappe.ValidationError) as ctx:
            order = self._order(rows, **values)
            order.submit()
        self.assertIn(message, str(ctx.exception))

    def _posted(self, rows, **values):
        order = self._order(rows, **values)
        order.submit()
        order.reload()
        self.assertEqual(order.docstatus, 1)
        return order

    def _contract_order(self, rows, credit_limit=1000, debt=800, mode="Заборона", currency="UAH", **values):
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        organization = make_organization().name
        counterparty = make_counterparty().name
        money = make_currency(currency).name
        # T-2779: the mode belongs to the credit line, the constant is its default when the line is created
        frappe.db.set_single_value("BeeOne Settings", "credit_limit_control", mode)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=money,
            credit_limit=credit_limit,
        )
        if debt:
            make_customer_settlements_row(counterparty, contract.name, debt)
        frappe.db.set_single_value("BeeOne Settings", "credit_limit_control", mode)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        self.contract = contract
        return self._order(
            rows, organization=organization, counterparty=counterparty, contract=contract.name, currency=money, **values
        )

    def _contract_texts(self, contract):
        return {contract.name, contract.get("contract_name") or contract.name}

    def _as(self, roles, fn):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=roles).name
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            return fn()
        finally:
            frappe.set_user(previous)

    # ---------------------------------------------------------------- rows

    def test_post_requires_rows(self):
        self.assertPostRejected([], "Не заповнено списки „Товари“ і „Послуги“")

    def test_post_row_item_required(self):
        item = _item()
        self.assertPostRejected(
            [_row(item), _row(None)], "Не заповнено колонку „Номенклатура“ у рядку 2 списку „Товари“"
        )

    def test_post_qty_positive(self):
        item = _item()
        row = _row(item, qty=0, amount=0, vat_amount=0, total=0)
        self.assertPostRejected([row], "Не заповнено колонку „Кількість“ у рядку 1 списку „Товари“")

    def test_post_variant_required_when_tracked(self):
        item = _item(use_variants=1)
        self.assertPostRejected([_row(item)], "Не заповнено колонку „Характеристика“ у рядку 1 списку „Товари“")

    def test_post_variant_not_required_without_tracking(self):
        item = _item()
        order = self._posted([_row(item)])
        self.assertFalse(order.inventory[0].item_variant)

    def test_post_vat_rate_required(self):
        item = _item()
        self.assertPostRejected(
            [_row(item, vat_rate=None, vat_amount=0, total=250)],
            "Не заповнено колонку „Ставка ПДВ“ у рядку 1 списку „Товари“",
        )

    def test_zero_price_warning_not_blocking(self):
        item = _item()
        row = _row(item, price=0, amount=0, vat_amount=0, total=0)
        order = self._order([row])
        frappe.local.message_log = []
        order.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)
        self.assertIn("У рядку 1 списку „Товари“ не вказано ціну", _messages())

    # ---------------------------------------------------------------- reserve

    def _warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit

        return make_business_unit(unit_type="warehouse")

    def _stocked(self, item, warehouse, qty):
        """A real free balance of `qty` of the item in the warehouse; returns the organization that owns it."""
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.inventory import put_stock

        organization = make_organization().name
        put_stock(organization, warehouse.name, item.name, qty)
        return organization

    def test_reserve_requires_free_balance(self):
        item = _item(item_name=f"Стіл {frappe.generate_hash(length=5)}")
        warehouse = self._warehouse()
        with patch(FREE_BALANCE, return_value=(3, 0)):
            self.assertPostRejected(
                [_row(item, qty=5, price=100, reserve=5)],
                f"Недостатньо вільного залишку „{item.item_name}“ на складі „{warehouse.title}“: потрібно 5, вільно 3",
                reserve_warehouse=warehouse.name,
            )

    def test_reserve_above_qty_rejected(self):
        item = _item()
        warehouse = self._warehouse()
        with patch(FREE_BALANCE, return_value=(50, 0)):
            with self.assertRaises(frappe.ValidationError):
                self._order([_row(item, qty=2, price=100, reserve=3)], reserve_warehouse=warehouse.name).submit()

    def test_reserve_enough_free_balance(self):
        item = _item()
        warehouse = self._warehouse()
        organization = self._stocked(item, warehouse, 5)
        order = self._posted(
            [_row(item, qty=5, price=100, reserve=5)], reserve_warehouse=warehouse.name, organization=organization
        )
        self.assertEqual(order.docstatus, 1)

    def test_reserve_ignores_services(self):
        # T-2755: a service is a row of «Послуги»; it has no reserve (the server clears it), nothing is checked
        service = _item(item_type="service")
        warehouse = self._warehouse()
        with patch(FREE_BALANCE, return_value=(0, 0)):
            order = self._posted(
                [], services=[_row(service, qty=1, price=100, reserve=1)], reserve_warehouse=warehouse.name
            )
        self.assertEqual(order.docstatus, 1)
        self.assertEqual(float(order.services[0].reserve), 0.0)

    def test_repost_counts_own_reserve(self):
        item = _item()
        warehouse = self._warehouse()
        organization = self._stocked(item, warehouse, 5)
        order = self._posted(
            [_row(item, qty=5, price=100, reserve=5)], reserve_warehouse=warehouse.name, organization=organization
        )
        order.comment = "in place"
        order.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)

    # ---------------------------------------------------------------- currency

    def test_currency_must_match_contract(self):
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

        organization = make_organization().name
        counterparty = make_counterparty().name
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=make_currency("UAH").name,
        )
        self.assertPostRejected(
            [_row(_item())],
            "Валюта документа не збігається з валютою договору",
            organization=organization,
            counterparty=counterparty,
            contract=contract.name,
            currency=make_currency("USD").name,
        )

    # ---------------------------------------------------------------- credit limit

    def _limit_message(self, contract, debt=800, limit=1000):
        pattern = "|".join(re.escape(text) for text in self._contract_texts(contract))
        return re.compile(
            rf"Перевищено ліміт заборгованості за договором „(?:{pattern})“: борг {debt} UAH, ліміт {limit} UAH"
        )

    def test_credit_limit_block_mode(self):
        order = self._contract_order([_row(_item())])
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.submit()
        self.assertRegex(str(ctx.exception), self._limit_message(self.contract))

    def test_credit_limit_warning_mode(self):
        order = self._contract_order([_row(_item())], mode="Попередження")
        frappe.local.message_log = []
        order.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)
        self.assertRegex(_messages(), self._limit_message(self.contract))

    def test_credit_limit_override_role(self):
        order = self._contract_order([_row(_item())])
        # without the right the same user is refused, with it the order is posted
        with self.assertRaises(frappe.ValidationError):
            self._as([HEAD], lambda: frappe.get_doc(DOCTYPE, order.name).submit())
        self._as([HEAD, OVERRIDE], lambda: frappe.get_doc(DOCTYPE, order.name).submit())
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)

    def test_credit_limit_zero_means_no_limit(self):
        order = self._contract_order([_row(_item())], credit_limit=0, debt=10000)
        order.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)

    def test_credit_limit_exact_boundary(self):
        order = self._contract_order([_row(_item())], debt=700)
        order.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 1)

    # ---------------------------------------------------------------- state and period

    def test_state_transition_not_allowed(self):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=[MANAGER]).name
        order = self._order([_row(_item())], order_state=self.states["completed"])
        frappe.db.set_value(DOCTYPE, order.name, "owner", user)
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            doc = frappe.get_doc(DOCTYPE, order.name)
            doc.order_state = self.states["open"]
            with self.assertRaises(frappe.ValidationError) as ctx:
                doc.submit()
        finally:
            frappe.set_user(previous)
        self.assertIn("Перехід зі стану „Завершене“ у „Відкрите“ недоступний", str(ctx.exception))
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 0)

    def test_period_lock_post_and_unpost(self):
        from beeone_app.tests.factories.finance import make_period_lock

        draft = self._order([_row(_item())])
        make_period_lock(organization=draft.organization, lock_date="2026-12-31")
        with self.assertRaises(frappe.ValidationError) as ctx:
            draft.submit()
        self.assertIn("Дата документа в закритому періоді", str(ctx.exception))
        self.assertEqual(frappe.db.get_value(DOCTYPE, draft.name, "docstatus"), 0)

        # a posted document of another organization is locked after posting: unposting is refused with the same text
        posted = self._posted([_row(_item())])
        make_period_lock(organization=posted.organization, lock_date="2026-12-31")
        with self.assertRaises(frappe.ValidationError) as ctx:
            posted.cancel()
        self.assertIn("Дата документа в закритому періоді", str(ctx.exception))
        self.assertEqual(frappe.db.get_value(DOCTYPE, posted.name, "docstatus"), 1)

    def test_canceled_state_skips_row_checks(self):
        item = _item(item_name=f"Стіл {frappe.generate_hash(length=5)}")
        empty = _row(item, qty=0, amount=0, vat_amount=0, total=0)
        # the same row blocks an open order, but not a canceled one
        self.assertPostRejected([empty], "Не заповнено колонку „Кількість“ у рядку 1 списку „Товари“")
        order = self._posted([empty], order_state=self.states["canceled"])
        self.assertEqual(order.docstatus, 1)

    def test_canceled_state_skips_list_check(self):
        order = self._posted([], order_state=self.states["canceled"])
        self.assertEqual(order.docstatus, 1)
