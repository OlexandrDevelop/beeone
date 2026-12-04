# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract and behavior tests for NOM-004: Класифікатор одиниць виміру — поведінка полів шапки.

Source of truth: docs/номенклатура/класифікатор-одиниць.md
Sections:
- «Поля»: code Data(3), uom_name Data(50) [reqd, unique], symbol Data(10) [reqd, unique],
  intl_symbol Data(10), is_integer Check, comment Text, disabled Check.
- «Поведінка полів › Шапка»:
  - code: при створенні порожній; при копіюванні порожній; при зміні немає.
  - uom_name: при створенні порожнє; при копіюванні з оригіналу з додаванням номера;
    при зміні: якщо symbol порожнє — symbol = перші 10 знаків нового найменування.
  - symbol: при створенні порожнє; при копіюванні порожнє; при зміні немає.
  - intl_symbol: при створенні порожнє; при копіюванні з оригіналу; при зміні немає.
  - is_integer: при створенні ні (0); при копіюванні з оригіналу; при зміні немає.
  - comment: при створенні порожній; при копіюванні з оригіналу; при зміні немає.
  - disabled: при створенні ні (0); при копіюванні ні (0); при зміні зникає з вибору.
- «Права»:
  - Керівник: Читання, створення, зміна, позначка на видалення.
  - Менеджер з продажу, Закупівельник, Комірник: Читання, створення нових одиниць; зміна й позначка — ні.
  - Інші: Читання.

