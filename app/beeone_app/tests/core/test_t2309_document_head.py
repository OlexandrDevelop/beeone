# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2309: the head of a document - one «Дата і час» cell, the price requisites in the head tab «Ціни і валюта» (T-2935: the last tab after «Основне», «Додатково»; no dialog).

The browser mechanism is in beeone (beeone.form.PAIRS / beeone.form.DETAILS); BeeOne declares the field list.
"""

import re
from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.core.forms import registry
from beeone_app.tests.base import BeeOneTestCase

LAYOUT_JS = Path(__file__).resolve().parents[2] / "public" / "js" / "beeone_form_layout.js"
PRICE_FIELDS = {"currency", "exchange_rate", "exchange_multiplicity", "price_type", "discount_type", "vat_taxation", "amount_includes_vat"}
SUMS = {"document_amount", "vat_amount", "discount_amount"}
# fields the tab must carry (the decision of 2026-11-20)
EXPECTED = PRICE_FIELDS | SUMS | {"counterparty_price_type"}


def declared_fields() -> set:
    text = LAYOUT_JS.read_text(encoding="utf-8")
    block = re.search(r"fields:\s*\[(.*?)\]", text, re.S).group(1)
    return set(re.findall(r"'([a-z_]+)'", block))


def documents():
    """Submittable DocTypes of BeeOne (not tables)."""
    out = []
    for name in frappe.get_all("DocType", filters={"module": ["in", frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")], "is_submittable": 1, "istable": 0}, pluck="name"):
        out.append(frappe.get_meta(name))
    return out


class TestT2309DocumentHead(BeeOneTestCase):
    def test_layout_declares_every_price_requisite(self):
        self.assertEqual(declared_fields(), EXPECTED)

    def test_layout_is_loaded_by_the_desk(self):
        hooks = (Path(__file__).resolve().parents[2] / "hooks.py").read_text(encoding="utf-8")
        self.assertIn("/assets/beeone_app/js/beeone_form_layout.js", hooks)

    def test_platform_has_the_mechanism(self):
        src = Path(frappe.get_app_path("frappe", "public", "js", "beeone", "form", "index.js")).read_text(encoding="utf-8")
        for needle in ("F.PAIRS", "F.DETAILS", 'key: "prices"'):
            self.assertIn(needle, src)

    def test_prices_are_a_tab_and_not_a_dialog(self):
        """T-2935: no button and no modal window «Ціни і валюта»; the fields are the last tab of the head card (T-2941)."""
        src = Path(frappe.get_app_path("frappe", "public", "js", "beeone", "form", "index.js")).read_text(encoding="utf-8")
        for gone in ("F.open_details", 'btn("details"', "bf-details-dlg", "bf_details"):
            self.assertNotIn(gone, src, gone)
        self.assertLess(src.index("let more = groups.find"), src.index('key: "prices"'))
        # T-2941: the tab belongs to the head card (header_groups); the groups of the tables get it only without a head
        self.assertIn("hgroups = hgroups.concat([prices])", src)
        self.assertIn("if (header_fields.length && !header_groups.length)", src)
        self.assertIn('{ key: "more", label: more.label, fields: more.fields }', src)
        shipment = (Path(__file__).resolve().parents[2] / "sales" / "doctype" / "sales_shipment" / "sales_shipment.js").read_text(encoding="utf-8")
        self.assertNotIn("shipment_prices_dialog", shipment)

    def test_all_documents_with_the_dialog_fields_are_covered(self):
        """A document that has any of the tab fields gets the tab, and the date and the time are a pair."""
        fields = declared_fields()
        with_tab = [m for m in documents() if fields & {df.fieldname for df in m.fields}]
        self.assertGreater(len(with_tab), 20)
        for meta in with_tab:
            names = {df.fieldname for df in meta.fields}
            self.assertTrue({"posting_date", "posting_time"} <= names, meta.name)

    def test_price_requisites_are_filled_when_organization_counterparty_or_contract_is_chosen(self):
        """Every document with a contract and price requisites refills them on a change of counterparty, contract or organization."""
        missing = []
        for meta in documents():
            names = {df.fieldname for df in meta.fields}
            if not ({"contract", "counterparty"} <= names and names & (PRICE_FIELDS - {"amount_includes_vat"})):
                continue
            if not any(registry.get_on_change(meta.name, f) for f in ("contract", "counterparty", "organization")):
                missing.append(meta.name)
        self.assertEqual(missing, [])

    def test_head_defaults_chain_for_every_document_without_own_rules(self):
        """Choosing the counterparty fills the contract, its currency and the rate on the date of the document."""
        from beeone_app.core.head_defaults import DOCUMENTS
        from beeone_app.tests.factories.company import make_currency, make_currency_rate
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories import make

        for doctype, kind in DOCUMENTS.items():
            organization = make("Organization").name
            counterparty = make_counterparty().name
            currency = make_currency().name
            make_currency_rate(currency=currency, rate=41.5, multiplicity=1)
            with patch("beeone_app.company.settings.is_enabled", return_value=True):  # commission trade contracts
                contract = make_counterparty_contract(
                    counterparty=counterparty, organization=organization, contract_kind=kind or "with_customer", settlement_currency=currency
                )
            doc = frappe.new_doc(doctype)
            doc.organization = organization
            doc.counterparty = counterparty
            doc.posting_date = frappe.utils.today()
            for handler in registry.get_on_change(doctype, "counterparty"):
                handler(doc)
            self.assertEqual(doc.contract, contract.name, doctype)
            if doc.meta.has_field("currency"):
                self.assertEqual(doc.currency, currency, doctype)
            if doc.meta.has_field("exchange_rate"):
                self.assertEqual(float(doc.exchange_rate), 41.5, doctype)
