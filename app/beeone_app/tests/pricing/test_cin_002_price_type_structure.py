# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-002: DocType Price Type.

Source of truth: docs/ціноутворення/види-цін.md (sections «Структура», «Поля»,
«Поведінка полів», «Перевірки при записі», «Права»).

Defect notice: tasks/ціноутворення/CIN-002-види-цін-структура.md asks for fields
price_calculation_method, includes_vat and deletion_mark, and omits code,
for_sale, for_purchase, is_dynamic, rounding_method, round_up, comment and the
write checks. The docs win (rule #249158; Team Lead decision in T-1070), so the
task fields are asserted ABSENT and the documented ones are asserted present.

Deferred (the DocTypes they depend on do not exist yet; no stubs are created):
- ban on changing currency / amount_includes_vat / is_dynamic when the register
  «Ціни номенклатури» has rows for the price type, and read-only form state;
- ban on clearing for_sale / for_purchase or setting disabled while the price
  type is the main one in the constants «Основний вид цін продажу/закупівлі»;
- server rejection of a price type without the needed for_sale/for_purchase flag
  in document fields and constants.
They belong to the tasks of the price register and the constants (KOM-010).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.pricing import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

MINUS = "−"  # docs use the real minus sign: «−100 %»


class TestCin002PriceTypeStructure(HiveFirmTestCase):
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "pricing" / "doctype" / "price_type" / "price_type.json"
        self.assertTrue(path.is_file(), f"DocType 'Price Type' JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_price_type", None)
        self.assertIsNotNone(fn, "make_price_type is missing in beeone_app.tests.factories.pricing")
        return fn

    def _currency(self) -> str:
        from beeone_app.tests.factories.company import make_currency

        return make_currency().name

    def _values(self, **overrides) -> dict:
        values = {
            "doctype": "Price Type",
            "title": f"Вид цін {make_tag()}",
            "currency": self._currency(),
        }
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _require_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", "Price Type"), "DocType 'Price Type' is not installed")

    # ---- structure -------------------------------------------------------

    def test_doctype_structure(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Price Type")
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertEqual(data.get("title_field"), "title")
        self.assertFalse(data.get("is_tree"), "docs: плоский список, без ієрархії")
        self.assertFalse(data.get("is_submittable"))
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("code", search)
        self.assertIn("title", search)

    def test_price_type_fields(self):
        fields = self._fields()
        expected = [
            "code", "title", "currency", "amount_includes_vat", "for_sale", "for_purchase",
            "is_dynamic", "base_price_type", "markup_percent", "rounding_method", "round_up",
            "comment", "disabled",
        ]
        for name in expected:
            self.assertIn(name, fields, f"Missing documented field {name}")
        for name in ("price_calculation_method", "includes_vat", "deletion_mark"):
            self.assertNotIn(name, fields, f"Field {name} comes from the defective task and is not in docs")

        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))

        self.assertEqual(fields["title"]["fieldtype"], "Data")
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertTrue(fields["title"].get("reqd"))

        self.assertEqual(fields["currency"]["fieldtype"], "Link")
        self.assertEqual(fields["currency"]["options"], "Currency")
        self.assertTrue(fields["currency"].get("reqd"))

        self.assertEqual(fields["base_price_type"]["fieldtype"], "Link")
        self.assertEqual(fields["base_price_type"]["options"], "Price Type")
        self.assertIn(fields["markup_percent"]["fieldtype"], ("Float", "Percent"))
        self.assertEqual(str(fields["markup_percent"].get("precision")), "2")

        self.assertEqual(fields["rounding_method"]["fieldtype"], "Select")
        self.assertEqual(
            [o for o in fields["rounding_method"]["options"].splitlines() if o],
            enums.ids("rounding_method"),
            "rounding_method options must come from the CIN-001 enumeration",
        )
        self.assertTrue(fields["rounding_method"].get("reqd"))
        self.assertEqual(fields["rounding_method"].get("default"), "step_0_01")

        for name in ("amount_includes_vat", "for_sale", "for_purchase", "is_dynamic", "round_up", "disabled"):
            self.assertEqual(fields[name]["fieldtype"], "Check", name)
        self.assertEqual(str(fields["amount_includes_vat"].get("default")), "1")
        self.assertEqual(str(fields["for_sale"].get("default")), "1")
        self.assertEqual(str(fields["for_purchase"].get("default", "0")), "0")
        self.assertEqual(str(fields["is_dynamic"].get("default", "0")), "0")
        self.assertEqual(str(fields["round_up"].get("default", "0")), "0")
        self.assertEqual(str(fields["disabled"].get("default", "0")), "0")
        self.assertEqual(fields["comment"]["fieldtype"], "Text")

    def test_controller_class(self):
        module = importlib.import_module("beeone_app.pricing.doctype.price_type.price_type")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.PriceType, HiveFirmCatalog))

    def test_desk_and_translations(self):
        from beeone_app.pricing.platform import DESK

        self.assertTrue(any("Price Type" in desk_names(values) for values in DESK.values()))
        self.assertIn("Discount Type", desk_names(v for values in DESK.values() for v in values), "existing entries must be kept")
        path = self._app_root() / "pricing" / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        for key in ("Price Type", "Discount Type", "Currency", "Dynamic", "Base Price Type", "Markup Percent",
                    "Rounding Method", "Round Up", "For Sale", "For Purchase", "Amount Includes VAT"):
            self.assertIn(key, translations, f"uk.csv lacks {key}")
        self.assertTrue(translations["Price Type"].strip())

    # ---- factory and defaults -------------------------------------------

    def test_factory_make_price_type(self):
        self._require_doctype()
        doc = self._factory()(title="Оптова (тест CIN-002)", currency=self._currency())
        self.assertEqual(doc.doctype, "Price Type")
        self.assertEqual(doc.title, "Оптова (тест CIN-002)")
        self.assertTrue(frappe.db.exists("Price Type", doc.name))
        second = self._factory()()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.title, second.title)
        self.assertTrue(second.currency)

    def test_defaults(self):
        self._require_doctype()
        doc = self._insert()
        self.assertEqual(doc.amount_includes_vat, 1)
        self.assertEqual(doc.for_sale, 1)
        self.assertEqual(doc.for_purchase, 0)
        self.assertEqual(doc.is_dynamic, 0)
        self.assertEqual(doc.round_up, 0)
        self.assertEqual(doc.disabled, 0)
        self.assertEqual(doc.rounding_method, "step_0_01")
        self.assertFalse(doc.base_price_type)
        self.assertEqual(float(doc.markup_percent or 0), 0.0)

    # ---- code ------------------------------------------------------------

    def test_code_is_automatic_unique_and_not_copied(self):
        self._require_doctype()
        first = self._insert()
        second = self._insert()
        for doc in (first, second):
            self.assertTrue(doc.code)
            self.assertLessEqual(len(doc.code), 9)
        self.assertNotEqual(first.code, second.code)

        # code given by the caller is ignored: the counter assigns the number
        forced = self._insert(code=first.code)
        self.assertNotEqual(forced.code, first.code)

        copied = frappe.copy_doc(first)
        copied.title = f"{first.title} (копія)"
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, first.code)
        self.assertEqual(copied.disabled, 0)
        self.assertEqual(copied.currency, first.currency)

        second.code = first.code
        with self.assertRaises((frappe.ValidationError, frappe.DuplicateEntryError)):
            second.save(ignore_permissions=True)

    # ---- title / currency ------------------------------------------------

    def test_title_required_and_unique_ignoring_case(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(title="")
        self.assertIn("Не заповнено поле „Найменування“", str(ctx.exception))

        title = f"Роздрібна {make_tag()}"
        self._insert(title=title)
        for clash in (title, title.upper(), title.lower()):
            with self.assertRaises(frappe.ValidationError) as ctx:
                self._insert(title=clash)
            self.assertIn(f"Вид цін „{clash}“ уже існує", str(ctx.exception))

    def test_currency_required(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(currency=None)
        self.assertIn("Не заповнено поле „Валюта“", str(ctx.exception))

    def test_currency_must_exist(self):
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            self._insert(currency=f"ZZ{make_tag()}")

    # ---- purpose flags ---------------------------------------------------

    def test_at_least_one_purpose_flag(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(for_sale=0, for_purchase=0)
        self.assertIn("Вкажіть призначення виду цін: для продажу, для закупівлі або обидва", str(ctx.exception))
        for sale, purchase in ((1, 0), (0, 1), (1, 1)):
            doc = self._insert(for_sale=sale, for_purchase=purchase)
            self.assertEqual((doc.for_sale, doc.for_purchase), (sale, purchase))
        doc.for_sale = 0
        doc.for_purchase = 0
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

    # ---- dynamic price type ---------------------------------------------

    def test_dynamic_requires_base_price_type(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(is_dynamic=1, markup_percent=10)
        self.assertIn("Для динамічного виду цін вкажіть базовий вид цін", str(ctx.exception))

        base = self._insert()
        dynamic = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=0)
        self.assertEqual(dynamic.base_price_type, base.name)
        self.assertEqual(float(dynamic.markup_percent), 0.0, "0 допускається")
        negative = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=-10.5)
        self.assertEqual(float(negative.markup_percent), -10.5)
        big = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=1000)
        self.assertEqual(float(big.markup_percent), 1000.0, "верхньої межі немає")

    def test_markup_must_be_above_minus_100(self):
        self._require_doctype()
        base = self._insert()
        ok = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=-99.99)
        self.assertEqual(float(ok.markup_percent), -99.99)
        for bad in (-100, -150):
            with self.subTest(markup=bad):
                with self.assertRaises(frappe.ValidationError) as ctx:
                    self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=bad)
                self.assertIn(f"Націнка має бути більшою за {MINUS}100 %", str(ctx.exception))

    def test_turning_dynamic_off_clears_base_and_markup(self):
        self._require_doctype()
        base = self._insert()
        doc = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=15)
        doc.is_dynamic = 0
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual(doc.is_dynamic, 0)
        self.assertFalse(doc.base_price_type)
        self.assertEqual(float(doc.markup_percent or 0), 0.0)

    def test_base_price_type_cycles(self):
        self._require_doctype()
        base = self._insert()
        dynamic = self._insert(is_dynamic=1, base_price_type=base.name, markup_percent=5)
        message = "Базовий вид цін створює циклічну залежність"

        dynamic.base_price_type = dynamic.name
        with self.assertRaises(frappe.ValidationError) as ctx:
            dynamic.save(ignore_permissions=True)
        self.assertIn(message, str(ctx.exception))

        # indirect cycle: base -> dynamic -> base
        base.is_dynamic = 1
        base.base_price_type = dynamic.name
        base.markup_percent = 1
        with self.assertRaises(frappe.ValidationError) as ctx:
            base.save(ignore_permissions=True)
        self.assertIn(message, str(ctx.exception))

    def test_dynamic_chain_depth_limit(self):
        self._require_doctype()
        previous = self._insert()
        # a dynamic type may itself be a base; chains of up to 5 dynamic types are valid
        for _level in range(5):
            previous = self._insert(is_dynamic=1, base_price_type=previous.name, markup_percent=1)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(is_dynamic=1, base_price_type=previous.name, markup_percent=1)
        self.assertIn("Занадто глибокий ланцюжок динамічних видів цін (максимум 5)", str(ctx.exception))

    def test_base_price_type_must_exist(self):
        self._require_doctype()
        with self.assertRaises(frappe.LinkValidationError):
            self._insert(is_dynamic=1, base_price_type=f"nonexistent-{make_tag()}", markup_percent=1)

    # ---- rounding --------------------------------------------------------

    def test_rounding_method_values(self):
        self._require_doctype()
        for value in enums.ids("rounding_method"):
            doc = self._insert(rounding_method=value, round_up=1)
            self.assertEqual(doc.rounding_method, value)
            self.assertEqual(doc.round_up, 1)
        with self.assertRaises(frappe.ValidationError):
            self._insert(rounding_method="step_0_02")
        with self.assertRaises(frappe.ValidationError):
            self._insert(rounding_method="")

    # ---- permissions: real actions under each role -----------------------

    def _perm_rows(self) -> dict:
        rows = {}
        for row in self._doctype_json().get("permissions", []):
            rows.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        return rows

    def test_permission_matrix_json(self):
        rows = self._perm_rows()
        for role in ("Керівник", "Менеджер з цін"):
            self.assertTrue(rows[role].get("create") and rows[role].get("write") and rows[role].get("read"), role)
        for role in ("Менеджер з продажу", "Закупівельник", "Комірник"):
            self.assertTrue(rows[role].get("read"), role)
            self.assertFalse(rows[role].get("create") or rows[role].get("write"), role)
        for role, row in rows.items():
            self.assertFalse(row.get("delete"), f"{role}: physical delete goes through the platform check")
        self.assertNotIn("Бухгалтер", rows, "«Інші» — немає прав")

    def test_role_actions_runtime(self):
        self._require_doctype()
        existing = self._insert()
        currency = existing.currency

        def new_doc():
            return frappe.get_doc({"doctype": "Price Type", "title": f"Роль {make_tag()}", "currency": currency})

        with self.as_user(["Керівник"]):
            created = new_doc().insert()
            self.assertTrue(created.name)
            created.comment = "керівник"
            created.save()
            created.disabled = 1
            created.save()
            created.reload()
            self.assertEqual(created.disabled, 1)

        with self.as_user(["Менеджер з цін"]):
            created = new_doc().insert()
            created.comment = "менеджер з цін"
            created.save()
            created.disabled = 1  # позначка на видалення — лише Керівник за таблицею прав
            with self.assertRaises(frappe.PermissionError):
                created.save()

        for role in ("Менеджер з продажу", "Закупівельник", "Комірник"):
            with self.as_user([role]):
                doc = frappe.get_doc("Price Type", existing.name)
                doc.check_permission("read")
                with self.assertRaises(frappe.PermissionError):
                    new_doc().insert()
                doc.comment = f"зміна {role}"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Бухгалтер"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Price Type", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                new_doc().insert()
