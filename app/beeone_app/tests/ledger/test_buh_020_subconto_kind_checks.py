# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from pathlib import Path
import re
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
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

from beeone_app.tests.forms import new, change, copy
from beeone_app.tests.factories.ledger import make_subconto_kind, make_ledger_account
from beeone_app.core.choice import choice_filters, validate_choices


class TestBuh020SubcontoKindChecks(HiveFirmTestCase):
    """Контрактні тести для BUH-020: Види субконто — поведінка і перевірки полів, заборони."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if frappe is None:
            return

        cls._created_doctypes = []
        for dt_name, is_table, is_single in [
            ("Counterparty", 0, 0),
            ("Cash Box", 0, 0),
            ("Item", 0, 0),
            ("Single Test DocType", 0, 1),
            ("Child Test DocType", 1, 0),
            ("Ledger Entry", 0, 0),
        ]:
            if not frappe.db.exists("DocType", dt_name):
                fields = (
                    [
                        {"fieldname": "account_dr", "fieldtype": "Link", "options": "Ledger Account", "label": "Account Dr"},
                        {"fieldname": "account_cr", "fieldtype": "Link", "options": "Ledger Account", "label": "Account Cr"},
                        {"fieldname": "subconto_dr_1", "fieldtype": "Data", "label": "Subconto Dr 1"},
                        {"fieldname": "subconto_dr_2", "fieldtype": "Data", "label": "Subconto Dr 2"},
                        {"fieldname": "subconto_dr_3", "fieldtype": "Data", "label": "Subconto Dr 3"},
                        {"fieldname": "subconto_cr_1", "fieldtype": "Data", "label": "Subconto Cr 1"},
                        {"fieldname": "subconto_cr_2", "fieldtype": "Data", "label": "Subconto Cr 2"},
                        {"fieldname": "subconto_cr_3", "fieldtype": "Data", "label": "Subconto Cr 3"},
                    ]
                    if dt_name == "Ledger Entry"
                    else [{"fieldname": "title", "fieldtype": "Data", "label": "Title"}]
                )
                doc = frappe.get_doc({
                    "doctype": "DocType",
                    "name": dt_name,
                    "module": "Ledger",
                    "custom": 1,
                    "istable": is_table,
                    "issingle": is_single,
                    "fields": fields,
                    "permissions": [
                        {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                        {"role": "Адміністратор", "read": 1, "write": 1, "create": 1, "delete": 1},
                        {"role": "Бухгалтер", "read": 1, "write": 1, "create": 1, "delete": 1},
                    ] if not is_table else [],
                })
                doc.insert(ignore_permissions=True)
                cls._created_doctypes.append(dt_name)

    @classmethod
    def tearDownClass(cls):
        if frappe:
            for dt_name in reversed(getattr(cls, "_created_doctypes", [])):
                try:
                    frappe.delete_doc("DocType", dt_name, force=True, ignore_permissions=True)
                except Exception:
                    pass
        super().tearDownClass()

    # -------------------------------------------------------------------------
    # 1. test_code_format_rejected
    # -------------------------------------------------------------------------
    def test_code_format_rejected(self):
        """Код може містити лише латинські малі літери, цифри і _."""
        invalid_codes = ["Counter-Party", "counter party", "контрагенти", "item!"]
        expected_msg = "Код може містити лише латинські малі літери, цифри і _"

        for code in invalid_codes:
            doc = frappe.get_doc({
                "doctype": "Subconto Kind",
                "name": code,
                "kind_name": f"Kind {code}",
                "reference_doctype": "Counterparty",
                "is_dynamic": 0,
            })
            self.assertFrappeError(
                lambda d=doc: d.insert(),
                expected_msg,
            )

        # Позитивний контракт: валідний код зберігається успішно
        valid_doc = make_subconto_kind(
            name="valid_code_123",
            kind_name="Valid Code 123",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "valid_code_123"))

    # -------------------------------------------------------------------------
    # 2. test_code_unique
    # -------------------------------------------------------------------------
    def test_code_unique(self):
        """Другий вид з тим самим кодом відхиляється з повідомленням «Вид субконто «{код}» уже існує»."""
        code = "counterparty"
        make_subconto_kind(
            name=code,
            kind_name="Контрагенти Перший",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )

        doc2 = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": code,
            "kind_name": "Контрагенти Другий",
            "reference_doctype": "Counterparty",
            "is_dynamic": 0,
        })
        self.assertFrappeError(
            lambda: doc2.insert(),
            f"Вид субконто «{code}» уже існує",
        )

        # Позитивний контракт: запис з унікальним кодом зберігається
        doc_uniq = make_subconto_kind(
            name="unique_code_ok",
            kind_name="Unique Code Ok",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "unique_code_ok"))

    # -------------------------------------------------------------------------
    # 3. test_code_readonly_after_save
    # -------------------------------------------------------------------------
    def test_code_readonly_after_save(self):
        """Зміна коду збереженого запису після першого запису відхиляється."""
        doc = make_subconto_kind(
            name="code_ro_test",
            kind_name="Code RO Test",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )

        # Спроба перейменування через doc.name і save
        doc.name = "code_ro_test_mod"
        with self.assertRaises(Exception):
            doc.save()

        # Спроба перейменування через frappe.rename_doc
        with self.assertRaises(Exception):
            frappe.rename_doc("Subconto Kind", "code_ro_test", "code_ro_test_mod")

        self.assertTrue(frappe.db.exists("Subconto Kind", "code_ro_test"))

    # -------------------------------------------------------------------------
    # 4. test_name_unique
    # -------------------------------------------------------------------------
    def test_name_unique(self):
        """Друге однакове найменування відхиляється: «Вид субконто «Контрагенти» уже існує»."""
        make_subconto_kind(
            name="knt_unique_1",
            kind_name="Контрагенти",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )

        doc2 = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": "knt_unique_2",
            "kind_name": "Контрагенти",
            "reference_doctype": "Counterparty",
            "is_dynamic": 0,
        })
        self.assertFrappeError(
            lambda: doc2.insert(),
            "Вид субконто «Контрагенти» уже існує",
        )

        # Позитивний контракт: унікальне найменування дозволено
        doc_ok = make_subconto_kind(
            name="knt_unique_3",
            kind_name="Контрагенти Унікальні",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "knt_unique_3"))

    # -------------------------------------------------------------------------
    # 5. test_copy_name_suffix
    # -------------------------------------------------------------------------
    def test_copy_name_suffix(self):
        """Копія виду «Проєкти» має найменування «Проєкти (копія)», порожній код і скинутий is_predefined."""
        original = make_subconto_kind(
            name="projects",
            kind_name="Проєкти",
            reference_doctype="Counterparty",
            is_dynamic=0,
            is_predefined=1,
        )

        copied = copy(original)
        self.assertFalse(copied.get("name"), "Код копії має бути порожнім")
        self.assertEqual(copied.get("kind_name"), "Проєкти (копія)")
        self.assertEqual(copied.get("reference_doctype"), "Counterparty")
        self.assertEqual(int(copied.get("is_predefined") or 0), 0)

        # Перевірка копіювання динамічного виду
        original_dyn = make_subconto_kind(
            name="dyn_projects",
            kind_name="Динамічні Проєкти",
            is_dynamic=1,
            allowed_doctypes="Cash Box, Counterparty",
            is_predefined=1,
        )
        copied_dyn = copy(original_dyn)
        self.assertFalse(copied_dyn.get("name"))
        self.assertEqual(copied_dyn.get("kind_name"), "Динамічні Проєкти (копія)")
        self.assertEqual(int(copied_dyn.get("is_dynamic") or 0), 1)
        self.assertEqual(copied_dyn.get("allowed_doctypes"), "Cash Box, Counterparty")
        self.assertEqual(int(copied_dyn.get("is_predefined") or 0), 0)

    # -------------------------------------------------------------------------
    # 6. test_reference_required_when_not_dynamic
    # -------------------------------------------------------------------------
    def test_reference_required_when_not_dynamic(self):
        """Не динамічний вид без reference_doctype відхиляється: «Не вказано тип значення субконто»."""
        doc = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": "ref_req_test",
            "kind_name": "Ref Req Test",
            "is_dynamic": 0,
            "reference_doctype": None,
        })
        self.assertFrappeError(
            lambda: doc.insert(),
            "Не вказано тип значення субконто",
        )

        # Позитивний контракт: з reference_doctype валідація проходить
        doc_ok = make_subconto_kind(
            name="ref_ok_test",
            kind_name="Ref Ok Test",
            is_dynamic=0,
            reference_doctype="Counterparty",
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "ref_ok_test"))

    # -------------------------------------------------------------------------
    # 7. test_reference_choice_excludes_child_and_single
    # -------------------------------------------------------------------------
    def test_reference_choice_excludes_child_and_single(self):
        """@choice для reference_doctype відхиляє дочірній DocType і Single; пропускає звичайний (Counterparty)."""
        doc = new("Subconto Kind", name="choice_test", kind_name="Choice Test", is_dynamic=0)

        # Перевірка налаштованих фільтрів вибору через @choice
        filters = choice_filters(doc, "reference_doctype")
        self.assertEqual(
            filters.get("istable"),
            0,
            "@choice filter must enforce istable=0 for reference_doctype",
        )
        self.assertEqual(
            filters.get("issingle"),
            0,
            "@choice filter must enforce issingle=0 for reference_doctype",
        )

        # Негативний контракт 1: спроба вказати дочірній DocType
        doc_child = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": "choice_child_fail",
            "kind_name": "Choice Child Fail",
            "is_dynamic": 0,
            "reference_doctype": "Child Test DocType",
        })
        with self.assertRaises(Exception):
            doc_child.insert()

        # Негативний контракт 2: спроба вказати Single DocType
        doc_single = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": "choice_single_fail",
            "kind_name": "Choice Single Fail",
            "is_dynamic": 0,
            "reference_doctype": "Single Test DocType",
        })
        with self.assertRaises(Exception):
            doc_single.insert()

        # Позитивний контракт: звичайний DocType (Counterparty) проходить валідацію
        doc_valid = make_subconto_kind(
            name="choice_normal_ok",
            kind_name="Choice Normal Ok",
            is_dynamic=0,
            reference_doctype="Counterparty",
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "choice_normal_ok"))

    # -------------------------------------------------------------------------
    # 8. test_is_dynamic_on_clears_reference
    # -------------------------------------------------------------------------
    def test_is_dynamic_on_clears_reference(self):
        """change(doc, "is_dynamic", 1) очищує reference_doctype."""
        doc = new(
            "Subconto Kind",
            name="dyn_on_test",
            kind_name="Dyn On Test",
            is_dynamic=0,
            reference_doctype="Counterparty",
        )
        self.assertEqual(doc.get("reference_doctype"), "Counterparty")

        change(doc, "is_dynamic", 1)
        self.assertFalse(
            doc.get("reference_doctype"),
            "reference_doctype must be empty after is_dynamic switched to 1",
        )

    # -------------------------------------------------------------------------
    # 9. test_is_dynamic_off_clears_allowed
    # -------------------------------------------------------------------------
    def test_is_dynamic_off_clears_allowed(self):
        """change(doc, "is_dynamic", 0) очищує allowed_doctypes."""
        doc = new(
            "Subconto Kind",
            name="dyn_off_test",
            kind_name="Dyn Off Test",
            is_dynamic=1,
            allowed_doctypes="Cash Box, Counterparty",
        )
        self.assertEqual(doc.get("allowed_doctypes"), "Cash Box, Counterparty")

        change(doc, "is_dynamic", 0)
        self.assertFalse(
            doc.get("allowed_doctypes"),
            "allowed_doctypes must be empty after is_dynamic switched to 0",
        )

    # -------------------------------------------------------------------------
    # 10. test_allowed_doctypes_unknown
    # -------------------------------------------------------------------------
    def test_allowed_doctypes_unknown(self):
        """allowed_doctypes = "Cash Box, Nonexistent" викликає помилку «DocType «Nonexistent» не існує»."""
        doc = frappe.get_doc({
            "doctype": "Subconto Kind",
            "name": "allowed_unk_test",
            "kind_name": "Allowed Unk Test",
            "is_dynamic": 1,
            "allowed_doctypes": "Cash Box, Nonexistent",
        })
        self.assertFrappeError(
            lambda: doc.insert(),
            "DocType «Nonexistent» не існує",
        )

        # Позитивний контракт: існуючі DocType у списку дозволені
        doc_ok = make_subconto_kind(
            name="allowed_valid_ok",
            kind_name="Allowed Valid Ok",
            is_dynamic=1,
            allowed_doctypes="Cash Box, Counterparty",
        )
        self.assertTrue(frappe.db.exists("Subconto Kind", "allowed_valid_ok"))

    # -------------------------------------------------------------------------
    # 11. test_type_change_blocked_when_used
    # -------------------------------------------------------------------------
    def test_type_change_blocked_when_used(self):
        """Зміна reference_doctype або is_dynamic заборонена, якщо вид є в проводках."""
        kind = make_subconto_kind(
            name="item",
            kind_name="Номенклатура",
            reference_doctype="Item",
            is_dynamic=0,
        )

        # Створюємо рахунок з цим субконто
        acc = make_ledger_account(code="28101", subconto=[kind.name])

        # Створюємо запис у регістрі проводок
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.ledger import make_ledger_entry

        make_ledger_entry(
            account_dr=acc.code,
            account_cr=make_ledger_account().name,
            organization=make_organization().name,
            subconto_dr_1="item_val_test",
        )

        expected_msg = "Вид субконто «Номенклатура» уже використовується в проводках; тип значення змінити не можна"

        # Негативний контракт 1: спроба змінити reference_doctype
        doc_ref = frappe.get_doc("Subconto Kind", "item")
        doc_ref.reference_doctype = "Counterparty"
        self.assertFrappeError(
            lambda: doc_ref.save(),
            expected_msg,
        )

        # Негативний контракт 2: спроба змінити is_dynamic
        doc_dyn = frappe.get_doc("Subconto Kind", "item")
        doc_dyn.is_dynamic = 1
        doc_dyn.allowed_doctypes = "Cash Box, Counterparty"
        self.assertFrappeError(
            lambda: doc_dyn.save(),
            expected_msg,
        )

        # Позитивний контракт: для виду, що НЕ використовується в проводках, зміна дозволена
        unused_kind = make_subconto_kind(
            name="unused_item_kind",
            kind_name="Невикористана Номенклатура",
            reference_doctype="Item",
            is_dynamic=0,
        )
        unused_doc = frappe.get_doc("Subconto Kind", unused_kind.name)
        unused_doc.reference_doctype = "Counterparty"
        unused_doc.save()
        unused_doc.reload()
        self.assertEqual(unused_doc.reference_doctype, "Counterparty")

    # -------------------------------------------------------------------------
    # 12. test_predefined_cannot_be_deleted
    # -------------------------------------------------------------------------
    def test_predefined_cannot_be_deleted(self):
        """Видалення предвизначеного заборонене: «Предвизначений вид субконто «Контрагенти» не можна видалити»."""
        pred = make_subconto_kind(
            name="pred_counterparty",
            kind_name="Контрагенти",
            reference_doctype="Counterparty",
            is_dynamic=0,
            is_predefined=1,
        )

        expected_msg = "Предвизначений вид субконто «Контрагенти» не можна видалити"
        self.assertFrappeError(
            lambda: frappe.delete_doc("Subconto Kind", pred.name),
            expected_msg,
        )

        # Позитивний контракт: непридвизначений вид, не прив'язаний до рахунків, видаляється
        custom = make_subconto_kind(
            name="custom_del_ok",
            kind_name="Custom Del Ok",
            reference_doctype="Counterparty",
            is_dynamic=0,
            is_predefined=0,
        )
        frappe.delete_doc("Subconto Kind", custom.name)
        self.assertFalse(frappe.db.exists("Subconto Kind", custom.name))

    # -------------------------------------------------------------------------
    # 13. test_predefined_fields_readonly
    # -------------------------------------------------------------------------
    def test_predefined_fields_readonly(self):
        """У предвизначеному reference_doctype і is_dynamic лише для читання; kind_name редагується."""
        pred = make_subconto_kind(
            name="pred_ro_fields",
            kind_name="Оригінальне Найменування",
            reference_doctype="Counterparty",
            is_dynamic=0,
            is_predefined=1,
        )

        # Негативний контракт 1: зміна reference_doctype у предвизначеному відхиляється
        doc_ref = frappe.get_doc("Subconto Kind", pred.name)
        doc_ref.reference_doctype = "Item"
        with self.assertRaises(Exception):
            doc_ref.save()

        # Негативний контракт 2: зміна is_dynamic у предвизначеному відхиляється
        doc_dyn = frappe.get_doc("Subconto Kind", pred.name)
        doc_dyn.is_dynamic = 1
        with self.assertRaises(Exception):
            doc_dyn.save()

        # Позитивний контракт: kind_name у предвизначеному вільно редагується
        doc_name = frappe.get_doc("Subconto Kind", pred.name)
        doc_name.kind_name = "Оновлене Найменування"
        doc_name.save()
        doc_name.reload()
        self.assertEqual(doc_name.kind_name, "Оновлене Найменування")

    # -------------------------------------------------------------------------
    # 14. test_delete_blocked_when_in_account
    # -------------------------------------------------------------------------
    def test_delete_blocked_when_in_account(self):
        """Вид у ТЧ «Субконто» рахунку — видалення відхиляє перевірка посилань платформи."""
        kind = make_subconto_kind(
            name="acc_subconto_ref",
            kind_name="Acc Subconto Ref",
            reference_doctype="Counterparty",
            is_predefined=0,
        )
        acc = make_ledger_account(code="28102", subconto=[kind.name])

        with self.assertRaises(Exception) as cm:
            frappe.delete_doc("Subconto Kind", kind.name)

        # Перевірка, що помилка спричинена перевіркою посилань платформи (LinkExistsError)
        self.assertIn("linked", str(cm.exception).lower())
        self.assertTrue(frappe.db.exists("Subconto Kind", kind.name))

    # -------------------------------------------------------------------------
    # 15. Role Contract Tests: real actions under each role
    # -------------------------------------------------------------------------
    def test_role_actions_accountant(self):
        """Роль «Бухгалтер»: створює і змінює користувацький вид субконто; видаляти не має права."""
        with self.as_user(["Бухгалтер"]):
            # Позитивна дія 1: створення
            doc = frappe.get_doc({
                "doctype": "Subconto Kind",
                "name": "role_buh_custom",
                "kind_name": "Role Buh Custom",
                "reference_doctype": "Counterparty",
                "is_dynamic": 0,
            })
            doc.insert()
            self.assertTrue(frappe.db.exists("Subconto Kind", "role_buh_custom"))

            # Позитивна дія 2: редагування
            doc.kind_name = "Role Buh Custom Mod"
            doc.save()
            doc.reload()
            self.assertEqual(doc.kind_name, "Role Buh Custom Mod")

            # Негативна дія: видалення заборонене
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.delete_doc("Subconto Kind", doc.name)

    def test_role_actions_accounts_user(self):
        """Роль «Accounts User»: має право лише на читання; створення, редагування, видалення заборонені."""
        kind = make_subconto_kind(
            name="role_acc_user_view",
            kind_name="Role Acc User View",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )

        with self.as_user(["Accounts User"]):
            # Позитивна дія: читання
            loaded = frappe.get_doc("Subconto Kind", kind.name)
            self.assertEqual(loaded.name, kind.name)

            # Негативна дія 1: створення
            new_doc = frappe.get_doc({
                "doctype": "Subconto Kind",
                "name": "role_acc_user_create",
                "kind_name": "Role Acc User Create",
                "reference_doctype": "Counterparty",
                "is_dynamic": 0,
            })
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                new_doc.insert()

            # Негативна дія 2: редагування
            loaded.kind_name = "Role Acc User Mod Attempt"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                loaded.save()

            # Негативна дія 3: видалення
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.delete_doc("Subconto Kind", kind.name)

    def test_role_actions_unauthorized_user(self):
        """Неавторизована роль (наприклад, «Комірник»): не має доступу до читання чи створення Subconto Kind."""
        kind = make_subconto_kind(
            name="role_unauth_view",
            kind_name="Role Unauth View",
            reference_doctype="Counterparty",
            is_dynamic=0,
        )

        with self.as_user(["Комірник"]):
            # Негативна дія 1: читання списку заборонено
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_list("Subconto Kind", filters={"name": kind.name})

            # Негативна дія 2: читання документа заборонено
            self.assertFalse(frappe.has_permission("Subconto Kind", "read"))
            doc_to_check = frappe.get_doc("Subconto Kind", kind.name)
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc_to_check.check_permission("read")

            # Негативна дія 3: створення заборонено
            new_doc = frappe.get_doc({
                "doctype": "Subconto Kind",
                "name": "role_unauth_create",
                "kind_name": "Role Unauth Create",
                "reference_doctype": "Counterparty",
                "is_dynamic": 0,
            })
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                new_doc.insert()

    def test_role_actions_administrator(self):
        """Роль «Адміністратор»: має повні права (читання, створення, редагування, видалення користувацьких)."""
        with self.as_user(["Адміністратор"]):
            doc = frappe.get_doc({
                "doctype": "Subconto Kind",
                "name": "role_admin_custom",
                "kind_name": "Role Admin Custom",
                "reference_doctype": "Counterparty",
                "is_dynamic": 0,
            })
            doc.insert()
            self.assertTrue(frappe.db.exists("Subconto Kind", "role_admin_custom"))

            doc.kind_name = "Role Admin Custom Mod"
            doc.save()
            doc.reload()
            self.assertEqual(doc.kind_name, "Role Admin Custom Mod")

            frappe.delete_doc("Subconto Kind", doc.name)
            self.assertFalse(frappe.db.exists("Subconto Kind", "role_admin_custom"))
