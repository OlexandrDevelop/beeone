# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-009: DocType Discount Card Type.

Source of truth: docs/ціноутворення/види-дисконтних-карток.md (sections «Структура», «Поля»,
«Табличні частини», «Поведінка полів», «Алгоритм відсотка накопичувальної картки»,
«Перевірки при записі», «Права») and ціноутворення/перерахування.md.

Defect notice: tasks/ціноутворення/CIN-009-види-дисконтних-карток-структура.md asks for fields
discount_type, is_accumulative, card_prefix and deletion_mark, and omits code, card_kind,
code_kind, fixed_percent, accumulation_period, comment, the child table «Шкала знижок» and the
write checks. The docs win (rule #249158), so the task fields are asserted ABSENT and the
documented ones are asserted present.

Deferred (the DocTypes they depend on do not exist yet; no stubs are created):
- ban on deleting a card type while Discount Cards of this type exist (CIN-010);
- ban on setting disabled while an Automatic Discount refers to the type (automatic discounts);
- the accumulated-sum algorithm over the register «Продажі» (step 3 of the algorithm);
- visibility of the constant `use_discount_cards`.
"""

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe
from beeone_app.pricing import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Discount Card Type"


class TestCin009DiscountCardTypeStructure(HiveFirmTestCase):
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _json_at(self, folder: str) -> dict:
        path = self._app_root() / "pricing" / "doctype" / folder / f"{folder}.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _doctype_json(self) -> dict:
        return self._json_at("discount_card_type")

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _child_json(self) -> dict:
        options = self._fields()["scale"]["options"]
        return self._json_at(frappe.scrub(options))

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_discount_card_type", None)
        self.assertIsNotNone(fn, "make_discount_card_type is missing in beeone_app.tests.factories.pricing")
        return fn

    def _require_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")

    def _values(self, **overrides) -> dict:
        values = {"doctype": DOCTYPE, "title": f"Вид картки {make_tag()}", "card_kind": "fixed", "fixed_percent": 5}
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _accumulative(self, scale=None, **overrides):
        if scale is None:
            scale = [(0, 3), (1000, 5), (5000, 7)]
        values = self._values(**{"card_kind": "accumulative", "accumulation_period": "all_time", **overrides})
        if "fixed_percent" not in overrides:
            values.pop("fixed_percent")
        doc = frappe.get_doc(values)
        for threshold, percent in scale:
            doc.append("scale", {"threshold_amount": threshold, "percent": percent})
        return doc

    # ---- structure -------------------------------------------------------

    def test_doctype_structure(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertEqual(data.get("title_field"), "title")
        self.assertFalse(data.get("is_tree"), "docs: ієрархії немає")
        self.assertFalse(data.get("is_submittable"))
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("code", search)
        self.assertIn("title", search)

    def test_card_type_fields(self):
        fields = self._fields()
        expected = [
            "code", "title", "card_kind", "code_kind", "fixed_percent", "accumulation_period",
            "scale", "comment", "disabled",
        ]
        for name in expected:
            self.assertIn(name, fields, f"Missing documented field {name}")
        for name in ("discount_type", "is_accumulative", "card_prefix", "deletion_mark"):
            self.assertNotIn(name, fields, f"Field {name} comes from the defective task and is not in docs")

        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))

        self.assertEqual(fields["title"]["fieldtype"], "Data")
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertTrue(fields["title"].get("reqd"))

        for name, enum in (("card_kind", "discount_card_kind"), ("code_kind", "card_code_kind"),
                           ("accumulation_period", "accumulation_period")):
            self.assertEqual(fields[name]["fieldtype"], "Select", name)
            self.assertEqual(
                [o for o in fields[name]["options"].splitlines() if o], enums.ids(enum),
                f"{name} options must come from the CIN-001 enumeration {enum}",
            )
        self.assertTrue(fields["card_kind"].get("reqd"))
        self.assertEqual(fields["card_kind"].get("default"), "fixed")
        self.assertTrue(fields["code_kind"].get("reqd"))
        self.assertEqual(fields["code_kind"].get("default"), "barcode")

        self.assertIn(fields["fixed_percent"]["fieldtype"], ("Float", "Percent"))
        self.assertEqual(str(fields["fixed_percent"].get("precision")), "2")
        self.assertIn("card_kind", str(fields["fixed_percent"].get("depends_on")))
        self.assertIn("card_kind", str(fields["accumulation_period"].get("depends_on")))
        self.assertEqual(fields["comment"]["fieldtype"], "Text")
        self.assertEqual(fields["disabled"]["fieldtype"], "Check")
        self.assertEqual(str(fields["disabled"].get("default", "0")), "0")

        self.assertEqual(fields["scale"]["fieldtype"], "Table")
        self.assertIn("card_kind", str(fields["scale"].get("depends_on")), "ТЧ видима лише для накопичувальної")

    def test_scale_child_table(self):
        child = self._child_json()
        self.assertTrue(child.get("istable"), "«Шкала знижок» — таблична частина")
        cols = {f["fieldname"]: f for f in child.get("fields", []) if f.get("fieldname")}
        for name in ("threshold_amount", "percent"):
            self.assertIn(name, cols)
            self.assertIn(cols[name]["fieldtype"], ("Currency", "Float", "Percent"), name)
            self.assertEqual(str(cols[name].get("precision")), "2", name)
            self.assertTrue(cols[name].get("reqd"), name)

    def test_controller_class(self):
        module = importlib.import_module("beeone_app.pricing.doctype.discount_card_type.discount_card_type")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.DiscountCardType, HiveFirmCatalog))

    def test_desk_and_translations(self):
        from beeone_app.pricing.platform import DESK

        flat = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, flat)
        for kept in ("Discount Type", "Price Type"):
            self.assertIn(kept, flat, "existing entries must be kept")

        from frappe.translate import get_all_translations

        translations = get_all_translations("uk")
        labels = {DOCTYPE, self._fields()["scale"]["options"]}
        for data in (self._doctype_json(), self._child_json()):
            labels.update(f["label"] for f in data["fields"] if f.get("label"))
        for label in sorted(labels):
            self.assertTrue(str(translations.get(label, "")).strip(), f"No uk translation for «{label}»")

    # ---- factory and defaults -------------------------------------------

    def test_factory_make_discount_card_type(self):
        self._require_doctype()
        doc = self._factory()(title="Золота (тест CIN-009)")
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertEqual(doc.title, "Золота (тест CIN-009)")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        second = self._factory()()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.title, second.title)
        self.assertEqual(second.card_kind, "fixed")
        self.assertGreater(float(second.fixed_percent), 0, "default factory type must pass the write checks")

    def test_defaults(self):
        self._require_doctype()
        meta = frappe.get_meta(DOCTYPE)
        new = frappe.new_doc(DOCTYPE)
        self.assertEqual(new.card_kind, "fixed")
        self.assertEqual(new.code_kind, "barcode")
        self.assertEqual(new.disabled, 0)
        self.assertEqual(float(new.fixed_percent or 0), 0.0)
        self.assertTrue(meta.get_field("scale"))
        doc = self._insert()
        self.assertEqual((doc.card_kind, doc.code_kind, doc.disabled), ("fixed", "barcode", 0))
        self.assertFalse(doc.accumulation_period)
        self.assertEqual(len(doc.scale), 0)

    # ---- code ------------------------------------------------------------

    def test_code_is_automatic_unique_and_not_copied(self):
        self._require_doctype()
        first = self._insert()
        second = self._insert()
        for doc in (first, second):
            self.assertTrue(doc.code)
            self.assertLessEqual(len(doc.code), 9)
        self.assertNotEqual(first.code, second.code)

        forced = self._insert(code=first.code)
        self.assertNotEqual(forced.code, first.code, "code given by the caller is ignored")

        copied = frappe.copy_doc(first)
        copied.title = f"{first.title} (копія)"
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, first.code)
        self.assertEqual(copied.fixed_percent, first.fixed_percent)
        self.assertEqual(copied.disabled, 0)

        second.code = first.code
        with self.assertRaises((frappe.ValidationError, frappe.DuplicateEntryError)):
            second.save(ignore_permissions=True)

    # ---- title -----------------------------------------------------------

    def test_title_required_and_unique(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(title="")
        self.assertIn("Не заповнено поле „Найменування“", str(ctx.exception))

        title = f"Срібна {make_tag()}"
        self._insert(title=title)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(title=title)
        self.assertIn(f"Вид дисконтної картки „{title}“ уже існує", str(ctx.exception))

    # ---- enumerations ----------------------------------------------------

    def test_enumeration_values(self):
        self._require_doctype()
        for bad in ({"card_kind": "other"}, {"card_kind": ""}, {"code_kind": "qr"}, {"code_kind": ""}):
            with self.subTest(bad=bad):
                with self.assertRaises(frappe.ValidationError):
                    self._insert(**bad)
        for value in enums.ids("card_code_kind"):
            self.assertEqual(self._insert(code_kind=value).code_kind, value)

    # ---- fixed card ------------------------------------------------------

    def test_fixed_percent_range(self):
        self._require_doctype()
        for good in (0.01, 50, 100):
            self.assertEqual(float(self._insert(fixed_percent=good).fixed_percent), float(good))
        for bad in (0, -1, 100.01, 150):
            with self.subTest(percent=bad):
                with self.assertRaises(frappe.ValidationError) as ctx:
                    self._insert(fixed_percent=bad)
                self.assertIn("Вкажіть відсоток знижки від 0,01 до 100", str(ctx.exception))

    def test_fixed_clears_scale_and_period(self):
        self._require_doctype()
        doc = self._insert(accumulation_period="year")
        self.assertFalse(doc.accumulation_period)
        doc = frappe.get_doc(self._values(fixed_percent=5))
        doc.append("scale", {"threshold_amount": 0, "percent": 1})
        doc.insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual(len(doc.scale), 0, "для фіксованої шкала очищується")

    # ---- accumulative card -----------------------------------------------

    def test_accumulative_valid_scale_is_saved_sorted_and_numbered(self):
        self._require_doctype()
        doc = self._accumulative(scale=[(5000, 7), (0, 3), (1000, 5)]).insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual([float(r.threshold_amount) for r in doc.scale], [0.0, 1000.0, 5000.0])
        self.assertEqual([float(r.percent) for r in doc.scale], [3.0, 5.0, 7.0])
        self.assertEqual([r.idx for r in doc.scale], [1, 2, 3])
        self.assertEqual(doc.accumulation_period, "all_time")

    def test_accumulative_resets_fixed_percent(self):
        self._require_doctype()
        doc = self._accumulative(fixed_percent=9).insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual(float(doc.fixed_percent or 0), 0.0)

    def test_accumulation_periods(self):
        self._require_doctype()
        for value in enums.ids("accumulation_period"):
            doc = self._accumulative(accumulation_period=value).insert(ignore_permissions=True)
            self.assertEqual(doc.accumulation_period, value)
        with self.assertRaises(frappe.ValidationError):
            self._accumulative(accumulation_period="decade").insert(ignore_permissions=True)

    def test_accumulative_requires_period(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._accumulative(accumulation_period=None).insert(ignore_permissions=True)
        self.assertIn("Вкажіть період накопичення", str(ctx.exception))

    def test_accumulative_requires_scale_rows(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._accumulative(scale=[]).insert(ignore_permissions=True)

    def test_scale_must_start_with_zero(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._accumulative(scale=[(100, 3), (1000, 5)]).insert(ignore_permissions=True)
        self.assertIn("Шкала повинна починатися з порогу 0", str(ctx.exception))

    def test_scale_thresholds_unique(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._accumulative(scale=[(0, 3), (1000, 5), (1000, 6)]).insert(ignore_permissions=True)
        self.assertIn("повторюється", str(ctx.exception))
        self.assertIn("Поріг", str(ctx.exception))

    def test_scale_threshold_not_negative(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._accumulative(scale=[(-10, 1), (0, 3)]).insert(ignore_permissions=True)

    def test_scale_percent_range(self):
        self._require_doctype()
        for bad in (-1, 100.01):
            with self.subTest(percent=bad):
                with self.assertRaises(frappe.ValidationError):
                    self._accumulative(scale=[(0, bad)]).insert(ignore_permissions=True)
        ok = self._accumulative(scale=[(0, 0), (10, 100)]).insert(ignore_permissions=True)
        self.assertEqual(len(ok.scale), 2)

    def test_scale_percent_not_decreasing(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._accumulative(scale=[(0, 5), (1000, 3)]).insert(ignore_permissions=True)
        self.assertIn("менший, ніж для попереднього", str(ctx.exception))
        equal = self._accumulative(scale=[(0, 5), (1000, 5)]).insert(ignore_permissions=True)
        self.assertEqual(len(equal.scale), 2, "рівний відсоток допускається (не спадає)")

    def test_switching_kind_on_existing_card(self):
        self._require_doctype()
        doc = self._accumulative(accumulation_period="month").insert(ignore_permissions=True)
        doc.card_kind = "fixed"
        doc.fixed_percent = 4
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual(len(doc.scale), 0)
        self.assertFalse(doc.accumulation_period)
        self.assertEqual(float(doc.fixed_percent), 4.0)

        doc.card_kind = "accumulative"
        doc.accumulation_period = "year"
        doc.append("scale", {"threshold_amount": 0, "percent": 2})
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual(float(doc.fixed_percent or 0), 0.0)
        self.assertEqual(len(doc.scale), 1)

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
        self.assertTrue(rows["Менеджер з продажу"].get("read"))
        self.assertFalse(rows["Менеджер з продажу"].get("create") or rows["Менеджер з продажу"].get("write"))
        for role, row in rows.items():
            self.assertFalse(row.get("delete"), f"{role}: physical delete goes through the platform check")

    def test_role_actions_runtime(self):
        self._require_doctype()
        existing = self._insert()

        def new_doc():
            return frappe.get_doc(self._values(title=f"Роль {make_tag()}"))

        for role in ("Керівник", "Менеджер з цін"):
            with self.as_user([role]):
                created = new_doc().insert()
                self.assertTrue(created.name)
                created.comment = role
                created.save()
                created.reload()
                self.assertEqual(created.comment, role)
                created.disabled = 1  # позначка на видалення — лише «Адміністратор»
                with self.assertRaises(frappe.PermissionError):
                    created.save()

        with self.as_user(["Адміністратор"]):
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.disabled = 1
            doc.save()
            doc.reload()
            self.assertEqual(doc.disabled, 1)

        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                new_doc().insert()
            doc.comment = "зміна менеджера з продажу"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
