import frappe
from beeone_app.tests.base import desk_names
from frappe.tests.utils import FrappeTestCase


class TestUOMStructure(FrappeTestCase):
    module = "Products"

    def test_doctype_fields(self):
        meta = frappe.get_meta("UOM")
        fields = {field.fieldname: field for field in meta.fields}

        expected = {
            "code": ("Data", 3, 0),
            "uom_name": ("Data", 50, 1),
            "symbol": ("Data", 10, 1),
            "intl_symbol": ("Data", 10, 0),
            "is_integer": ("Check", None, 0),
            "comment": ("Text", None, 0),
            "disabled": ("Check", None, 0),
        }
        for fieldname, (fieldtype, length, required) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                field = fields[fieldname]
                self.assertEqual(field.fieldtype, fieldtype)
                if length is not None:
                    self.assertEqual(field.length, length)
                self.assertEqual(field.reqd, required)

        self.assertNotIn("deletion_mark", fields)
        self.assertFalse(any(field.fieldtype == "Table" for field in meta.fields))
        self.assertEqual(meta.module, "Products")
        self.assertEqual(meta.autoname, "field:uom_name")
        self.assertEqual(meta.title_field, "symbol")
        self.assertEqual(meta.search_fields, "code,uom_name,symbol")

    def test_base_class_and_title(self):
        from beeone_app.products.doctype.uom.uom import UOM

        self.assertIn("HiveFirmCatalog", {base.__name__ for base in UOM.__mro__})
        doc = frappe.get_doc({"doctype": "UOM", "uom_name": "кілограм", "symbol": "кг"})
        self.assertEqual(doc.get_title(), "кг")

    def test_not_hierarchical(self):
        fields = {field.fieldname for field in frappe.get_meta("UOM").fields}
        self.assertNotIn("is_group", fields)
        self.assertNotIn("parent_uom", fields)

    def _make_user(self, role):
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": f"uom-{frappe.generate_hash(length=12)}@example.test",
                "first_name": "UOM test", "last_name": "Test",
                "user_type": "System User",
                "roles": [{"role": role}],
            }
        )
        user.insert(ignore_permissions=True)
        return user.name

    def _set_user(self, role):
        email = self._make_user(role)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user(email)

    def _make_existing_uom(self):
        doc = frappe.get_doc(
            {
                "doctype": "UOM",
                "uom_name": f"test unit {frappe.generate_hash(length=8)}",
                "symbol": f"u{frappe.generate_hash(length=6)}",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc

    def test_permissions_keeper_can_create_not_write(self):
        existing = self._make_existing_uom()
        self._set_user("Комірник")

        created = frappe.get_doc(
            {
                "doctype": "UOM",
                "uom_name": f"new unit {frappe.generate_hash(length=8)}",
                "symbol": f"n{frappe.generate_hash(length=6)}",
            }
        )
        created.insert()

        existing.comment = "changed by keeper"
        with self.assertRaises(frappe.PermissionError):
            existing.save()

    def test_permissions_head_marks_deletion(self):
        doc = self._make_existing_uom()
        self._set_user("Керівник")

        doc.disabled = 1
        doc.save()
        self.assertEqual(doc.disabled, 1)

    def test_permissions_accountant_can_write(self):
        doc = self._make_existing_uom()
        self._set_user("Бухгалтер")

        doc.code = "731"
        doc.save()
        self.assertEqual(frappe.db.get_value("UOM", doc.name, "code"), "731")

    def test_other_roles_read_only(self):
        self._make_existing_uom()
        self._set_user("Касир")

        self.assertTrue(frappe.get_all("UOM", pluck="name"))
        doc = frappe.get_doc(
            {
                "doctype": "UOM",
                "uom_name": f"cashier unit {frappe.generate_hash(length=8)}",
                "symbol": f"c{frappe.generate_hash(length=6)}",
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()

    def test_list_columns_configured(self):
        meta = frappe.get_meta("UOM")
        fields = {field.fieldname: field for field in meta.fields}
        expected_labels = {
            "code": "Код",
            "uom_name": "Найменування",
            "symbol": "Скорочення",
            "intl_symbol": "Міжнародне скорочення",
            "is_integer": "Лише цілі кількості",
        }
        for fieldname, label in expected_labels.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].label, label)
                self.assertTrue(fields[fieldname].in_list_view)
        self.assertEqual(meta.sort_field, "uom_name")

    def test_desk_registered(self):
        from beeone_app.products import platform

        self.assertIn("UOM", desk_names(platform.DESK["inventory"]))

    def test_factory_makes_unique_uom(self):
        from beeone_app.tests.factories.products import make_uom

        first = make_uom()
        second = make_uom()
        self.assertNotEqual(first.uom_name, second.uom_name)
        self.assertNotEqual(first.symbol, second.symbol)
