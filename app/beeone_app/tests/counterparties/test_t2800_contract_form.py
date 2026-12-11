# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2800: compact form of the Counterparty Contract — legacy fields hidden, groups, visibility by the server rule."""

import json
from pathlib import Path
from unittest.mock import patch

from beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract import get_form_state
from beeone_app.tests.base import BeeOneTestCase

JSON = Path(__file__).resolve().parents[2] / "counterparties" / "doctype" / "counterparty_contract" / "counterparty_contract.json"


def _state(kind, enabled=()):
    with patch("beeone_app.company.settings.is_enabled", side_effect=lambda option: option in enabled):
        return get_form_state(json.dumps({"contract_kind": kind}))


class TestT2800ContractForm(BeeOneTestCase):
    def test_legacy_fields_hidden(self):
        fields = {f["fieldname"]: f for f in json.loads(JSON.read_text())["fields"]}
        self.assertTrue(fields["payment_term_days"].get("hidden"))
        self.assertTrue(fields["credit_limit"].get("hidden"))

    def test_groups(self):
        meta = json.loads(JSON.read_text())
        sections = [f["fieldname"] for f in meta["fields"] if f["fieldtype"] == "Section Break"]
        self.assertEqual(sections, ["prices_section", "additional_section"])
        order = meta["field_order"]
        # the settlement fields stay on the first tab with the header
        self.assertLess(order.index("payment_terms"), order.index("prices_section"))
        self.assertLess(order.index("prices_section"), order.index("commission_percent"))
        self.assertLess(order.index("additional_section"), order.index("comment"))

    def test_customer_hides_commission_and_counterparty_price_type(self):
        hidden = set(_state("with_customer", enabled={"use_discounts"})["hidden"])
        self.assertIn("commission_percent", hidden)
        self.assertIn("counterparty_price_type", hidden)
        self.assertNotIn("price_type", hidden)
        self.assertNotIn("discount_type", hidden)
        # legacy fields are never toggled by the form: they stay hidden by the doctype
        self.assertNotIn("credit_limit", hidden)
        self.assertNotIn("payment_term_days", hidden)

    def test_supplier_shows_counterparty_price_type(self):
        hidden = set(_state("with_supplier")["hidden"])
        self.assertNotIn("counterparty_price_type", hidden)
        self.assertIn("price_type", hidden)
        self.assertIn("discount_type", hidden)

    def test_options_hide_organization_and_currency(self):
        hidden = set(_state("with_customer")["hidden"])
        self.assertIn("organization", hidden)
        self.assertIn("settlement_currency", hidden)
        shown = set(_state("with_customer", enabled={"use_multiple_organizations", "use_multi_currency"})["hidden"])
        self.assertNotIn("organization", shown)
        self.assertNotIn("settlement_currency", shown)

    def test_commission_percent_by_option(self):
        self.assertIn("commission_percent", _state("with_commission_agent")["hidden"])
        self.assertNotIn("commission_percent", _state("with_commission_agent", enabled={"use_commission_out"})["hidden"])
