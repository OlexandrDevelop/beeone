from datetime import date
import unittest
from unittest.mock import patch

try:
    import frappe
    try:
        from frappe.tests.utils import FrappeTestCase
    except (ImportError, ModuleNotFoundError):
        from frappe.tests import IntegrationTestCase as FrappeTestCase
except (ImportError, ModuleNotFoundError):
    frappe = None

    class FrappeTestCase(unittest.TestCase):
        pass

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    HiveFirmTestCase = None

_BaseClass = HiveFirmTestCase if HiveFirmTestCase is not None else FrappeTestCase

try:
    from beeone_app.core.document import HiveFirmDocument
except (ImportError, ModuleNotFoundError):
    HiveFirmDocument = None

try:
    from beeone_app.core.catalog import HiveFirmCatalog
except (ImportError, ModuleNotFoundError):
    HiveFirmCatalog = None

try:
    from beeone_app.core.balances import check_negative
except (ImportError, ModuleNotFoundError):
    check_negative = None


class TestFnd006Posting(_BaseClass):
    """Червоні тести для FND-006: Базові класи довідника і документа, проведення через регістри BeeOne."""

    TEST_STOCK_REGISTER = "HF Test Stock"
    TEST_MOVE_DOCTYPE = "HF Test Move"
    TEST_MOVE_ITEM_DOCTYPE = "HF Test Move Item"
    TEST_CATALOG_DOCTYPE = "HF Test Catalog"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if frappe is None:
            return
        cls._cleanup_test_records()
        cls._create_test_doctypes_and_registers()

    @classmethod
    def tearDownClass(cls):
        if frappe is not None:
            cls._cleanup_test_records()
            cls._cleanup_test_doctypes_and_registers()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        if frappe is None:
            return

        try:
            from frappe.beeone.registers import meta as reg_meta
            reg_meta.clear_cache()
        except Exception:
            pass

        try:
            from frappe.beeone import catalog_meta
            catalog_meta.clear_cache()
        except Exception:
            pass

        # Прив'язка динамічних контролерів на час тестів
        if HiveFirmDocument is not None:
            class _HFTestMoveController(HiveFirmDocument):
                def make_movements(self):
                    rows = []
                    if getattr(self, "items", None):
                        for row in self.items:
                            rows.append({
                                "item": row.item,
                                "warehouse": row.warehouse or "Main",
                                "qty": float(row.qty or 0),
                            })
                    if not rows and getattr(self, "item", None):
                        rows.append({
                            "item": self.item,
                            "warehouse": getattr(self, "warehouse", "Main") or "Main",
                            "qty": float(self.qty or 0),
                        })
                    return {TestFnd006Posting.TEST_STOCK_REGISTER: rows}

                def check_balances(self):
                    if check_negative is not None:
                        allow_fn = (lambda: True) if getattr(self, "allow_negative", False) else None
                        check_negative(
                            register=TestFnd006Posting.TEST_STOCK_REGISTER,
                            dimensions=["item", "warehouse"],
                            resource="qty",
                            message="Недостатньо залишку на складі",
                            allow=allow_fn,
                        )

            frappe.controllers.setdefault(frappe.local.site, {})[self.TEST_MOVE_DOCTYPE] = _HFTestMoveController

        if HiveFirmCatalog is not None:
            class _HFTestCatalogController(HiveFirmCatalog):
                pass

            frappe.controllers.setdefault(frappe.local.site, {})[self.TEST_CATALOG_DOCTYPE] = _HFTestCatalogController

    def tearDown(self):
        if frappe is not None:
            frappe.db.rollback()
        super().tearDown()

    @classmethod
    def _create_test_doctypes_and_registers(cls):
        """Створює тестовий регістр HF Test Stock, документ HF Test Move, та довідник HF Test Catalog."""
        # 1. DocType для регістру HF Test Stock
        if not frappe.db.exists("DocType", cls.TEST_STOCK_REGISTER):
            frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_STOCK_REGISTER,
                "module": "Core",
                "custom": 1,
                "fields": [
                    {"fieldname": "voucher_type", "label": "Voucher Type", "fieldtype": "Data"},
                    {"fieldname": "voucher_no", "label": "Voucher No", "fieldtype": "Data"},
                    {"fieldname": "line", "label": "Line", "fieldtype": "Int"},
                    {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date"},
                    {"fieldname": "posting_time", "label": "Posting Time", "fieldtype": "Time"},
                    {"fieldname": "item", "label": "Item", "fieldtype": "Data"},
                    {"fieldname": "warehouse", "label": "Warehouse", "fieldtype": "Data"},
                    {"fieldname": "qty", "label": "Qty", "fieldtype": "Float"},
                ],
                "permissions": [
                    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                ],
            }).insert(ignore_permissions=True)

        # 2. Register HF Test Stock (Accumulation: Balance; виміри item, warehouse; ресурс qty)
        if not frappe.db.exists("Register", cls.TEST_STOCK_REGISTER):
            frappe.get_doc({
                "doctype": "Register",
                "register_doctype": cls.TEST_STOCK_REGISTER,
                "register_kind": "Accumulation: Balance",
                "registrar_type_field": "voucher_type",
                "registrar_field": "voucher_no",
                "line_no_field": "line",
                "date_field": "posting_date",
                "time_field": "posting_time",
                "totals": "Monthly turnovers + current balance",
                "fields": [
                    {"doctype": "Register Field", "fieldname": "item", "role": "Dimension"},
                    {"doctype": "Register Field", "fieldname": "warehouse", "role": "Dimension"},
                    {"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
                ],
            }).insert(ignore_permissions=True)

        # 3. Дочірня таблиця HF Test Move Item
        if not frappe.db.exists("DocType", cls.TEST_MOVE_ITEM_DOCTYPE):
            frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_MOVE_ITEM_DOCTYPE,
                "module": "Core",
                "custom": 1,
                "istable": 1,
                "fields": [
                    {"fieldname": "item", "label": "Item", "fieldtype": "Data"},
                    {"fieldname": "warehouse", "label": "Warehouse", "fieldtype": "Data"},
                    {"fieldname": "qty", "label": "Qty", "fieldtype": "Float"},
                ],
            }).insert(ignore_permissions=True)

        # 4. DocType для документа HF Test Move
        if not frappe.db.exists("DocType", cls.TEST_MOVE_DOCTYPE):
            frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_MOVE_DOCTYPE,
                "module": "Core",
                "custom": 1,
                "is_submittable": 1,
                "fields": [
                    {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date"},
                    {"fieldname": "posting_time", "label": "Posting Time", "fieldtype": "Time"},
                    {"fieldname": "deletion_mark", "label": "Deletion Mark", "fieldtype": "Check"},
                    {"fieldname": "item", "label": "Item", "fieldtype": "Data"},
                    {"fieldname": "warehouse", "label": "Warehouse", "fieldtype": "Data"},
                    {"fieldname": "qty", "label": "Qty", "fieldtype": "Float"},
                    {"fieldname": "allow_negative", "label": "Allow Negative", "fieldtype": "Check"},
                    {
                        "fieldname": "items",
                        "label": "Items",
                        "fieldtype": "Table",
                        "options": cls.TEST_MOVE_ITEM_DOCTYPE,
                    },
                ],
                "permissions": [
                    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1, "delete": 1},
                ],
            }).insert(ignore_permissions=True)

        # 5. Document Movements для HF Test Move -> HF Test Stock
        if not frappe.db.exists("Document Movements", cls.TEST_MOVE_DOCTYPE):
            frappe.get_doc({
                "doctype": "Document Movements",
                "document_type": cls.TEST_MOVE_DOCTYPE,
                "registers": [
                    {"doctype": "Document Movements Register", "register": cls.TEST_STOCK_REGISTER},
                ],
            }).insert(ignore_permissions=True)

        # 6. DocType для довідника HF Test Catalog
        if not frappe.db.exists("DocType", cls.TEST_CATALOG_DOCTYPE):
            frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_CATALOG_DOCTYPE,
                "module": "Core",
                "custom": 1,
                "fields": [
                    {"fieldname": "title", "label": "Title", "fieldtype": "Data"},
                    {"fieldname": "predefined_id", "label": "Predefined ID", "fieldtype": "Data"},
                    {"fieldname": "deletion_mark", "label": "Deletion Mark", "fieldtype": "Check"},
                ],
                "permissions": [
                    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                ],
            }).insert(ignore_permissions=True)

        # 7. Catalog meta для HF Test Catalog
        if not frappe.db.exists("Catalog", cls.TEST_CATALOG_DOCTYPE):
            frappe.get_doc({
                "doctype": "Catalog",
                "name": cls.TEST_CATALOG_DOCTYPE,
                "catalog_doctype": cls.TEST_CATALOG_DOCTYPE,
                "predefined_field": "predefined_id",
            }).insert(ignore_permissions=True)

        frappe.db.commit()

        try:
            from frappe.beeone.registers import meta as reg_meta
            from frappe.beeone import catalog_meta
            reg_meta.clear_cache()
            catalog_meta.clear_cache()
        except Exception:
            pass

    @classmethod
    def _cleanup_test_records(cls):
        """Очищення тестових записів у таблицях."""
        if frappe is None:
            return
        for dt in [cls.TEST_MOVE_ITEM_DOCTYPE, cls.TEST_MOVE_DOCTYPE, cls.TEST_STOCK_REGISTER, cls.TEST_CATALOG_DOCTYPE]:
            if frappe.db.table_exists(dt):
                try:
                    frappe.db.delete(dt)
                except Exception:
                    pass
        if frappe.db.table_exists("Period Lock Role"):
            try:
                frappe.db.delete("Period Lock Role")
            except Exception:
                pass
        if frappe.db.table_exists("Period Lock"):
            try:
                frappe.db.delete("Period Lock")
            except Exception:
                pass
        try:
            frappe.db.commit()
        except Exception:
            pass

    @classmethod
    def _cleanup_test_doctypes_and_registers(cls):
        """Видаляє тестові DocType та налаштування метаданих."""
        if frappe is None:
            return
        if frappe.db.exists("Document Movements", cls.TEST_MOVE_DOCTYPE):
            try:
                frappe.delete_doc("Document Movements", cls.TEST_MOVE_DOCTYPE, force=True, ignore_permissions=True)
            except Exception:
                pass

        if frappe.db.exists("Register", cls.TEST_STOCK_REGISTER):
            try:
                frappe.delete_doc("Register", cls.TEST_STOCK_REGISTER, force=True, ignore_permissions=True)
            except Exception:
                pass

        if frappe.db.exists("Catalog", cls.TEST_CATALOG_DOCTYPE):
            try:
                frappe.delete_doc("Catalog", cls.TEST_CATALOG_DOCTYPE, force=True, ignore_permissions=True)
            except Exception:
                pass

        for dt in [cls.TEST_MOVE_DOCTYPE, cls.TEST_MOVE_ITEM_DOCTYPE, cls.TEST_STOCK_REGISTER, cls.TEST_CATALOG_DOCTYPE]:
            if frappe.db.exists("DocType", dt):
                try:
                    frappe.delete_doc("DocType", dt, force=True, ignore_permissions=True)
                except Exception:
                    pass

        try:
            frappe.db.commit()
        except Exception:
            pass

    def _require_document(self):
        if HiveFirmDocument is None:
            raise NotImplementedError("HiveFirmDocument is not implemented yet in beeone_app.core.document")
        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")
        return HiveFirmDocument

    def _require_catalog(self):
        if HiveFirmCatalog is None:
            raise NotImplementedError("HiveFirmCatalog is not implemented yet in beeone_app.core.catalog")
        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")
        return HiveFirmCatalog

    def _require_balances(self):
        if check_negative is None:
            raise NotImplementedError("check_negative is not implemented yet in beeone_app.core.balances")
        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")
        return check_negative

    # --- 1. test_submit_writes_movements ---
    def test_submit_writes_movements(self):
        """test_submit_writes_movements — рухи з make_movements() записані в регістр з реєстратором документа."""
        self._require_document()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item 1",
            "warehouse": "Main",
            "qty": 20.0,
        }).insert(ignore_permissions=True)

        doc.submit()

        self.assertEqual(doc.docstatus, 1, "Документ має бути проведений (docstatus == 1)")

        rows = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc.name},
            fields=["voucher_type", "voucher_no", "item", "warehouse", "qty"],
        )
        self.assertEqual(len(rows), 1, "Має бути записаний рівно один рядок руху")
        self.assertEqual(rows[0].voucher_type, self.TEST_MOVE_DOCTYPE)
        self.assertEqual(rows[0].voucher_no, doc.name)
        self.assertEqual(rows[0].item, "Item 1")
        self.assertEqual(rows[0].warehouse, "Main")
        self.assertEqual(rows[0].qty, 20.0)

    # --- 2. test_cancel_removes_movements ---
    def test_cancel_removes_movements(self):
        """test_cancel_removes_movements — скасування проведення видаляє рухи з регістру."""
        self._require_document()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Cancel",
            "warehouse": "Main",
            "qty": 15.0,
        }).insert(ignore_permissions=True)

        doc.submit()

        rows = frappe.get_all(self.TEST_STOCK_REGISTER, filters={"voucher_no": doc.name})
        self.assertTrue(len(rows) > 0, "Рухи мають бути присутні після проведення")

        doc.cancel()
        self.assertEqual(doc.docstatus, 2, "Документ має бути скасований (docstatus == 2)")

        rows_after = frappe.get_all(self.TEST_STOCK_REGISTER, filters={"voucher_no": doc.name})
        self.assertEqual(len(rows_after), 0, "Після скасування проведення рухи мають бути видалені")

    # --- 3. test_repost_replaces_movements ---
    def test_repost_replaces_movements(self):
        """test_repost_replaces_movements — редагування проведеного (зміна кількості) замінює рухи на місці."""
        self._require_document()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Repost",
            "warehouse": "Main",
            "qty": 10.0,
        }).insert(ignore_permissions=True)

        doc.submit()

        rows_initial = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc.name},
            fields=["qty"],
        )
        self.assertEqual(len(rows_initial), 1)
        self.assertEqual(rows_initial[0].qty, 10.0)

        # Редагуємо проведений документ
        doc.qty = 35.0
        if hasattr(doc, "repost"):
            doc.repost()
        else:
            from frappe.beeone.registers.posting import repost
            repost(doc)

        self.assertEqual(doc.docstatus, 1, "Документ має залишатися проведеним")

        rows_updated = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc.name},
            fields=["qty"],
        )
        self.assertEqual(len(rows_updated), 1, "Рухи мають бути замінені на місці, а не додані")
        self.assertEqual(rows_updated[0].qty, 35.0, "Кількість у русі має відповідати новому значенню")

    # --- 4. test_zero_rows_skipped ---
    def test_zero_rows_skipped(self):
        """test_zero_rows_skipped — рядок з qty = 0 не пишеться."""
        self._require_document()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "items": [
                {"item": "Item NonZero", "warehouse": "Main", "qty": 12.0},
                {"item": "Item Zero", "warehouse": "Main", "qty": 0.0},
            ],
        }).insert(ignore_permissions=True)

        doc.submit()

        rows = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc.name},
            fields=["item", "qty"],
        )
        self.assertEqual(len(rows), 1, "Рядок з qty = 0 має бути пропущений")
        self.assertEqual(rows[0].item, "Item NonZero")
        self.assertEqual(rows[0].qty, 12.0)

    # --- 5. test_negative_balance_rejected ---
    def test_negative_balance_rejected(self):
        """test_negative_balance_rejected — списання більше залишку → помилка з повідомленням регістру, рухів немає."""
        self._require_document()
        self._require_balances()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Overdraft",
            "warehouse": "Main",
            "qty": -50.0,
            "allow_negative": 0,
        }).insert(ignore_permissions=True)

        with self.assertRaises(frappe.ValidationError) as cm:
            doc.submit()

        err_msg = str(cm.exception)
        self.assertTrue(
            "Недостатньо залишку" in err_msg or "negative" in err_msg.lower(),
            f"Очікувалось повідомлення про недостатність залишку, отримано: {err_msg}",
        )

        rows = frappe.get_all(self.TEST_STOCK_REGISTER, filters={"voucher_no": doc.name})
        self.assertEqual(len(rows), 0, "При відхиленні проведення рухів у регістрі не повинно бути")

    # --- 6. test_negative_balance_allowed ---
    def test_negative_balance_allowed(self):
        """test_negative_balance_allowed — з allow, що повертає істину, документ проводиться."""
        self._require_document()
        self._require_balances()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item AllowedNegative",
            "warehouse": "Main",
            "qty": -25.0,
            "allow_negative": 1,
        }).insert(ignore_permissions=True)

        doc.submit()

        self.assertEqual(doc.docstatus, 1, "Документ має успішно провестися з дозволом на від'ємний залишок")

        rows = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc.name},
            fields=["item", "qty"],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].qty, -25.0)

    # --- 7. test_only_changed_keys_checked ---
    def test_only_changed_keys_checked(self):
        """test_only_changed_keys_checked — від'ємний залишок іншого товару, якого документ не змінює, не блокує проведення."""
        self._require_document()
        self._require_balances()

        # 1. Створюємо від'ємний залишок для іншого товару Item Other
        doc_other = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Other Deficit",
            "warehouse": "Main",
            "qty": -100.0,
            "allow_negative": 1,
        }).insert(ignore_permissions=True)
        doc_other.submit()

        # 2. Створюємо документ для іншого товару Item Independent з додатним рухом
        doc_indep = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Independent",
            "warehouse": "Main",
            "qty": 30.0,
            "allow_negative": 0,
        }).insert(ignore_permissions=True)

        # Проведення doc_indep не повинно блокуватися від'ємним залишком Item Other Deficit
        doc_indep.submit()

        self.assertEqual(doc_indep.docstatus, 1, "Документ має провестися, оскільки він не змінював товар з дефіцитом")
        rows = frappe.get_all(
            self.TEST_STOCK_REGISTER,
            filters={"voucher_no": doc_indep.name},
            fields=["item", "qty"],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].item, "Item Independent")

    # --- 8. test_period_lock_blocks_posting ---
    def test_period_lock_blocks_posting(self):
        """test_period_lock_blocks_posting — документ з датою до дати заборони не проводиться."""
        self._require_document()

        # Встановлюємо дату заборони редагування на 2026-03-31
        lock_doc = frappe.get_doc({
            "doctype": "Period Lock",
            "lock_date": "2026-03-31",
        }).insert(ignore_permissions=True)

        try:
            # Документ з датою 2026-03-15 (до дати заборони)
            doc_locked = frappe.get_doc({
                "doctype": self.TEST_MOVE_DOCTYPE,
                "posting_date": "2026-03-15",
                "item": "Item Locked",
                "warehouse": "Main",
                "qty": 10.0,
            }).insert(ignore_permissions=True)

            with self.assertRaises(frappe.ValidationError):
                doc_locked.submit()

            rows = frappe.get_all(self.TEST_STOCK_REGISTER, filters={"voucher_no": doc_locked.name})
            self.assertEqual(len(rows), 0, "Рухи не повинні записуватися для заблокованого періоду")

            # Документ з датою 2026-04-05 (після дати заборони) має успішно провестися
            doc_open = frappe.get_doc({
                "doctype": self.TEST_MOVE_DOCTYPE,
                "posting_date": "2026-04-05",
                "item": "Item Open",
                "warehouse": "Main",
                "qty": 10.0,
            }).insert(ignore_permissions=True)
            doc_open.submit()
            self.assertEqual(doc_open.docstatus, 1)

        finally:
            frappe.delete_doc("Period Lock", lock_doc.name, force=True, ignore_permissions=True)

    # --- 9. test_marked_document_not_posted ---
    def test_marked_document_not_posted(self):
        """test_marked_document_not_posted — «Документ позначено на видалення»."""
        self._require_document()

        doc = frappe.get_doc({
            "doctype": self.TEST_MOVE_DOCTYPE,
            "posting_date": "2026-04-10",
            "item": "Item Marked",
            "warehouse": "Main",
            "qty": 10.0,
            "deletion_mark": 1,
        }).insert(ignore_permissions=True)

        with self.assertRaises(frappe.ValidationError) as cm:
            doc.submit()

        err_msg = str(cm.exception)
        translated = frappe._("Документ позначено на видалення", lang="uk") if hasattr(frappe, "_") else ""
        self.assertTrue(
            "Документ позначено на видалення" in err_msg or (translated and translated in err_msg),
            f"Очікувалось повідомлення 'Документ позначено на видалення', отримано: {err_msg}",
        )

        rows = frappe.get_all(self.TEST_STOCK_REGISTER, filters={"voucher_no": doc.name})
        self.assertEqual(len(rows), 0, "Позначений на видалення документ не повинен формувати рухів")

    # --- 10. test_catalog_predefined_protection ---
    def test_catalog_predefined_protection(self):
        """test_catalog_predefined_protection — предвизначений елемент не можна позначити на видалення або змінити predefined_id."""
        self._require_catalog()

        cat = frappe.get_doc({
            "doctype": self.TEST_CATALOG_DOCTYPE,
            "title": "Predefined Element",
            "predefined_id": "PRE_FIXED",
            "deletion_mark": 0,
        }).insert(ignore_permissions=True)

        # Спроба встановити deletion_mark = 1 для предвизначеного елемента
        cat.deletion_mark = 1
        with self.assertRaises(frappe.ValidationError) as cm:
            cat.save(ignore_permissions=True)

        err_msg = str(cm.exception)
        self.assertTrue(
            "Предвизначений елемент не можна позначити на видалення" in err_msg
            or "predefined" in err_msg.lower(),
            f"Очікувалась заборона позначки предвизначеного елемента, отримано: {err_msg}",
        )

        # Спроба змінити значення predefined_id
        cat.reload()
        cat.predefined_id = "NEW_ID"
        with self.assertRaises(frappe.ValidationError):
            cat.save(ignore_permissions=True)

    # --- 11. test_catalog_deletion_mark ---
    def test_catalog_deletion_mark(self):
        """test_catalog_deletion_mark — звичайний елемент довідника можна позначити на видалення."""
        self._require_catalog()

        cat = frappe.get_doc({
            "doctype": self.TEST_CATALOG_DOCTYPE,
            "title": "Custom Element",
            "predefined_id": "",
            "deletion_mark": 0,
        }).insert(ignore_permissions=True)

        cat.deletion_mark = 1
        cat.save(ignore_permissions=True)
        cat.reload()

        self.assertEqual(cat.deletion_mark, 1, "deletion_mark має успішно зберегтися зі значенням 1")