Defect notice:
Task T-1032 / tasks/номенклатура/NOM-004-класифікатор-одиниць-поведінка.md is defective:
It repeatedly refers to 'deletion_mark' (e.g. deletion_mark = 0, deletion_mark = 1) instead of the
canonical documentation field 'disabled' (docs/номенклатура/класифікатор-одиниць.md «Поля», «Поведінка полів › Шапка › Позначка на видалення (disabled)»).
In accordance with rule #249158 and T-1016 audit, DocType UOM uses 'disabled'.
This test suite enforces the normative documentation contract ('disabled') and includes negative
assertions rejecting 'deletion_mark'.
"""

import inspect
from pathlib import Path

import frappe
from beeone_app.core import api, forms
from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


class TestNom004UOMBehavior(HiveFirmTestCase):
    """Specification and contract tests for UOM form behavior (NOM-004)."""

    module = "Products"

    def _uom_form_file_path(self) -> Path:
        return (
            Path(frappe.get_app_path("beeone_app"))
            / "products"
            / "doctype"
            / "uom"
            / "uom_form.py"
        )

    def _make_persisted_uom(self, **values):
        tag = make_tag()
        defaults = {
            "doctype": "UOM",
            "uom_name": f"Unit {tag}",
            "symbol": f"u{tag}",
            "code": "",
            "intl_symbol": "",
            "is_integer": 0,
            "comment": "",
            "disabled": 0,
        }
        defaults.update(values)
        doc = frappe.get_doc(defaults)
        doc.insert(ignore_permissions=True)
        return doc

    def test_form_handler_file_exists(self):
        """uom_form.py must exist in beeone_app/products/doctype/uom/."""
        form_path = self._uom_form_file_path()
        self.assertTrue(
            form_path.exists(),
            f"Expected form handler file to exist at {form_path}",
        )

    def test_on_create_defaults(self):
        """new('UOM') initializes all header fields empty, is_integer == 0, disabled == 0."""
        # Ensure form handlers are loaded
        forms.registry.ensure_initialized()
        on_create_handlers = forms.registry.get_on_create("UOM")
        self.assertTrue(
            bool(on_create_handlers),
            "@on_create handler must be registered for DocType UOM",
        )

        doc = test_forms.new("UOM")

        code = doc.get("code") if isinstance(doc, dict) else getattr(doc, "code", None)
        uom_name = doc.get("uom_name") if isinstance(doc, dict) else getattr(doc, "uom_name", None)
        symbol = doc.get("symbol") if isinstance(doc, dict) else getattr(doc, "symbol", None)
        intl_symbol = doc.get("intl_symbol") if isinstance(doc, dict) else getattr(doc, "intl_symbol", None)
        comment = doc.get("comment") if isinstance(doc, dict) else getattr(doc, "comment", None)
        is_integer = doc.get("is_integer") if isinstance(doc, dict) else getattr(doc, "is_integer", None)
        disabled = doc.get("disabled") if isinstance(doc, dict) else getattr(doc, "disabled", None)

        self.assertIn(code, ("", None), f"Expected code to be empty, got {code!r}")
        self.assertIn(uom_name, ("", None), f"Expected uom_name to be empty, got {uom_name!r}")
        self.assertIn(symbol, ("", None), f"Expected symbol to be empty, got {symbol!r}")
        self.assertIn(intl_symbol, ("", None), f"Expected intl_symbol to be empty, got {intl_symbol!r}")
        self.assertIn(comment, ("", None), f"Expected comment to be empty, got {comment!r}")
        self.assertEqual(int(is_integer or 0), 0, f"Expected is_integer == 0, got {is_integer}")
        self.assertEqual(int(disabled or 0), 0, f"Expected disabled == 0, got {disabled}")

        # Negative assertion: deletion_mark must not be used or set
        self.assertIsNone(
            doc.get("deletion_mark") if isinstance(doc, dict) else getattr(doc, "deletion_mark", None),
            "DocType UOM must not have deletion_mark; canonical field is disabled",
        )

        # Check API level defaults
        api_defaults = api.new_doc_defaults("UOM")
        self.assertIsNotNone(api_defaults, "api.new_doc_defaults('UOM') must return defaults dict")
        self.assertEqual(int(api_defaults.get("is_integer") or 0), 0)
        self.assertEqual(int(api_defaults.get("disabled") or 0), 0)

    def test_copy_clears_code_and_symbol(self):
        """copy(source) clears code and symbol, preserves intl_symbol and resets disabled."""
        forms.registry.ensure_initialized()
        on_copy_handlers = forms.registry.get_on_copy("UOM")
        self.assertTrue(
            bool(on_copy_handlers),
            "@on_copy handler must be registered for DocType UOM",
        )

        source = self._make_persisted_uom(
            uom_name=f"Кілограм {make_tag()}",
            code="999",
            symbol=f"k{make_tag()}",
            intl_symbol="KGM",
            is_integer=0,
            comment="Базова одиниця ваги",
            disabled=1,
        )

        copied = test_forms.copy(source)

        copied_code = copied.get("code") if isinstance(copied, dict) else getattr(copied, "code", None)
        copied_symbol = copied.get("symbol") if isinstance(copied, dict) else getattr(copied, "symbol", None)
        copied_intl = copied.get("intl_symbol") if isinstance(copied, dict) else getattr(copied, "intl_symbol", None)
        copied_disabled = copied.get("disabled") if isinstance(copied, dict) else getattr(copied, "disabled", None)

        self.assertEqual(copied_code or "", "", f"Expected code to be cleared on copy, got {copied_code!r}")
        self.assertEqual(copied_symbol or "", "", f"Expected symbol to be cleared on copy, got {copied_symbol!r}")
        self.assertEqual(copied_intl, "KGM", f"Expected intl_symbol 'KGM' to be preserved, got {copied_intl!r}")
        self.assertEqual(int(copied_disabled or 0), 0, f"Expected disabled to be reset to 0 on copy, got {copied_disabled}")

    def test_copy_adds_number_to_name(self):
        """copy(source) adds next available number suffix to uom_name ('кілограм 2', 'кілограм 3')."""
        forms.registry.ensure_initialized()

        base_name = f"кілограм-{make_tag()}"
        source = self._make_persisted_uom(uom_name=base_name, symbol=f"s{make_tag()}")

        # 1. First copy -> base_name + " 2"
        copy1 = test_forms.copy(source)
        name1 = copy1.get("uom_name") if isinstance(copy1, dict) else getattr(copy1, "uom_name", None)
        self.assertEqual(
            name1,
            f"{base_name} 2",
            f"Expected copy of '{base_name}' to have name '{base_name} 2', got {name1!r}",
        )

        # Persist copy1 so it occupies '{base_name} 2' in DB
        copy1.symbol = f"s{make_tag()}"
        if isinstance(copy1, dict):
            copy1_doc = frappe.get_doc(copy1).insert(ignore_permissions=True)
        else:
            copy1.insert(ignore_permissions=True)

        # 2. Copy source again while '{base_name} 2' exists -> should produce '{base_name} 3'
        copy2 = test_forms.copy(source)
        name2 = copy2.get("uom_name") if isinstance(copy2, dict) else getattr(copy2, "uom_name", None)
        self.assertEqual(
            name2,
            f"{base_name} 3",
            f"Expected second copy of '{base_name}' to have name '{base_name} 3', got {name2!r}",
        )

        # 3. Copy of copy1 (source has name '{base_name} 2') -> should produce '{base_name} 3'
        copy3 = test_forms.copy(copy1 if not isinstance(copy1, dict) else copy1_doc)
        name3 = copy3.get("uom_name") if isinstance(copy3, dict) else getattr(copy3, "uom_name", None)
        self.assertEqual(
            name3,
            f"{base_name} 3",
            f"Expected copy of '{base_name} 2' to pick next free number '{base_name} 3', got {name3!r}",
        )

    def test_copy_keeps_is_integer_and_comment(self):
        """copy(source) preserves is_integer and comment from source."""
        forms.registry.ensure_initialized()

        tag = make_tag()
        source = self._make_persisted_uom(
            uom_name=f"Штука {tag}",
            symbol=f"ш{tag}",
            is_integer=1,
            comment="Штучний облік для комплектів",
        )

        copied = test_forms.copy(source)

        is_integer = copied.get("is_integer") if isinstance(copied, dict) else getattr(copied, "is_integer", None)
        comment = copied.get("comment") if isinstance(copied, dict) else getattr(copied, "comment", None)

        self.assertEqual(int(is_integer or 0), 1, f"Expected is_integer == 1 to be kept, got {is_integer}")
        self.assertEqual(
            comment,
            "Штучний облік для комплектів",
            f"Expected comment to be kept, got {comment!r}",
        )

    def test_copy_resets_disabled(self):
        """copy(source) resets disabled to 0 even if source had disabled == 1."""
        forms.registry.ensure_initialized()

        source = self._make_persisted_uom(
            uom_name=f"Стара Одиниця {make_tag()}",
            symbol=f"ст{make_tag()}",
            disabled=1,
        )

        copied = test_forms.copy(source)
        disabled = copied.get("disabled") if isinstance(copied, dict) else getattr(copied, "disabled", None)
        self.assertEqual(int(disabled or 0), 0, f"Expected copied doc to have disabled == 0, got {disabled}")

        # Negative check: no deletion_mark
        self.assertIsNone(
            copied.get("deletion_mark") if isinstance(copied, dict) else getattr(copied, "deletion_mark", None),
            "copied doc must not use deletion_mark; canonical field is disabled",
        )

    def test_name_change_proposes_symbol(self):
        """change('uom_name', name) when symbol is empty proposes first 10 chars of name."""
        forms.registry.ensure_initialized()
        on_change_handlers = forms.registry.get_on_change("UOM", "uom_name")
        self.assertTrue(
            bool(on_change_handlers),
            "@on_change handler for ('UOM', 'uom_name') must be registered",
        )

        doc = test_forms.new("UOM", symbol="")
        test_forms.change(doc, "uom_name", "Квадратний міліметр")

        symbol = doc.get("symbol") if isinstance(doc, dict) else getattr(doc, "symbol", None)
        # "Квадратний" is exactly 10 characters: len("Квадратний") == 10
        self.assertEqual(
            symbol,
            "Квадратний",
            f"Expected proposed symbol 'Квадратний' (10 chars), got {symbol!r}",
        )

        # Test short name: "Грам" (4 chars) -> symbol == "Грам"
        doc2 = test_forms.new("UOM", symbol="")
        test_forms.change(doc2, "uom_name", "Грам")
        symbol2 = doc2.get("symbol") if isinstance(doc2, dict) else getattr(doc2, "symbol", None)
        self.assertEqual(symbol2, "Грам", f"Expected proposed symbol 'Грам', got {symbol2!r}")

        # Test via api.field_changed directly
        doc3 = test_forms.new("UOM", symbol="", uom_name="Метрична тонна")
        api.field_changed(doc3, "uom_name")
        symbol3 = doc3.get("symbol") if isinstance(doc3, dict) else getattr(doc3, "symbol", None)
        self.assertEqual(
            symbol3,
            "Метрична т",
            f"Expected proposed symbol 'Метрична т' (10 chars), got {symbol3!r}",
        )

    def test_name_change_keeps_existing_symbol(self):
        """change('uom_name', name) keeps existing non-empty symbol unchanged."""
        forms.registry.ensure_initialized()

        doc = test_forms.new("UOM", uom_name="Міліметр", symbol="мм²")
        test_forms.change(doc, "uom_name", "Квадратний міліметр")

        symbol = doc.get("symbol") if isinstance(doc, dict) else getattr(doc, "symbol", None)
        self.assertEqual(
            symbol,
            "мм²",
            f"Existing symbol 'мм²' must NOT be overwritten on uom_name change, got {symbol!r}",
        )

    def test_intl_symbol_change_no_side_effects(self):
        """change('intl_symbol', ...) only mutates intl_symbol; no extra on_change handlers exist."""
        forms.registry.ensure_initialized()

        doc = test_forms.new("UOM", uom_name="Штука", symbol="шт", intl_symbol="")
        test_forms.change(doc, "intl_symbol", "PCE")

        intl_symbol = doc.get("intl_symbol") if isinstance(doc, dict) else getattr(doc, "intl_symbol", None)
        uom_name = doc.get("uom_name") if isinstance(doc, dict) else getattr(doc, "uom_name", None)
        symbol = doc.get("symbol") if isinstance(doc, dict) else getattr(doc, "symbol", None)

        self.assertEqual(intl_symbol, "PCE")
        self.assertEqual(uom_name, "Штука")
        self.assertEqual(symbol, "шт")

        # Per specification: code, symbol, intl_symbol, is_integer, comment, disabled have no on_change handlers
        on_change_map = forms.registry._on_change.get("UOM", {})
        disallowed_handlers = set(on_change_map.keys()) - {"uom_name"}
        self.assertEqual(
            disallowed_handlers,
            set(),
            f"Only 'uom_name' should have on_change handler; unexpected handlers on {disallowed_handlers}",
        )

    def test_mark_deletion_removes_from_choice(self):
        """disabled == 1 removes UOM from Link choice search, while existing links remain intact."""
        tag = make_tag()
        uom_active = self._make_persisted_uom(
            uom_name=f"Активна {tag}",
            symbol=f"а{tag}",
            disabled=0,
        )
        uom_disabled = self._make_persisted_uom(
            uom_name=f"Відключена {tag}",
            symbol=f"в{tag}",
            disabled=1,
        )

        # Standard link search must include active and exclude disabled
        results = frappe.desk.search.search_link("UOM", txt=tag)
        result_values = [r.get("value") for r in results]

        self.assertIn(
            uom_active.name,
            result_values,
            f"Active UOM '{uom_active.name}' must appear in search_link results",
        )
        self.assertNotIn(
            uom_disabled.name,
            result_values,
            f"Disabled UOM '{uom_disabled.name}' must NOT appear in search_link results",
        )

        # Existing link reference remains valid on documents
        ref_doc = frappe.get_doc({
            "doctype": "Contact",
            "first_name": f"Link Holder {tag}",
            "links": [{"link_doctype": "UOM", "link_name": uom_disabled.name}],
        }).insert(ignore_permissions=True)

        loaded_link = frappe.db.get_value("Dynamic Link", {"parent": ref_doc.name}, "link_name")
        self.assertEqual(
            loaded_link,
            uom_disabled.name,
            "Existing document link referencing disabled UOM must remain intact",
        )

    def test_role_actions_runtime(self):
        """Runtime verification of permissions and actions across different roles."""
        forms.registry.ensure_initialized()

        # 1. Role: Керівник (can create, write, disable)
        with self.as_user(["Керівник"]):
            tag_head = make_tag()
            doc_head = test_forms.new(
                "UOM",
                uom_name=f"Одиниця Керівника {tag_head}",
                symbol=f"ок{tag_head}",
            )
            inserted_head = frappe.get_doc(doc_head).insert()
            self.assertEqual(inserted_head.disabled, 0)

            # Edit and mark disabled
            inserted_head.comment = "Коментар керівника"
            inserted_head.disabled = 1
            inserted_head.save()
            self.assertEqual(inserted_head.disabled, 1)

        # 2. Role: Менеджер з продажу (can create new UOM, cannot write existing)
        with self.as_user(["Менеджер з продажу"]):
            tag_mgr = make_tag()
            doc_mgr = test_forms.new(
                "UOM",
                uom_name=f"Одиниця Менеджера {tag_mgr}",
                symbol=f"ом{tag_mgr}",
            )
            inserted_mgr = frappe.get_doc(doc_mgr).insert()
            self.assertEqual(inserted_mgr.disabled, 0)

            # Modifying existing unit must be denied
            inserted_head_reload = frappe.get_doc("UOM", inserted_head.name)
            inserted_head_reload.comment = "Спроба зміни менеджером"
            with self.assertRaises(frappe.PermissionError):
                inserted_head_reload.save()

        # 3. Read-only role: Касир (cannot create, cannot write)
        with self.as_user(["Касир"]):
            tag_cashier = make_tag()
            doc_cashier = test_forms.new(
                "UOM",
                uom_name=f"Одиниця Касира {tag_cashier}",
                symbol=f"к{tag_cashier}",
            )
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(doc_cashier).insert()

    def test_defect_negative_assertion_no_deletion_mark(self):
        """Negative check: UOM DocType schema and forms must not use defective 'deletion_mark'."""
        meta = frappe.get_meta("UOM")
        fields = {f.fieldname for f in meta.fields}
        self.assertNotIn(
            "deletion_mark",
            fields,
            "Defective field 'deletion_mark' must NOT be present in DocType UOM",
        )
        self.assertIn(
            "disabled",
            fields,
            "Canonical field 'disabled' must be present in DocType UOM per docs",
        )

        form_path = self._uom_form_file_path()
        if form_path.exists():
            content = form_path.read_text(encoding="utf-8")
            self.assertNotIn(
                "deletion_mark",
                content,
                "uom_form.py must NOT reference defective 'deletion_mark'; use 'disabled' per docs",
            )
