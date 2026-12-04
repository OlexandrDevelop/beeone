# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for NOM-003 initial UOM data and predefined units (DK 011-96).

Documentation: docs/номенклатура/класифікатор-одиниць.md
Specification: tasks/номенклатура/NOM-003-класифікатор-одиниць-початкові-дані.md
"""

import frappe
from frappe.tests.utils import FrappeTestCase


class TestNOM003UOMData(FrappeTestCase):
    module = "Products"

    EXPECTED_UNITS = {
        "штука": {"symbol": "шт", "code": "796", "is_integer": 1, "intl_symbol": "PCE"},
        "пара": {"symbol": "пара", "code": "715", "is_integer": 1, "intl_symbol": None},
        "комплект": {"symbol": "комплект", "code": "839", "is_integer": 1, "intl_symbol": None},
        "упаковка": {"symbol": "упаковка", "code": "778", "is_integer": 1, "intl_symbol": None},
        "кілограм": {"symbol": "кг", "code": "166", "is_integer": 0, "intl_symbol": "KGM"},
        "грам": {"symbol": "г", "code": "163", "is_integer": 0, "intl_symbol": None},
        "тонна": {"symbol": "т", "code": "168", "is_integer": 0, "intl_symbol": None},
        "метр": {"symbol": "м", "code": "006", "is_integer": 0, "intl_symbol": "MTR"},
        "сантиметр": {"symbol": "см", "code": "004", "is_integer": 0, "intl_symbol": None},
        "міліметр": {"symbol": "мм", "code": "003", "is_integer": 0, "intl_symbol": None},
        "кілометр": {"symbol": "км", "code": "008", "is_integer": 0, "intl_symbol": None},
        "квадратний метр": {"symbol": "м²", "code": "055", "is_integer": 0, "intl_symbol": None},
        "кубічний метр": {"symbol": "м³", "code": "113", "is_integer": 0, "intl_symbol": None},
        "літр": {"symbol": "л", "code": "112", "is_integer": 0, "intl_symbol": "LTR"},
        "година": {"symbol": "год", "code": "356", "is_integer": 0, "intl_symbol": "HUR"},
        "хвилина": {"symbol": "хв", "code": "355", "is_integer": 0, "intl_symbol": None},
        "доба": {"symbol": "доба", "code": "359", "is_integer": 0, "intl_symbol": None},
    }

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def _make_user(self, role: str) -> str:
        from beeone_app.tests.factories.administration import grant_roles

        # the administrator creates the user; roles come only through access groups (KOM-159)
        frappe.set_user("Administrator")
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": f"uom-data-{frappe.generate_hash(length=12)}@example.test",
                "first_name": "UOM Test User", "last_name": "Test",
                "user_type": "System User",
            }
        )
        user.insert(ignore_permissions=True)
        grant_roles(user.name, [role])
        return user.name

    def _set_user(self, role: str):
        email = self._make_user(role)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user(email)

    def test_seventeen_units_created(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()

        units = frappe.get_all("UOM", fields=["name", "uom_name", "symbol", "code"])
        self.assertEqual(len(units), 17)

        names = {u.name for u in units}
        for uom_name in self.EXPECTED_UNITS:
            with self.subTest(uom_name=uom_name):
                self.assertIn(uom_name, names)

    def test_codes_dk_011_96(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()

        kg_code = frappe.db.get_value("UOM", {"symbol": "кг"}, "code")
        g_code = frappe.db.get_value("UOM", {"symbol": "г"}, "code")
        m2_code = frappe.db.get_value("UOM", {"symbol": "м²"}, "code")
        hour_code = frappe.db.get_value("UOM", {"symbol": "год"}, "code")
        day_code = frappe.db.get_value("UOM", {"symbol": "доба"}, "code")

        self.assertEqual(kg_code, "166")
        self.assertEqual(g_code, "163")
        self.assertEqual(m2_code, "055")
        self.assertEqual(hour_code, "356")
        self.assertEqual(day_code, "359")

        for uom_name, expected in self.EXPECTED_UNITS.items():
            with self.subTest(uom_name=uom_name):
                actual_code = frappe.db.get_value("UOM", {"uom_name": uom_name}, "code")
                self.assertEqual(actual_code, expected["code"])

    def test_integer_units(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()

        for sym in ("шт", "пара", "комплект", "упаковка"):
            with self.subTest(symbol=sym):
                val = frappe.db.get_value("UOM", {"symbol": sym}, "is_integer")
                self.assertEqual(int(val or 0), 1)

        for sym in ("кг", "м", "год", "л", "доба"):
            with self.subTest(symbol=sym):
                val = frappe.db.get_value("UOM", {"symbol": sym}, "is_integer")
                self.assertEqual(int(val or 0), 0)

    def test_intl_symbols(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()

        expected_intl = {
            "шт": "PCE",
            "кг": "KGM",
            "м": "MTR",
            "л": "LTR",
            "год": "HUR",
        }
        for sym, expected_symbol in expected_intl.items():
            with self.subTest(symbol=sym):
                actual = frappe.db.get_value("UOM", {"symbol": sym}, "intl_symbol")
                self.assertEqual(actual, expected_symbol)

    def test_idempotent(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()
        ensure_predefined()

        units = frappe.get_all("UOM", fields=["name"])
        self.assertEqual(len(units), 17)

    def test_predefined_functions(self):
        from beeone_app.products.data_uom import ensure_predefined, hour, piece

        ensure_predefined()

        p_name = piece()
        self.assertIsInstance(p_name, str)
        p_doc = frappe.get_doc("UOM", p_name)
        self.assertEqual(p_doc.symbol, "шт")
        self.assertEqual(p_doc.uom_name, "штука")

        h_name = hour()
        self.assertIsInstance(h_name, str)
        h_doc = frappe.get_doc("UOM", h_name)
        self.assertEqual(h_doc.symbol, "год")
        self.assertEqual(h_doc.uom_name, "година")

    def test_predefined_mark_deletion_forbidden(self):
        from beeone_app.products.data_uom import ensure_predefined, hour, piece

        ensure_predefined()

        self._set_user("Керівник")

        p_doc = frappe.get_doc("UOM", piece())
        p_doc.disabled = 1
        with self.assertRaises(frappe.ValidationError) as ctx:
            p_doc.save()
        self.assertIn("Предвизначену одиницю „штука“ не можна позначити на видалення", str(ctx.exception))

        h_doc = frappe.get_doc("UOM", hour())
        h_doc.disabled = 1
        with self.assertRaises(frappe.ValidationError) as ctx:
            h_doc.save()
        self.assertIn("Предвизначену одиницю „година“ не можна позначити на видалення", str(ctx.exception))

    def test_predefined_delete_forbidden(self):
        from beeone_app.products.data_uom import ensure_predefined, hour, piece

        ensure_predefined()

        h_name = hour()
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc("UOM", h_name)
        self.assertTrue(frappe.db.exists("UOM", h_name))

        p_name = piece()
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc("UOM", p_name)
        self.assertTrue(frappe.db.exists("UOM", p_name))

    def test_predefined_code_editable(self):
        from beeone_app.products.data_uom import ensure_predefined, piece

        ensure_predefined()

        p_name = piece()
        p_doc = frappe.get_doc("UOM", p_name)
        orig_code = p_doc.code

        # Positive action: Бухгалтер can edit code of UOM
        self._set_user("Бухгалтер")
        doc_acc = frappe.get_doc("UOM", p_name)
        doc_acc.code = "797"
        doc_acc.save()
        self.assertEqual(frappe.db.get_value("UOM", p_name, "code"), "797")

        # Negative action: Комірник cannot edit existing units
        self._set_user("Комірник")
        doc_keeper = frappe.get_doc("UOM", p_name)
        doc_keeper.code = "798"
        with self.assertRaises(frappe.PermissionError):
            doc_keeper.save()

        # Revert back
        frappe.set_user("Administrator")
        doc_admin = frappe.get_doc("UOM", p_name)
        doc_admin.code = orig_code
        doc_admin.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("UOM", p_name, "code"), orig_code)

    def test_non_predefined_mark_allowed(self):
        from beeone_app.products.data_uom import ensure_predefined

        ensure_predefined()

        pair_name = frappe.db.get_value("UOM", {"symbol": "пара"}, "name")
        self.assertTrue(bool(pair_name))

        # Positive action: Керівник can mark non-predefined unit for deletion
        self._set_user("Керівник")
        doc = frappe.get_doc("UOM", pair_name)
        doc.disabled = 1
        doc.save()
        self.assertEqual(frappe.db.get_value("UOM", pair_name, "disabled"), 1)

        # Cleanup under Administrator
        frappe.set_user("Administrator")
        doc = frappe.get_doc("UOM", pair_name)
        doc.disabled = 0
        doc.save(ignore_permissions=True)

        # Negative action: Комірник cannot mark unit for deletion
        self._set_user("Комірник")
        doc_keeper = frappe.get_doc("UOM", pair_name)
        doc_keeper.disabled = 1
        with self.assertRaises(frappe.PermissionError):
            doc_keeper.save()
