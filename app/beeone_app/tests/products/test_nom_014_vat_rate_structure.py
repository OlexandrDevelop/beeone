# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path
import unittest

import frappe
from beeone_app.tests.base import HiveFirmTestCase


class TestNom014VatRateStructure(HiveFirmTestCase):
    """Тести для NOM-014: Ставки ПДВ — структура: довідник VAT Rate згідно з docs/номенклатура/ставки-пдв.md."""

    module = "Products"

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "products"
            / "doctype"
            / "vat_rate"
            / "vat_rate.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'VAT Rate' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.products.doctype.vat_rate.vat_rate"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"VATRate controller module is missing: {exc}")

        cls = getattr(mod, "VATRate", getattr(mod, "VatRate", None))
        self.assertIsNotNone(
            cls,
            "Class VATRate not found in beeone_app.products.doctype.vat_rate.vat_rate",
        )
        return cls

    def _make_vat_rate(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.products import make_vat_rate
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_vat_rate is missing: {exc}")
        return make_vat_rate(*args, **kwargs)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            reader = csv.reader(stream)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def test_vat_rate_fields(self):
        """DocType VAT Rate має vat_code, vat_name, vat_kind, rate, disabled згідно з документацією."""
        data = self._doctype_json()

        self.assertEqual(data.get("name"), "VAT Rate", "DocType name must be 'VAT Rate'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "products",
            "DocType module must be 'Products'",
        )
        self.assertEqual(data.get("title_field"), "vat_name", "title_field must be 'vat_name'")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        self.assertNotIn("title", fields, "Surrogate field 'title' must not exist; use 'vat_name'")
        self.assertNotIn("is_vat_free", fields, "Field 'is_vat_free' must not exist; use 'vat_kind'")
        self.assertNotIn("not_subject_to_vat", fields, "Field 'not_subject_to_vat' must not exist; use 'vat_kind'")

        self.assertIn("vat_code", fields)
        self.assertIn("vat_name", fields)
        self.assertIn("vat_kind", fields)
        self.assertIn("rate", fields)
        self.assertIn("comment", fields)
        self.assertIn("disabled", fields)

        self.assertTrue(bool(fields["vat_name"].get("reqd")))
        self.assertTrue(bool(fields["vat_name"].get("unique")))
        self.assertTrue(bool(fields["vat_kind"].get("reqd")))
        self.assertEqual(fields["vat_kind"].get("fieldtype"), "Select")

        opts = [o.strip() for o in str(fields["vat_kind"].get("options", "")).splitlines() if o.strip()]
        self.assertIn("taxable", opts)
        self.assertIn("exempt", opts)
        self.assertIn("not_object", opts)

    def test_factory_make_vat_rate(self):
        """Фабрика створює коректну ставку ПДВ з полями vat_name, vat_kind, rate."""
        rate_doc = self._make_vat_rate(
            vat_code="25",
            # 20 % is the predefined vat_20 of the site, and a taxable rate is unique by its value
            vat_name="25 % (тест)",
            vat_kind="taxable",
            rate=25.0,
        )
        self.assertIsNotNone(rate_doc)
        val = lambda name: getattr(rate_doc, name, None) if not isinstance(rate_doc, dict) else rate_doc.get(name)
        self.assertEqual(val("vat_name"), "25 % (тест)")
        self.assertEqual(val("vat_kind"), "taxable")
        self.assertEqual(float(val("rate")), 25.0)

    def test_title_search_desk_and_translations(self):
        data = self._doctype_json()
        self.assertEqual(data['title_field'], 'vat_name')
        self.assertIn('vat_name', data['search_fields'])
        from beeone_app.products.platform import DESK
        self.assertTrue(any('VAT Rate' in desk_names(values) for values in DESK.values()))
        translations = self._load_uk_translations()
        for key in ['VAT Rate', 'VAT Code', 'VAT Name', 'VAT Kind', 'Rate', 'Disabled']:
            self.assertIn(key, translations)
