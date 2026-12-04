# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-010: DocType Discount Card.

Source of truth: docs/ціноутворення/дисконтні-картки.md (sections «Структура», «Поля»,
«Поведінка полів», «Перевірки при записі», «Права») and контрагенти/контрагенти.md.

Defect notice: tasks/ціноутворення/CIN-010-дисконтні-картки-структура.md asks for fields
card_number, counterparty, status and deletion_mark, and omits code, title, card_code,
owner_counterparty, valid_until, current_percent, purchase_total, comment, disabled and the write
checks. The docs win (rule #249158), so the task fields are asserted ABSENT and the documented
ones are asserted present.

Deferred (the DocTypes/registers they depend on do not exist yet; no stubs are created):
- purchase_total value from the register «Продажі» (only its read-only/hidden-for-new metadata is checked);
- card_code read-only after the first use in a posted document;
- ban on deleting/marking a card that is in posted documents;
- hiding a disabled card from selection and scanning («Картка заблокована»);
- the «Термін дії картки закінчився» warning in sales documents;
- visibility of the constant `use_discount_cards`; RLS by counterparty access groups.
"""

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe
from frappe.utils import nowdate
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Discount Card"


class TestCin010DiscountCardStructure(HiveFirmTestCase):
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "pricing" / "doctype" / "discount_card" / "discount_card.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_discount_card", None)
        self.assertIsNotNone(fn, "make_discount_card is missing in beeone_app.tests.factories.pricing")
        return fn

    def _require_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")

    def _card_type(self, **values):
        from beeone_app.tests.factories.pricing import make_discount_card_type

        return make_discount_card_type(**values)

    def _values(self, card_type=None, **overrides) -> dict:
        card_type = card_type or self._card_type().name
        code = overrides.get("card_code", f"CARD{make_tag(8)}")
        values = {"doctype": DOCTYPE, "title": f"Картка {make_tag()}", "card_type": card_type, "card_code": code,
                  "issue_date": nowdate()}
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _throws(self, message: str, **overrides):
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(**overrides)
        self.assertIn(message, str(ctx.exception))

    # ---- structure -------------------------------------------------------

    def test_doctype_structure(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertEqual(data.get("title_field"), "title")
        self.assertFalse(data.get("is_tree"), "docs: ієрархії немає")
        self.assertFalse(data.get("is_submittable"))
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        for name in ("code", "card_code", "title"):
            self.assertIn(name, search)

    def test_discount_card_fields(self):
        fields = self._fields()
        expected = ["code", "title", "card_type", "card_code", "owner_counterparty", "issue_date", "valid_until",
                    "current_percent", "purchase_total", "comment", "disabled"]
        for name in expected:
            self.assertIn(name, fields, f"Missing documented field {name}")
        for name in ("card_number", "counterparty", "status", "deletion_mark"):
            self.assertNotIn(name, fields, f"Field {name} comes from the defective task and is not in docs")

        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))
        self.assertTrue(fields["code"].get("no_copy"))

        self.assertEqual(fields["title"]["fieldtype"], "Data")
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertTrue(fields["title"].get("reqd"))

        self.assertEqual(fields["card_type"]["fieldtype"], "Link")
        self.assertEqual(fields["card_type"]["options"], "Discount Card Type")
        self.assertTrue(fields["card_type"].get("reqd"))

        self.assertEqual(fields["card_code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["card_code"]["length"]), 50)
        self.assertTrue(fields["card_code"].get("reqd"))
        self.assertTrue(fields["card_code"].get("unique"))
        self.assertTrue(fields["card_code"].get("no_copy"), "docs: при копіюванні код картки порожній")

        self.assertEqual(fields["owner_counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["owner_counterparty"]["options"], "Counterparty")
        self.assertFalse(fields["owner_counterparty"].get("reqd"))

        self.assertEqual(fields["issue_date"]["fieldtype"], "Date")
        self.assertTrue(fields["issue_date"].get("reqd"))
        self.assertEqual(fields["valid_until"]["fieldtype"], "Date")
        self.assertFalse(fields["valid_until"].get("reqd"))

        for name in ("current_percent", "purchase_total"):
            self.assertIn(fields[name]["fieldtype"], ("Float", "Percent", "Currency"), name)
            self.assertEqual(str(fields[name].get("precision")), "2", name)
            self.assertTrue(fields[name].get("read_only"), f"{name}: розрахункове, лише для читання")
            self.assertFalse(fields[name].get("reqd"), name)
        self.assertIn("islocal", str(fields["purchase_total"].get("depends_on")).lower(),
                      "docs: сума покупок приховане для нового елемента")

        self.assertEqual(fields["comment"]["fieldtype"], "Text")
        self.assertEqual(fields["disabled"]["fieldtype"], "Check")
        self.assertEqual(str(fields["disabled"].get("default", "0")), "0")

    def test_no_child_tables(self):
        for field in self._doctype_json().get("fields", []):
            self.assertNotIn(field["fieldtype"], ("Table", "Table MultiSelect"), "docs: табличних частин немає")

    def test_controller_class(self):
        module = importlib.import_module("beeone_app.pricing.doctype.discount_card.discount_card")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.DiscountCard, HiveFirmCatalog))

    def test_desk_and_translations(self):
        from beeone_app.pricing.platform import DESK

        flat = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, flat)
        for kept in ("Discount Type", "Price Type", "Discount Card Type"):
            self.assertIn(kept, flat, "existing entries must be kept")

        from frappe.translate import get_all_translations

        translations = get_all_translations("uk")
        labels = {DOCTYPE} | {f["label"] for f in self._doctype_json()["fields"] if f.get("label")}
        for label in sorted(labels):
            self.assertTrue(str(translations.get(label, "")).strip(), f"No uk translation for «{label}»")

    # ---- factory and defaults -------------------------------------------

    def test_factory_make_card(self):
        self._require_doctype()
        owner = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": f"Власник {make_tag()}",
                                "is_group": 0, "counterparty_kind": "legal_entity", "is_customer": 1}
                               ).insert(ignore_permissions=True)
        doc = self._factory()(owner_counterparty=owner.name, title="Тест CIN-010")
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertEqual(doc.title, "Тест CIN-010")
        self.assertEqual(doc.owner_counterparty, owner.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        second = self._factory()()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.card_code, second.card_code)
        self.assertTrue(frappe.db.exists("Discount Card Type", second.card_type))
        self.assertFalse(second.owner_counterparty, "картка без власника («на пред'явника») допускається")

    def test_defaults(self):
        self._require_doctype()
        new = frappe.new_doc(DOCTYPE)
        self.assertEqual(str(new.issue_date)[:10], nowdate())
        self.assertEqual(new.disabled, 0)
        doc = self._insert()
        self.assertEqual(doc.disabled, 0)
        self.assertFalse(doc.valid_until)
        self.assertFalse(doc.owner_counterparty)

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

        second.code = first.code
        with self.assertRaises((frappe.ValidationError, frappe.DuplicateEntryError)):
            second.save(ignore_permissions=True)

    def test_copy(self):
        self._require_doctype()
        owner = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": f"Власник {make_tag()}",
                                "is_group": 0, "counterparty_kind": "legal_entity", "is_customer": 1}
                               ).insert(ignore_permissions=True)
        original = self._insert(owner_counterparty=owner.name, comment="коментар", valid_until="2099-01-01")
        copied = frappe.copy_doc(original)
        self.assertEqual(copied.card_type, original.card_type)
        self.assertEqual(copied.owner_counterparty, owner.name)
        self.assertEqual(copied.comment, "коментар")
        self.assertEqual(copied.disabled, 0)
        copied.code = None
        copied.card_code = None
        copied.title = f"{original.title} (копія)"
        with self.assertRaises(frappe.ValidationError) as ctx:
            copied.insert(ignore_permissions=True)
        self.assertIn("Не заповнено поле „Код картки“", str(ctx.exception))
        copied.card_code = f"CARD{make_tag(8)}"
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, original.code)

    # ---- title, card type, card code -------------------------------------

    def test_title_required(self):
        self._require_doctype()
        self._throws("Не заповнено поле „Найменування“", title="")

    def test_card_type_required_and_must_exist(self):
        self._require_doctype()
        values = self._values()
        values["card_type"] = None
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertIn("Не заповнено поле „Вид картки“", str(ctx.exception))
        with self.assertRaises(frappe.ValidationError):
            self._insert(card_type="Немає такого виду")

    def test_card_code_required(self):
        self._require_doctype()
        self._throws("Не заповнено поле „Код картки“", card_code="")

    def test_card_code_unique(self):
        self._require_doctype()
        first = self._insert()
        self._throws(f"Картка з кодом „{first.card_code}“ уже існує", card_code=first.card_code)

    def test_barcode_format(self):
        self._require_doctype()
        barcode = self._card_type(code_kind="barcode")
        for good in ("12345678", "AB12cd34", "A" * 50):
            self.assertEqual(self._insert(card_type=barcode.name, card_code=good).card_code, good)
        for bad in ("1234567", "A" * 51, "1234-5678", "1234 5678", "12345678!"):
            with self.subTest(code=bad):
                self._throws("Штрихкод картки має невірний формат", card_type=barcode.name, card_code=bad)

    def test_magnetic_code_has_no_barcode_format_check(self):
        self._require_doctype()
        magnetic = self._card_type(code_kind="magnetic")
        self.assertEqual(self._insert(card_type=magnetic.name, card_code="%B12;3").card_code, "%B12;3")

    def test_change_of_type_rechecks_code_format(self):
        self._require_doctype()
        magnetic = self._card_type(code_kind="magnetic")
        barcode = self._card_type(code_kind="barcode")
        doc = self._insert(card_type=magnetic.name, card_code="%B1")
        doc.card_type = barcode.name
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.save(ignore_permissions=True)
        self.assertIn("Штрихкод картки має невірний формат", str(ctx.exception))

    # ---- owner -----------------------------------------------------------

    def test_owner_optional_and_must_exist(self):
        self._require_doctype()
        owner = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": f"Власник {make_tag()}",
                                "is_group": 0, "counterparty_kind": "legal_entity", "is_customer": 1}
                               ).insert(ignore_permissions=True)
        self.assertEqual(self._insert(owner_counterparty=owner.name).owner_counterparty, owner.name)
        self.assertFalse(self._insert().owner_counterparty)
        with self.assertRaises(frappe.ValidationError):
            self._insert(owner_counterparty="Немає такого контрагента")

    # ---- dates -----------------------------------------------------------

    def test_issue_date_required(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._insert(issue_date=None)

    def test_issue_date_not_after_valid_until(self):
        self._require_doctype()
        self._throws("Дата видачі пізніша за дату закінчення дії", issue_date="2026-05-02", valid_until="2026-05-01")
        same = self._insert(issue_date="2026-05-01", valid_until="2026-05-01")
        self.assertEqual(str(same.valid_until), "2026-05-01")
        self.assertTrue(self._insert(issue_date="2026-05-01", valid_until=None).name)

    def test_expired_card_is_still_saved(self):
        self._require_doctype()
        doc = self._insert(issue_date="2020-01-01", valid_until="2020-12-31")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name), "лише попередження, запис не блокується")

    # ---- calculated fields -----------------------------------------------

    def test_current_percent_fixed(self):
        self._require_doctype()
        fixed = self._card_type(card_kind="fixed", fixed_percent=7.5)
        doc = self._insert(card_type=fixed.name, current_percent=99)
        self.assertEqual(float(doc.current_percent), 7.5, "користувач не змінює відсоток")
        self.assertEqual(float(doc.purchase_total or 0), 0.0, "немає продажів за карткою")

    def test_current_percent_accumulative_is_first_scale_row(self):
        self._require_doctype()
        acc = frappe.get_doc({"doctype": "Discount Card Type", "title": f"Накопичувальна {make_tag()}",
                              "card_kind": "accumulative", "accumulation_period": "all_time",
                              "scale": [{"threshold_amount": 1000, "percent": 5}, {"threshold_amount": 0, "percent": 3}]}
                             ).insert(ignore_permissions=True)
        doc = self._insert(card_type=acc.name)
        self.assertEqual(float(doc.current_percent), 3.0)

    def test_change_of_type_recalculates_percent(self):
        self._require_doctype()
        doc = self._insert(card_type=self._card_type(fixed_percent=4).name)
        self.assertEqual(float(doc.current_percent), 4.0)
        doc.card_type = self._card_type(fixed_percent=9).name
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual(float(doc.current_percent), 9.0)

    def test_owner_change_keeps_calculated_fields(self):
        self._require_doctype()
        doc = self._insert()
        before = (float(doc.current_percent), float(doc.purchase_total or 0))
        owner = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": f"Власник {make_tag()}",
                                "is_group": 0, "counterparty_kind": "legal_entity", "is_customer": 1}
                               ).insert(ignore_permissions=True)
        doc.owner_counterparty = owner.name
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual((float(doc.current_percent), float(doc.purchase_total or 0)), before)

    # ---- permissions: real actions under each role -----------------------

    def _perm_rows(self) -> dict:
        rows = {}
        for row in self._doctype_json().get("permissions", []):
            rows.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        return rows

    def test_permission_matrix_json(self):
        rows = self._perm_rows()
        for role in ("Керівник", "Менеджер з продажу"):
            self.assertTrue(rows[role].get("create") and rows[role].get("write") and rows[role].get("read"), role)
        self.assertTrue(rows["Касир"].get("read"))
        self.assertFalse(rows["Касир"].get("create") or rows["Касир"].get("write"))
        self.assertTrue(rows["Адміністратор"].get("read") and rows["Адміністратор"].get("write"))
        for role, row in rows.items():
            self.assertFalse(row.get("delete"), f"{role}: physical delete goes through the platform check")

    def test_role_actions_runtime(self):
        self._require_doctype()
        existing = self._insert()

        def new_doc():
            return frappe.get_doc(self._values(card_type=existing.card_type, title=f"Роль {make_tag()}"))

        for role in ("Керівник", "Менеджер з продажу"):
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

        with self.as_user(["Касир"]):
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                new_doc().insert()
            doc.comment = "зміна касира"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
