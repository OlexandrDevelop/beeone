# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestCin007DiscountTypeStructure(HiveFirmTestCase):
    """Тести для CIN-007: Види знижок і націнок — структура DocType Discount Type згідно з docs/ціноутворення/види-знижок.md."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "pricing"
            / "doctype"
            / "discount_type"
            / "discount_type.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Discount Type' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.pricing.doctype.discount_type.discount_type"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "DiscountType controller is not implemented yet in beeone_app.pricing.doctype.discount_type.discount_type"
            ) from e

        cls = getattr(mod, "DiscountType", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'DiscountType' not found in beeone_app.pricing.doctype.discount_type.discount_type"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("beeone_app.tests.factories.pricing")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "Factory 'make_discount_type' is not implemented yet in beeone_app.tests.factories.pricing"
            ) from e

        fn = getattr(mod, "make_discount_type", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_discount_type' not found in beeone_app.tests.factories.pricing"
            )
        return fn

    def test_discount_type_fields(self):
        """Discount Type містить поля code, title, nature, percent, comment, disabled."""
        data = self._require_doctype_json()

        self.assertEqual(
            data.get("name"), "Discount Type", "DocType name must be 'Discount Type'"
        )
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "pricing",
            "DocType module must be 'pricing'",
        )
        self.assertEqual(data.get("title_field"), "title")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        self.assertNotIn("discount_method", fields, "Surrogate field 'discount_method' must not exist")
        self.assertNotIn("value", fields, "Surrogate field 'value' must not exist; use 'percent'")
        self.assertNotIn("is_markup", fields, "Surrogate field 'is_markup' must not exist; use 'nature'")

        expected_fields = [
            "code",
            "title",
            "nature",
            "percent",
            "comment",
            "disabled",
        ]
        for fieldname in expected_fields:
            self.assertIn(fieldname, fields, f"Missing required field: {fieldname}")

        self.assertTrue(bool(fields["title"].get("reqd")))
        self.assertTrue(bool(fields["title"].get("unique")))
        self.assertTrue(bool(fields["nature"].get("reqd")))
        self.assertTrue(bool(fields["percent"].get("reqd")))

        opts = [o.strip() for o in str(fields["nature"].get("options", "")).splitlines() if o.strip()]
        self.assertIn("discount", opts)
        self.assertIn("markup", opts)

    def test_factory_make_discount(self):
        """Фабрика створює вид знижки з коректними полями title, nature, percent."""
        make_discount = self._require_factory()
        discount = make_discount(
            title="Оптова знижка 5 % (тест)",
            nature="discount",
            percent=5.0,
        )
        self.assertIsNotNone(discount)
        val = lambda name: getattr(discount, name, None) if not isinstance(discount, dict) else discount.get(name)
        self.assertEqual(val("title"), "Оптова знижка 5 % (тест)")
        self.assertEqual(val("nature"), "discount")
        self.assertEqual(float(val("percent")), 5.0)

    def test_title_search_desk_and_translations(self):
        """Preserve valid original coverage; expectations use source field names."""
        data = self._require_doctype_json()
        self.assertEqual(data['title_field'], 'title')
        self.assertIn('title', data['search_fields'])
        from beeone_app.pricing.platform import DESK
        self.assertTrue(any('Discount Type' in desk_names(values) for values in DESK.values()))
        path = self._get_app_root() / 'pricing/translations/uk.csv'
        with path.open() as stream:
            translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        for key in ['Discount Type', 'Title', 'Nature', 'Percent', 'Disabled']:
            self.assertIn(key, translations)
