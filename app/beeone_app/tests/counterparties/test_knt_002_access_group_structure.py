# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tests.base import HiveFirmTestCase


def make_counterparty_access_group(*args, **kwargs):
    try:
        from beeone_app.tests.factories.counterparties import (
            make_counterparty_access_group as factory,
        )
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError(
            "Factory make_counterparty_access_group is not implemented"
        ) from exc
    return factory(*args, **kwargs)


class TestKnt002AccessGroupStructure(HiveFirmTestCase):
    """Contract tests for the Counterparty Access Group catalog."""

    def _load_doctype(self):
        doctype_path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "doctype" / "counterparty_access_group"
            / "counterparty_access_group.json"
        )
        if not doctype_path.is_file():
            self.fail(f"Counterparty Access Group DocType JSON is missing: {doctype_path}")
        with doctype_path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def test_doctype_fields(self):
        meta = self._load_doctype()
        self.assertEqual(meta.get("name"), "Counterparty Access Group")
        self.assertEqual(meta.get("module"), "Counterparties")
        fields = {field.get("fieldname"): field for field in meta.get("fields", [])}
        self.assertEqual(fields["access_group_name"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["access_group_name"].get("length") or 0), 100)
        self.assertTrue(fields["access_group_name"].get("reqd"))
        self.assertEqual(fields["comment"].get("fieldtype"), "Text")
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")
        self.assertNotIn("code", fields)
        self.assertFalse(any(field.get("fieldtype") == "Table" for field in fields.values()))

    def test_base_class(self):
        module = importlib.import_module(
            "beeone_app.counterparties.doctype.counterparty_access_group.counterparty_access_group"
        )
        self.assertTrue(issubclass(module.CounterpartyAccessGroup, HiveFirmCatalog))

    def test_title_and_autoname(self):
        meta = self._load_doctype()
        self.assertEqual(meta.get("autoname"), "field:access_group_name")
        self.assertEqual(meta.get("title_field"), "access_group_name")
        group = make_counterparty_access_group(access_group_name="Київ")
        self.assertEqual(group.name, "Київ")
        self.assertEqual(group.get_title(), "Київ")

    def test_not_hierarchical(self):
        meta = self._load_doctype()
        fields = {field.get("fieldname") for field in meta.get("fields", [])}
        self.assertFalse(meta.get("is_tree"))
        self.assertNotIn("is_group", fields)
        self.assertNotIn("parent_counterparty_access_group", fields)

    def test_permissions_manager_read_only(self):
        group = make_counterparty_access_group()
        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission("Counterparty Access Group", "read"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc({
                    "doctype": "Counterparty Access Group",
                    "access_group_name": "Заборонена група",
                }).insert()

    def test_permissions_head_can_create_and_mark(self):
        with self.as_user(["Керівник"]):
            group = frappe.get_doc({
                "doctype": "Counterparty Access Group",
                "access_group_name": "Група керівника",
            }).insert()
            group.deletion_mark = 1
            group.save()
            self.assertEqual(group.deletion_mark, 1)

    def test_no_access_for_storekeeper(self):
        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission("Counterparty Access Group", "read"))

    def test_factory_makes_unique_groups(self):
        first = make_counterparty_access_group()
        second = make_counterparty_access_group()
        self.assertNotEqual(first.access_group_name, second.access_group_name)

    def test_desk_registered(self):
        platform = importlib.import_module("beeone_app.counterparties.platform")
        self.assertIn("Counterparty Access Group", desk_names(platform.DESK["sales"]))
