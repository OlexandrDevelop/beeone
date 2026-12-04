# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path

import frappe

from beeone_app.counterparties import enums
from beeone_app.tests.base import HiveFirmTestCase, desk_names

DOCTYPE = "Counterparty Segment"
CONDITION = "Counterparty Segment Condition"
MEMBER = "Counterparty Segment Member"


def _factory(name, *args, **kwargs):
    try:
        module = importlib.import_module("beeone_app.tests.factories.counterparties")
        factory = getattr(module, name)
    except (ImportError, AttributeError):
        raise AssertionError(f"Factory {name} is not implemented") from None
    return factory(*args, **kwargs)


def make_counterparty_segment(*args, **kwargs):
    return _factory("make_counterparty_segment", *args, **kwargs)


def make_segment_condition(*args, **kwargs):
    return _factory("make_segment_condition", *args, **kwargs)


class TestKnt040SegmentStructure(HiveFirmTestCase):
    """Contract tests for Counterparty Segment and its child tables (KNT-040)."""

    def _load(self, folder, name):
        path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "doctype" / folder / f"{folder}.json"
        )
        if not path.is_file():
            self.fail(f"{name} DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, folder="counterparty_segment", name=DOCTYPE):
        meta = self._load(folder, name)
        return meta, {f.get("fieldname"): f for f in meta.get("fields", [])}

    def _options(self, field):
        return [o for o in (field.get("options") or "").split("\n") if o]

    def _permissions(self, role):
        return [p for p in self._load("counterparty_segment", DOCTYPE).get("permissions", [])
                if p.get("role") == role]

    # ---- structure -------------------------------------------------------

    def test_doctype_fields(self):
        meta, fields = self._fields()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(meta.get("module"), "Counterparties")
        expected = {
            "segment_name": "Data",
            "description": "Text",
            "segment_kind": "Select",
            "combine_mode": "Select",
            "author": "Link",
            "last_refresh": "Datetime",
            "members_count": "Int",
            "deletion_mark": "Check",
            "conditions": "Table",
            "members": "Table",
        }
        for name, fieldtype in expected.items():
            self.assertIn(name, fields, name)
            self.assertEqual(fields[name].get("fieldtype"), fieldtype, name)
        self.assertEqual(int(fields["segment_name"].get("length") or 0), 100)
        self.assertEqual(int(fields["members_count"].get("length") or 0), 7)
        self.assertEqual(fields["author"].get("options"), "User")
        self.assertEqual(fields["conditions"].get("options"), CONDITION)
        self.assertEqual(fields["members"].get("options"), MEMBER)
        for name in ("segment_name", "segment_kind", "author"):
            self.assertTrue(fields[name].get("reqd"), name)
        for name in ("description", "last_refresh", "members_count", "deletion_mark"):
            self.assertFalse(fields[name].get("reqd"), name)

    def test_base_class_title_and_flat(self):
        meta, fields = self._fields()
        module = importlib.import_module(
            "beeone_app.counterparties.doctype.counterparty_segment.counterparty_segment"
        )
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.CounterpartySegment, HiveFirmCatalog))
        self.assertEqual(meta.get("title_field"), "segment_name")
        self.assertEqual(meta.get("autoname"), "field:segment_name")
        self.assertFalse(meta.get("is_tree"))
        self.assertNotIn("is_group", fields)
        self.assertNotIn("code", fields)
        rows = frappe.get_all(
            "Catalog",
            filters={"catalog_doctype": DOCTYPE},
            fields=["has_groups", "has_owner_hierarchy"],
        )
        self.assertEqual(len(rows), 1, "Catalog record for Counterparty Segment is missing")
        self.assertFalse(rows[0].has_groups)
        self.assertFalse(rows[0].has_owner_hierarchy)

    def test_condition_child_fields(self):
        meta, fields = self._fields("counterparty_segment_condition", CONDITION)
        self.assertEqual(meta.get("name"), CONDITION)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(fields["idx"].get("fieldtype"), "Int")
        self.assertEqual(int(fields["idx"].get("length") or 0), 5)
        self.assertTrue(fields["idx"].get("read_only"))
        self.assertEqual(fields["condition_field"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["condition_field"].get("length") or 0), 50)
        self.assertTrue(fields["condition_field"].get("reqd"))
        self.assertEqual(fields["comparison"].get("fieldtype"), "Select")
        self.assertTrue(fields["comparison"].get("reqd"))
        options = self._options(fields["comparison"])
        self.assertEqual(len(options), 9)
        self.assertEqual(set(options), set(enums.ids("segment_comparison")))
        self.assertEqual(fields["value"].get("fieldtype"), "Text")
        self.assertFalse(fields["value"].get("reqd"))

    def test_member_child_fields(self):
        meta, fields = self._fields("counterparty_segment_member", MEMBER)
        self.assertEqual(meta.get("name"), MEMBER)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(fields["idx"].get("fieldtype"), "Int")
        self.assertEqual(int(fields["idx"].get("length") or 0), 5)
        self.assertTrue(fields["idx"].get("read_only"))
        self.assertEqual(fields["counterparty"].get("fieldtype"), "Link")
        self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        self.assertTrue(fields["counterparty"].get("reqd"))
        self.assertEqual(fields["added_on"].get("fieldtype"), "Datetime")
        self.assertTrue(fields["added_on"].get("reqd"))
        self.assertTrue(fields["added_on"].get("read_only"))

    def test_selects_use_enums(self):
        _, fields = self._fields()
        kind = self._options(fields["segment_kind"])
        self.assertEqual(len(kind), 2)
        self.assertEqual(set(kind), set(enums.ids("segment_kind")))
        mode = self._options(fields["combine_mode"])
        self.assertEqual(len(mode), 2)
        self.assertEqual(set(mode), set(enums.ids("segment_combine_mode")))
        # mandatory only for dynamic segments: never unconditionally required
        self.assertFalse(fields["combine_mode"].get("reqd"))

    def test_author_read_only(self):
        _, fields = self._fields()
        for name in ("author", "last_refresh", "members_count"):
            self.assertTrue(fields[name].get("read_only"), name)
        for name in ("segment_name", "description", "segment_kind", "combine_mode"):
            self.assertFalse(fields[name].get("read_only"), name)

    def test_permissions_matrix(self):
        def flags(role):
            rows = [p for p in self._permissions(role) if not int(p.get("permlevel") or 0)]
            return {k: any(p.get(k) for p in rows) for k in ("read", "create", "write", "delete")}

        got = flags("Менеджер з продажу")
        self.assertTrue(got["read"] and got["create"] and got["write"])
        self.assertFalse(got["delete"])
        for role in ("Керівник", "Адміністратор"):
            got = flags(role)
            self.assertTrue(all(got.values()), role)
        for role in ("Комірник", "Касир", "Закупівельник", "Технолог"):
            self.assertFalse(self._permissions(role), role)

    # ---- behaviour -------------------------------------------------------

    def _values(self, **overrides):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Counterparty Segment is missing")
        values = {
            "doctype": DOCTYPE,
            "segment_name": f"Сегмент {frappe.generate_hash(length=8)}",
            "segment_kind": "dynamic",
            "combine_mode": "all",
            "conditions": [{"condition_field": "is_customer", "comparison": "eq", "value": "1"}],
        }
        values.update(overrides)
        return values

    def test_autoname_and_title(self):
        name = "Київські покупці"
        values = self._values(segment_name=name)
        frappe.db.delete(DOCTYPE, {"name": name})
        doc = frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertEqual(doc.name, name)
        self.assertEqual(frappe.get_meta(DOCTYPE).get_title_field(), "segment_name")

    def test_manager_can_create(self):
        values = self._values()
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc))
            self.assertTrue(frappe.has_permission(DOCTYPE, "write", doc=doc))
            self.assertEqual(doc.author, frappe.session.user)
            self.assertEqual(len(doc.conditions), 1)

    def test_manager_cannot_delete(self):
        segment = make_counterparty_segment()
        with self.as_user(["Менеджер з продажу"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete", doc=segment))

    def test_head_full_access(self):
        segment = make_counterparty_segment()
        with self.as_user(["Керівник"]):
            for ptype in ("read", "write", "create", "delete"):
                self.assertTrue(frappe.has_permission(DOCTYPE, ptype, doc=segment), ptype)

    def test_storekeeper_no_access(self):
        segment = make_counterparty_segment()
        values = self._values()
        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=segment))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_list(DOCTYPE)
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values).insert()

    def test_cashier_no_access(self):
        segment = make_counterparty_segment()
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=segment))

    def test_factory_dynamic(self):
        segment = make_counterparty_segment()
        self.assertTrue(frappe.db.exists(DOCTYPE, segment.name))
        self.assertEqual(segment.segment_kind, "dynamic")
        self.assertEqual(len(segment.conditions), 1)
        row = segment.conditions[0]
        self.assertEqual(row.condition_field, "is_customer")
        self.assertEqual(row.comparison, "eq")
        self.assertEqual(str(row.value), "1")
        self.assertTrue(segment.author)
        other = make_counterparty_segment()
        self.assertNotEqual(segment.segment_name, other.segment_name)

    def test_factory_overrides(self):
        segment = make_counterparty_segment(segment_name="Сегмент перевизначення", description="опис")
        self.assertEqual(segment.name, "Сегмент перевизначення")
        self.assertEqual(segment.description, "опис")

    def test_segment_condition_factory(self):
        # the value is serialized by the type of the field (docs/контрагенти/сегменти-контрагентів.md, «Значення»)
        row = make_segment_condition("city", "contains", '"Київ"')
        self.assertEqual(row["condition_field"], "city")
        self.assertEqual(row["comparison"], "contains")
        self.assertEqual(row["value"], '"Київ"')
        segment = make_counterparty_segment(conditions=[row])
        self.assertEqual(len(segment.conditions), 1)
        self.assertEqual(segment.conditions[0].condition_field, "city")

    def test_desk(self):
        platform = importlib.import_module("beeone_app.counterparties.platform")
        for section in ("crm", "sales"):
            self.assertIn(DOCTYPE, desk_names(platform.DESK[section]), section)
