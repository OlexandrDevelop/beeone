# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for CIN-008: DocType Automatic Discount.

Source of truth: docs/ціноутворення/автоматичні-знижки.md (sections «Структура», «Поля»,
«Табличні частини», «Поведінка полів», «Перевірки при записі», «Права») and
ціноутворення/перерахування.md.

Defect notice: tasks/ціноутворення/CIN-008-автоматичні-знижки-структура.md asks for the fields
discount_type, condition_type, threshold_value, is_active and deletion_mark and has no child tables.
The docs describe a self-contained rule (assignment/percent/amount, scope_kind, dates, conditions_match,
child tables «Область дії», «Умови надання», «Розклад», code, comment, disabled) with no link to a
Discount Type. The docs win (rule #249158), so the task fields are asserted ABSENT and the documented
ones are asserted present.

Deferred (the DocTypes/registers they depend on do not exist yet; no stubs are created):
- Counterparty Segment (контрагенти/сегменти-контрагентів.md) has no DocType: the runtime check
  «Вкажіть сегмент у рядку {n}» and the segment link target are not asserted;
- the choice restrictions of the form (groups/deleted items, variants of deleted owners), visibility of columns
  by constants (use_segments, use_discount_cards, use_item_variants), «Область дії буде очищено» confirmation,
  next-weekday default of a new schedule row — they belong to the form, not to the server contract;
- the ban on deleting a discount that is applied in documents (needs the «Застосовані знижки» tables of sales);
- the application algorithm («Алгоритм застосування знижок») — belongs to the sales tasks.
"""

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe
from beeone_app.pricing import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Automatic Discount"


class TestCin008AutomaticDiscountStructure(HiveFirmTestCase):
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self, folder: str = "automatic_discount") -> dict:
        path = self._app_root() / "pricing" / "doctype" / folder / f"{folder}.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _child_json(self, table: str) -> dict:
        options = self._fields()[table]["options"]
        folder = options.lower().replace(" ", "_")
        return self._doctype_json(folder)

    def _child_fields(self, table: str) -> dict:
        return {f["fieldname"]: f for f in self._child_json(table).get("fields", []) if f.get("fieldname")}

    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.pricing")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.pricing is not importable: {exc}")
        fn = getattr(module, "make_automatic_discount", None)
        self.assertIsNotNone(fn, "make_automatic_discount is missing in beeone_app.tests.factories.pricing")
        return fn

    def _require_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")

    def _values(self, **overrides) -> dict:
        values = {"doctype": DOCTYPE, "title": f"Знижка {make_tag()}", "assignment": "percent", "percent": 5,
                  "scope_kind": "all_items"}
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _throws(self, message: str, **overrides):
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._insert(**overrides)
        self.assertIn(message, str(ctx.exception))

    def _item(self, **values):
        from beeone_app.tests.factories.products import make_item

        return make_item(**values)

    def _scope_row(self, target, doctype: str = "Item", **extra) -> dict:
        type_field = self._child_fields("scope")["item_or_group"]["options"]
        row = {type_field: doctype, "item_or_group": getattr(target, "name", target)}
        row.update(extra)
        return row

    def _card_type(self):
        from beeone_app.tests.factories.pricing import make_discount_card_type

        return make_discount_card_type()

    # ---- structure -------------------------------------------------------

    def test_doctype_structure(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "pricing")
        self.assertEqual(data.get("title_field"), "title")
        self.assertFalse(data.get("is_tree"), "docs: ієрархії немає")
        self.assertFalse(data.get("is_submittable"))
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        for name in ("code", "title"):
            self.assertIn(name, search, "docs: пошук за кодом і найменуванням")

    def test_automatic_discount_fields(self):
        fields = self._fields()
        expected = ["code", "title", "assignment", "percent", "amount", "scope_kind", "start_date", "end_date",
                    "conditions_match", "comment", "disabled", "scope", "conditions", "schedule"]
        for name in expected:
            self.assertIn(name, fields, f"Missing documented field {name}")
        for name in ("discount_type", "condition_type", "threshold_value", "is_active", "deletion_mark"):
            self.assertNotIn(name, fields, f"Field {name} comes from the defective task and is not in docs")

        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))
        self.assertTrue(fields["code"].get("no_copy"))

        self.assertEqual(fields["title"]["fieldtype"], "Data")
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertTrue(fields["title"].get("reqd"))

        self.assertEqual(fields["assignment"]["fieldtype"], "Select")
        self.assertEqual(fields["assignment"]["options"].split("\n"), enums.ids("discount_assignment"))
        self.assertTrue(fields["assignment"].get("reqd"))
        self.assertEqual(fields["assignment"].get("default"), "percent")

        self.assertIn(fields["percent"]["fieldtype"], ("Float", "Percent"))
        self.assertEqual(str(fields["percent"].get("precision")), "2")
        self.assertIn("assignment", str(fields["percent"].get("depends_on")), "docs: лише для «Відсоток»")

        self.assertIn(fields["amount"]["fieldtype"], ("Currency", "Float"))
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        self.assertIn("assignment", str(fields["amount"].get("depends_on")), "docs: лише для «Сума»")

        self.assertEqual(fields["scope_kind"]["fieldtype"], "Select")
        self.assertEqual(fields["scope_kind"]["options"].split("\n"), enums.ids("discount_scope_kind"))
        self.assertTrue(fields["scope_kind"].get("reqd"))
        self.assertEqual(fields["scope_kind"].get("default"), "all_items")

        for name in ("start_date", "end_date"):
            self.assertEqual(fields[name]["fieldtype"], "Date")
            self.assertFalse(fields[name].get("reqd"))

        self.assertEqual(fields["conditions_match"]["fieldtype"], "Check")
        self.assertEqual(str(fields["conditions_match"].get("default")), "1", "docs: за замовчуванням потрібні всі умови")
        self.assertEqual(fields["comment"]["fieldtype"], "Text")
        self.assertFalse(fields["comment"].get("reqd"))
        self.assertEqual(fields["disabled"]["fieldtype"], "Check")
        self.assertEqual(str(fields["disabled"].get("default", "0")), "0")
        self.assertTrue(fields["disabled"].get("no_copy"), "docs: при копіюванні позначка на видалення — ні")

        for table in ("scope", "conditions", "schedule"):
            self.assertIn(fields[table]["fieldtype"], ("Table",), table)

    def test_child_table_scope(self):
        fields = self._child_fields("scope")
        self.assertTrue(self._child_json("scope").get("istable"))
        self.assertEqual(fields["item_or_group"]["fieldtype"], "Dynamic Link")
        self.assertTrue(fields["item_or_group"].get("reqd"))
        type_field = fields["item_or_group"]["options"]
        self.assertIn(type_field, fields, "composite reference needs a type selector column")
        type_options = str(fields[type_field].get("options", "")).replace("\n", " ")
        self.assertIn("Item", type_options)
        self.assertIn("Item Category", type_options)
        self.assertEqual(fields["item_variant"]["fieldtype"], "Link")
        self.assertEqual(fields["item_variant"]["options"], "Item Variant")
        self.assertFalse(fields["item_variant"].get("reqd"))
        self.assertIn("scope_kind", str(self._fields()["scope"].get("depends_on")),
                      "docs: ТЧ видима лише для «Перелічені товари»")

    def test_child_table_conditions(self):
        fields = self._child_fields("conditions")
        self.assertTrue(self._child_json("conditions").get("istable"))
        self.assertEqual(fields["condition_kind"]["fieldtype"], "Select")
        self.assertEqual(fields["condition_kind"]["options"].split("\n"), enums.ids("discount_condition_kind"))
        self.assertTrue(fields["condition_kind"].get("reqd"))
        self.assertEqual(fields["condition_kind"].get("default"), "document_amount")
        self.assertEqual(fields["comparison"]["fieldtype"], "Select")
        self.assertEqual(fields["comparison"]["options"].split("\n"), enums.ids("comparison_kind"))
        self.assertEqual(fields["comparison"].get("default"), "ge")
        self.assertIn(fields["value"]["fieldtype"], ("Float", "Currency"))
        self.assertEqual(str(fields["value"].get("precision")), "3")
        self.assertIn("segment", fields)
        self.assertEqual(fields["card_type"]["fieldtype"], "Link")
        self.assertEqual(fields["card_type"]["options"], "Discount Card Type")
        for name in ("comparison", "value"):
            self.assertIn("condition_kind", str(fields[name].get("depends_on")), f"docs: {name} недоступне для сегмента й картки")
        if frappe.db.exists("DocType", "Counterparty Segment"):
            self.assertEqual(fields["segment"]["fieldtype"], "Link")
            self.assertEqual(fields["segment"]["options"], "Counterparty Segment")

    def test_child_table_schedule(self):
        fields = self._child_fields("schedule")
        self.assertTrue(self._child_json("schedule").get("istable"))
        self.assertEqual(fields["weekday"]["fieldtype"], "Select")
        self.assertEqual(fields["weekday"]["options"].split("\n"), enums.ids("weekday"))
        self.assertTrue(fields["weekday"].get("reqd"))
        for name in ("time_from", "time_to"):
            self.assertEqual(fields[name]["fieldtype"], "Time")
            self.assertFalse(fields[name].get("reqd"), "docs: порожньо — весь день")

    def test_controller_class(self):
        module = importlib.import_module("beeone_app.pricing.doctype.automatic_discount.automatic_discount")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(module.AutomaticDiscount, HiveFirmCatalog))

    def test_desk_and_translations(self):
        from beeone_app.pricing.platform import DESK

        flat = desk_names(v for values in DESK.values() for v in values)
        self.assertIn(DOCTYPE, flat)
        for kept in ("Discount Type", "Price Type", "Discount Card Type", "Discount Card"):
            self.assertIn(kept, flat, "existing entries must be kept")

        from frappe.translate import get_all_translations

        translations = get_all_translations("uk")
        labels = {DOCTYPE, self._fields()["scope"]["options"], self._fields()["conditions"]["options"],
                  self._fields()["schedule"]["options"]}
        labels |= {f["label"] for f in self._doctype_json()["fields"] if f.get("label")}
        for table in ("scope", "conditions", "schedule"):
            labels |= {f["label"] for f in self._child_json(table)["fields"] if f.get("label")}
        for label in sorted(labels):
            self.assertTrue(str(translations.get(label, "")).strip(), f"No uk translation for «{label}»")

    # ---- factory and defaults -------------------------------------------

    def test_factory_make_auto_discount(self):
        self._require_doctype()
        doc = self._factory()(title="Тест CIN-008")
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertEqual(doc.title, "Тест CIN-008")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(doc.code)
        second = self._factory()()
        self.assertNotEqual(doc.name, second.name)
        self.assertNotEqual(doc.title, second.title)
        self.assertNotEqual(doc.code, second.code)
        self.assertEqual(second.assignment, "percent")
        self.assertGreater(float(second.percent), 0)
        amount = self._factory()(assignment="amount", amount=50, percent=0)
        self.assertEqual(float(amount.amount), 50.0)

    def test_defaults(self):
        self._require_doctype()
        new = frappe.new_doc(DOCTYPE)
        self.assertEqual(new.assignment, "percent")
        self.assertEqual(float(new.percent or 0), 0.0)
        self.assertEqual(float(new.amount or 0), 0.0)
        self.assertEqual(new.scope_kind, "all_items")
        self.assertEqual(new.conditions_match, 1)
        self.assertEqual(new.disabled, 0)
        self.assertFalse(new.start_date)
        self.assertFalse(new.end_date)
        doc = self._insert()
        self.assertEqual(doc.disabled, 0)
        self.assertEqual(doc.conditions_match, 1)
        self.assertFalse(doc.scope)
        self.assertFalse(doc.conditions)
        self.assertFalse(doc.schedule)

    # ---- code and title --------------------------------------------------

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
        original = self._insert(comment="коментар", percent=7, start_date="2030-01-01", end_date="2030-12-31")
        copied = frappe.copy_doc(original)
        self.assertEqual(copied.assignment, original.assignment)
        self.assertEqual(float(copied.percent), 7.0)
        self.assertEqual(copied.comment, "коментар")
        self.assertEqual(str(copied.start_date), "2030-01-01")
        with self.assertRaises(frappe.ValidationError) as ctx:
            copied.insert(ignore_permissions=True)
        self.assertIn("Автоматична знижка „", str(ctx.exception), "same title is not allowed")
        copied.title = f"{original.title} (копія)"
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(copied.code, original.code)
        self.assertEqual(copied.disabled, 0)

    def test_title_required(self):
        self._require_doctype()
        self._throws("Не заповнено поле „Найменування“", title="")
        self._throws("Не заповнено поле „Найменування“", title="   ")

    def test_title_unique_case_insensitive(self):
        self._require_doctype()
        first = self._insert()
        self._throws(f"Автоматична знижка „{first.title}“ уже існує", title=first.title)
        self._throws("уже існує", title=first.title.upper())
        first.comment = "зміна"
        first.save(ignore_permissions=True)  # a record is not its own duplicate

    # ---- assignment, percent, amount -------------------------------------

    def test_assignment_required_and_limited(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._insert(assignment="")
        with self.assertRaises(frappe.ValidationError):
            self._insert(assignment="other")

    def test_percent_bounds(self):
        self._require_doctype()
        message = "Вкажіть відсоток знижки від 0,01 до 100"
        for bad in (0, -1, 100.01):
            with self.subTest(percent=bad):
                self._throws(message, percent=bad)
        for good in (0.01, 50, 100):
            self.assertEqual(float(self._insert(percent=good).percent), float(good))

    def test_amount_positive(self):
        self._require_doctype()
        for bad in (0, -5):
            with self.subTest(amount=bad):
                self._throws("Вкажіть суму знижки", assignment="amount", amount=bad, percent=0)
        doc = self._insert(assignment="amount", amount=25.5, percent=0)
        self.assertEqual(float(doc.amount), 25.5)

    def test_invisible_value_is_reset(self):
        self._require_doctype()
        by_amount = self._insert(assignment="amount", amount=10, percent=5)
        self.assertEqual(float(by_amount.percent), 0.0, "docs: поле, що стало невидимим, обнуляється")
        by_percent = self._insert(assignment="percent", percent=5, amount=10)
        self.assertEqual(float(by_percent.amount), 0.0)
        by_percent.assignment = "amount"
        by_percent.amount = 12
        by_percent.save(ignore_permissions=True)
        by_percent.reload()
        self.assertEqual(float(by_percent.percent), 0.0)
        self.assertEqual(float(by_percent.amount), 12.0)

    # ---- scope -----------------------------------------------------------

    def test_listed_items_need_scope_rows(self):
        self._require_doctype()
        self._throws("Вкажіть товари, на які діє знижка", scope_kind="listed_items")
        item = self._item()
        doc = self._insert(scope_kind="listed_items", scope=[self._scope_row(item)])
        self.assertEqual(len(doc.scope), 1)
        self.assertEqual(doc.scope[0].item_or_group, item.name)
        self.assertEqual(doc.scope[0].idx, 1)

    def test_scope_accepts_item_category(self):
        self._require_doctype()
        from beeone_app.tests.factories.products import make_item_category

        category = make_item_category()
        doc = self._insert(scope_kind="listed_items", scope=[self._scope_row(category, "Item Category")])
        self.assertEqual(doc.scope[0].item_or_group, category.name)

    def test_scope_row_requires_target(self):
        self._require_doctype()
        item = self._item()
        rows = [self._scope_row(item), self._scope_row(None)]
        rows[1]["item_or_group"] = None
        self._throws("Не заповнено колонку „Номенклатура / категорія“ у рядку 2", scope_kind="listed_items", scope=rows)

    def test_scope_rejects_duplicates(self):
        self._require_doctype()
        item = self._item()
        rows = [self._scope_row(item), self._scope_row(item)]
        self._throws("Рядок 2 повторює рядок 1", scope_kind="listed_items", scope=rows)

    def test_scope_variant_must_belong_to_item(self):
        self._require_doctype()
        from beeone_app.tests.factories.products import make_item_variant

        item = self._item(use_variants=1)
        own = make_item_variant(item=item.name)
        foreign = make_item_variant()
        doc = self._insert(scope_kind="listed_items", scope=[self._scope_row(item, item_variant=own.name)])
        self.assertEqual(doc.scope[0].item_variant, own.name)
        self._throws("не належить номенклатурі", scope_kind="listed_items",
                     scope=[self._scope_row(item, item_variant=foreign.name)])
        self._throws("(рядок 1)", scope_kind="listed_items",
                     scope=[self._scope_row(item, item_variant=foreign.name)])

    def test_scope_variant_not_allowed_for_category(self):
        self._require_doctype()
        from beeone_app.tests.factories.products import make_item_category, make_item_variant

        category = make_item_category()
        variant = make_item_variant()
        with self.assertRaises(frappe.ValidationError):
            self._insert(scope_kind="listed_items",
                         scope=[self._scope_row(category, "Item Category", item_variant=variant.name)])

    # ---- dates -----------------------------------------------------------

    def test_start_not_after_end(self):
        self._require_doctype()
        self._throws("Початок дії знижки пізніший за кінець", start_date="2030-05-02", end_date="2030-05-01")
        same = self._insert(start_date="2030-05-01", end_date="2030-05-01")
        self.assertEqual(str(same.end_date), "2030-05-01")
        self.assertTrue(self._insert(start_date="2030-05-01").name)
        self.assertTrue(self._insert(end_date="2030-05-01").name)

    # ---- conditions ------------------------------------------------------

    def test_condition_row_defaults(self):
        self._require_doctype()
        doc = self._insert(conditions=[{}])
        row = doc.conditions[0]
        self.assertEqual(row.condition_kind, "document_amount")
        self.assertEqual(row.comparison, "ge")
        self.assertEqual(row.idx, 1)

    def test_amount_and_quantity_conditions(self):
        self._require_doctype()
        rows = [{"condition_kind": "document_amount", "comparison": "ge", "value": 5000},
                {"condition_kind": "item_quantity", "comparison": "gt", "value": 3}]
        doc = self._insert(conditions=rows, conditions_match=0)
        self.assertEqual([float(r.value) for r in doc.conditions], [5000.0, 3.0])
        self.assertEqual(doc.conditions_match, 0)
        for comparison in enums.ids("comparison_kind"):
            row = {"condition_kind": "document_amount", "comparison": comparison, "value": 1}
            self.assertEqual(self._insert(conditions=[row]).conditions[0].comparison, comparison)

    def test_condition_value_must_be_positive(self):
        self._require_doctype()
        for kind in ("document_amount", "item_quantity"):
            for bad in (0, -1):
                with self.subTest(kind=kind, value=bad):
                    self._throws("Вкажіть значення умови в рядку 2", conditions=[
                        {"condition_kind": "document_amount", "comparison": "ge", "value": 10},
                        {"condition_kind": kind, "comparison": "ge", "value": bad}])

    def test_condition_kind_required_and_limited(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._insert(conditions=[{"condition_kind": "", "comparison": "ge", "value": 1}])
        with self.assertRaises(frappe.ValidationError):
            self._insert(conditions=[{"condition_kind": "time_interval", "comparison": "ge", "value": 1}])

    def test_condition_comparison_required_for_numeric_kinds(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._insert(conditions=[{"condition_kind": "item_quantity", "comparison": "", "value": 1}])

    def test_card_type_condition(self):
        self._require_doctype()
        self._throws("Вкажіть вид картки в рядку 1", conditions=[{"condition_kind": "card_type"}])
        card_type = self._card_type()
        doc = self._insert(conditions=[{"condition_kind": "card_type", "card_type": card_type.name}])
        self.assertEqual(doc.conditions[0].card_type, card_type.name)
        with self.assertRaises(frappe.ValidationError):
            self._insert(conditions=[{"condition_kind": "card_type", "card_type": "Немає такого виду"}])

    def test_condition_kind_clears_foreign_columns(self):
        self._require_doctype()
        card_type = self._card_type()
        doc = self._insert(conditions=[
            {"condition_kind": "document_amount", "comparison": "ge", "value": 100, "card_type": card_type.name}])
        self.assertFalse(doc.conditions[0].card_type, "docs: невластиві виду умови колонки очищуються")
        doc = self._insert(conditions=[
            {"condition_kind": "card_type", "card_type": card_type.name, "comparison": "ge", "value": 100}])
        self.assertFalse(doc.conditions[0].value)
        self.assertFalse(doc.conditions[0].comparison)

    # ---- schedule --------------------------------------------------------

    def test_schedule_rows(self):
        self._require_doctype()
        rows = [{"weekday": "fri", "time_from": "18:00:00", "time_to": "23:59:59"},
                {"weekday": "sat"},
                {"weekday": "fri", "time_from": "08:00:00", "time_to": "09:00:00"}]
        doc = self._insert(schedule=rows)
        self.assertEqual([r.weekday for r in doc.schedule], ["fri", "sat", "fri"])
        self.assertFalse(doc.schedule[1].time_from, "docs: порожньо — весь день")
        self.assertFalse(doc.schedule[1].time_to)

    def test_schedule_weekday_required_and_limited(self):
        self._require_doctype()
        with self.assertRaises(frappe.ValidationError):
            self._insert(schedule=[{"weekday": ""}])
        with self.assertRaises(frappe.ValidationError):
            self._insert(schedule=[{"weekday": "holiday"}])

    def test_schedule_from_before_to(self):
        self._require_doctype()
        message = "Початок інтервалу пізніший за кінець у рядку 2"
        for start, end in (("12:00:00", "10:00:00"), ("10:00:00", "10:00:00")):
            with self.subTest(start=start, end=end):
                self._throws(message, schedule=[{"weekday": "mon"},
                                               {"weekday": "tue", "time_from": start, "time_to": end}])
        one_side = self._insert(schedule=[{"weekday": "mon", "time_from": "10:00:00"},
                                          {"weekday": "tue", "time_to": "10:00:00"}])
        self.assertEqual(len(one_side.schedule), 2)

    def test_schedule_overlap_same_day(self):
        self._require_doctype()
        self._throws("Інтервали рядків 1 і 2 перетинаються", schedule=[
            {"weekday": "mon", "time_from": "10:00:00", "time_to": "12:00:00"},
            {"weekday": "mon", "time_from": "11:00:00", "time_to": "13:00:00"}])
        self._throws("Інтервали рядків 1 і 3 перетинаються", schedule=[
            {"weekday": "mon"}, {"weekday": "tue"}, {"weekday": "mon", "time_from": "10:00:00", "time_to": "11:00:00"}])
        ok = self._insert(schedule=[
            {"weekday": "mon", "time_from": "10:00:00", "time_to": "12:00:00"},
            {"weekday": "tue", "time_from": "11:00:00", "time_to": "13:00:00"}])
        self.assertEqual(len(ok.schedule), 2)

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
        for role in ("Менеджер з продажу", "Касир"):
            self.assertTrue(rows[role].get("read"), role)
            self.assertFalse(rows[role].get("create") or rows[role].get("write"), role)
        self.assertTrue(rows["Адміністратор"].get("read") and rows["Адміністратор"].get("write"))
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

        for role in ("Менеджер з продажу", "Касир"):
            with self.as_user([role]):
                doc = frappe.get_doc(DOCTYPE, existing.name)
                doc.check_permission("read")
                with self.assertRaises(frappe.PermissionError):
                    new_doc().insert()
                doc.comment = f"зміна {role}"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()
