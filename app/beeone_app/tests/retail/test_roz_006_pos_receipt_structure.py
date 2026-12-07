# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Contract tests for DocType POS Receipt and its tables (ROZ-006).

Single source of truth: docs/роздріб/чек.md
Sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права.

Task specification vs docs:
- the specification and the docs both name the role «Бухгалтер»; the application role of an accountant is
  «Бухгалтер-обліковець», so the reading right is checked for that role.
- names are unique in the whole database: numbering rules are made for a fresh register with a prefix that starts
  with «Ч» and has a random tail; the checks are on the prefix and on the counter, not on fixed names.
- the specification writes the numbers as «Ч…-1», «Ч…-2»; the platform numbering gives «<prefix>-<yy>-<8 digits>»,
  so the counter is the trailing integer.
- the Select `vat_taxation` has no common enumeration yet (Customer Order, Service Act keep their own options):
  Select or Data(40) is accepted.
- `receipt_uid` is «автоматично» in the docs: the controller fills it when it is empty.
- the right «Касир» → «скасування чернеток своєї зміни», the checks of the docs, totals, fiscalization and movements
  belong to ROZ-070…ROZ-090 and are not tested here.
"""

import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase, desk_names

DOCTYPE = "POS Receipt"
ITEM_DT = "POS Receipt Item"
SERIAL_DT = "POS Receipt Serial"
PAYMENT_DT = "POS Receipt Payment"
ACCOUNTANT = "Бухгалтер-обліковець"
CASHIER = "Касир"
HEAD = "Керівник"
ADMIN = "Адміністратор"

# fieldname -> (fieldtype, options or None, length or None, reqd)
HEADER = {
    "posting_date": ("Date", None, None, True),
    "posting_time": ("Time", None, None, True),
    "receipt_uid": ("Data", None, 36, True),
    "organization": ("Link", "Organization", None, True),
    "pos_register": ("Link", "POS Register", None, True),
    "shift": ("Link", "POS Shift", None, True),
    "store": ("Link", "Business Unit", None, True),
    "warehouse": ("Link", "Business Unit", None, True),
    "cashier": ("Link", "User", None, True),
    "receipt_status": ("Select", None, None, True),
    "counterparty": ("Link", "Counterparty", None, True),
    "contract": ("Link", "Counterparty Contract", None, True),
    "discount_card": ("Link", "Discount Card", None, False),
    "price_type": ("Link", "Price Type", None, True),
    "currency": ("Link", "Currency", None, True),
    "amount_includes_vat": ("Check", None, None, False),
    "business_line": ("Link", "Business Line", None, True),
    "acquiring_contract": ("Link", "Acquiring Terminal", None, False),
    "fiscal_code": ("Data", None, 40, False),
    "fiscal_datetime": ("Datetime", None, None, False),
    "fiscal_qr": ("Data", None, 250, False),
    "fiscal_mode": ("Select", None, None, True),
    "provider_message": ("Text", None, None, False),
    "receipt_email": ("Data", None, 100, False),
    "cash_received": ("Currency", None, None, False),
    "change": ("Currency", None, None, False),
    "document_amount": ("Currency", None, None, False),
    "vat_amount": ("Currency", None, None, False),
    "discount_amount": ("Currency", None, None, False),
    "retail_report": ("Data", None, 140, False),
    "comment": ("Text", None, None, False),
    "deletion_mark": ("Check", None, None, False),
}

INVENTORY = {
    "item": ("Link", "Item", None, True),
    "item_variant": ("Link", "Item Variant", None, False),
    "batch": ("Link", "Item Batch", None, False),
    "barcode": ("Data", None, 50, False),
    "qty": ("Float", None, None, True),
    "uom": ("Link", "UOM", None, True),
    "conversion_factor": ("Float", None, None, False),
    "price": ("Currency", None, None, True),
    "discount_percent": ("Percent", None, None, False),
    "discount_amount": ("Currency", None, None, False),
    "amount": ("Currency", None, None, True),
    "vat_rate": ("Link", "VAT Rate", None, True),
    "vat_amount": ("Currency", None, None, True),
    "total": ("Currency", None, None, True),
    "auto_discount": ("Link", "Automatic Discount", None, False),
}

SERIALS = {
    "inventory_row": ("Int", None, None, True),
    "serial_number": ("Link", "Serial Number", None, True),
}

PAYMENTS = {
    "payment_kind": ("Select", None, None, True),
    "amount": ("Currency", None, None, True),
    "auth_code": ("Data", None, 20, False),
    "rrn": ("Data", None, 20, False),
    "card_mask": ("Data", None, 19, False),
}


def _check_fields(case, meta, expected):
    for fieldname, (fieldtype, options, length, reqd) in expected.items():
        field = meta.get_field(fieldname)
        case.assertIsNotNone(field, f"{meta.name}: field '{fieldname}' must exist")
        case.assertEqual(field.fieldtype, fieldtype, f"{meta.name}.{fieldname} must be {fieldtype}")
        case.assertEqual(bool(field.reqd), reqd, f"{meta.name}.{fieldname} reqd must be {reqd}")
        if options:
            case.assertEqual(field.options, options, f"{meta.name}.{fieldname} must link to {options}")
        if length is not None:
            case.assertEqual(int(field.length or 0), length, f"{meta.name}.{fieldname} length must be {length}")


class TestRoz006PosReceiptStructure(BeeOneTestCase):
    """POS Receipt: structure, tables, numbering, rights, RLS, factories, platform."""

    def setUp(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        super().setUp()
        # the store and the register of a receipt need «Роздрібна торгівля», the contracts «Облік у валютах» (KOM-010)
        make_beeone_settings(use_retail=1, use_multi_currency=1)

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _meta(self, doctype=DOCTYPE):
        self.assertTrue(frappe.db.exists("DocType", doctype), f"DocType '{doctype}' must exist")
        return frappe.get_meta(doctype)

    def _factory(self, name, **values):
        try:
            module = importlib.import_module("beeone_app.tests.factories.retail")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"beeone_app.tests.factories.retail is not importable: {exc}")
        factory = getattr(module, name, None)
        if factory is None:
            self.fail(f"Factory {name} is not implemented in beeone_app.tests.factories.retail")
        return factory(**values)

    def _ensure_role(self, role: str):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)

    def _permissions(self):
        path = self._app_root() / "retail" / "doctype" / "pos_receipt" / "pos_receipt.json"
        self.assertTrue(path.is_file(), f"{path} must exist")
        data = json.loads(path.read_text(encoding="utf-8"))
        return data, {p["role"]: p for p in data.get("permissions", []) if p.get("role") and not int(p.get("permlevel") or 0)}

    def _copy(self, source):
        """A new unsaved receipt with the data of `source`; the identifier is left for the controller."""
        doc = frappe.copy_doc(source, ignore_no_copy=False)
        doc.docstatus = 0
        doc.receipt_uid = None
        doc.receipt_status = None
        doc.fiscal_code = None
        return doc

    def _allow_register(self, register, user=None):
        frappe.get_doc(
            {"doctype": "User Permission", "user": user or frappe.session.user, "allow": "POS Register", "for_value": register}
        ).insert(ignore_permissions=True)

    def _numbering(self, register, prefix):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=register,
            scope_field="pos_register",
            date_field="posting_date",
            prefix=prefix,
            digits=8,
            scope_chars=0,
            reset="yearly",
        )

    # ---------------------------------------------------------------- structure

    def test_header_fields(self):
        meta = self._meta()
        self.assertEqual(str(meta.module).strip().lower(), "retail")
        # the number is the title: no title_field (d56404e9, «name» as title_field broke a fresh install)
        self.assertEqual(meta.title_field, "number")  # T-2739
        self.assertFalse(meta.istable)
        _check_fields(self, meta, HEADER)
        uid = meta.get_field("receipt_uid")
        self.assertTrue(uid.unique, "receipt_uid must be unique")
        self.assertTrue(uid.read_only, "receipt_uid is assigned automatically")
        taxation = meta.get_field("vat_taxation")
        self.assertIsNotNone(taxation, "vat_taxation must exist")
        self.assertIn(taxation.fieldtype, ("Select", "Data"))
        self.assertTrue(taxation.reqd)
        if taxation.fieldtype == "Data":
            self.assertEqual(int(taxation.length or 0), 40)

    def test_select_options(self):
        from beeone_app.retail.enums import FISCAL_MODE, RECEIPT_STATUS

        meta = self._meta()
        for fieldname, enum in (("receipt_status", RECEIPT_STATUS), ("fiscal_mode", FISCAL_MODE)):
            options = [o.strip() for o in (meta.get_field(fieldname).options or "").split("\n") if o.strip()]
            self.assertEqual(options, [key for key, _label in enum], f"{fieldname} options")
        self.assertEqual(meta.get_field("receipt_status").default, "draft")
        self.assertEqual(meta.get_field("fiscal_mode").default, "online")
        self.assertEqual(str(meta.get_field("amount_includes_vat").default), "1")

    def test_child_table_fields(self):
        meta = self._meta()
        for fieldname, doctype in (("inventory", ITEM_DT), ("serial_numbers", SERIAL_DT), ("payments", PAYMENT_DT)):
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, f"table '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, "Table")
            self.assertEqual(field.options, doctype)

    def test_inventory_columns(self):
        meta = self._meta(ITEM_DT)
        self.assertTrue(meta.istable)
        _check_fields(self, meta, INVENTORY)
        self.assertEqual(int(meta.get_field("qty").precision or 0), 3)
        self.assertEqual(meta.get_field("discount_percent").fieldtype, "Percent")
        self.assertEqual(meta.get_field("vat_rate").options, "VAT Rate")

    def test_serial_and_payment_columns(self):
        serials = self._meta(SERIAL_DT)
        self.assertTrue(serials.istable)
        _check_fields(self, serials, SERIALS)
        payments = self._meta(PAYMENT_DT)
        self.assertTrue(payments.istable)
        _check_fields(self, payments, PAYMENTS)
        from beeone_app.retail.enums import PAYMENT_KIND

        options = [o.strip() for o in (payments.get_field("payment_kind").options or "").split("\n") if o.strip()]
        self.assertEqual(options, [key for key, _label in PAYMENT_KIND])

    def test_submittable_with_deletion_mark(self):
        meta = self._meta()
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertIsNotNone(meta.get_field("deletion_mark"))
        self.assertEqual(meta.get_field("deletion_mark").fieldtype, "Check")

    def test_controller_class(self):
        from beeone_app.core.document import BeeOneDocument

        try:
            module = importlib.import_module("beeone_app.retail.doctype.pos_receipt.pos_receipt")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"controller module is not implemented: {exc}")
        controller = getattr(module, "POSReceipt", None)
        self.assertIsNotNone(controller, "class POSReceipt must exist")
        self.assertTrue(issubclass(controller, BeeOneDocument))

    def test_permissions_configuration(self):
        data, by_role = self._permissions()
        self.assertEqual(data.get("autoname"), "numbering")
        self.assertEqual(int(data.get("track_changes") or 0), 0, "the change log is not switched on")
        for role in (CASHIER, HEAD):
            for right in ("read", "create", "write", "submit", "cancel"):
                self.assertTrue(by_role.get(role, {}).get(right), f"{role} must have {right}")
        self.assertTrue(by_role.get(ACCOUNTANT, {}).get("read"), f"{ACCOUNTANT} must read")
        for right in ("write", "create", "submit", "cancel", "delete"):
            self.assertFalse(by_role[ACCOUNTANT].get(right), f"{ACCOUNTANT} must not {right}")
        for right in ("read", "write"):
            self.assertTrue(by_role.get(ADMIN, {}).get(right), f"{ADMIN} must have {right}")

    # ---------------------------------------------------------------- behavior in practice

    def test_default_status_draft_and_mode_online(self):
        source = self._factory("make_pos_receipt")
        doc = self._copy(source)
        doc.receipt_status = None
        doc.fiscal_mode = None
        doc.amount_includes_vat = None
        doc.insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual(doc.receipt_status, "draft")
        self.assertEqual(doc.fiscal_mode, "online")
        self.assertEqual(int(doc.amount_includes_vat), 1)
        self.assertEqual(int(doc.deletion_mark or 0), 0)
        self.assertEqual(doc.docstatus, 0)

    def test_receipt_uid_assigned_and_unique(self):
        source = self._factory("make_pos_receipt")
        other = self._factory("make_pos_receipt")
        self.assertTrue(source.receipt_uid)
        self.assertLessEqual(len(source.receipt_uid), 36)
        self.assertNotEqual(source.receipt_uid, other.receipt_uid)
        duplicate = self._copy(source)
        duplicate.receipt_uid = source.receipt_uid
        with self.assertRaises(frappe.UniqueValidationError):
            duplicate.insert(ignore_permissions=True)

    def test_required_fields_enforced(self):
        source = self._factory("make_pos_receipt")
        for omitted in ("shift", "pos_register", "cashier", "counterparty", "contract", "price_type", "currency", "business_line"):
            with self.subTest(omitted=omitted):
                doc = self._copy(source)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_numbering_prefix_per_register(self):
        from beeone_app.tests.factories import make_tag
        from beeone_app.tests.factories.company import make_organization, make_user
        from beeone_app.tests.factories.retail import make_pos_register, make_pos_shift

        organization = make_organization().name
        user = make_user(roles=[CASHIER]).name
        first_register = make_pos_register(organization=organization, cashiers=[{"user": user}]).name
        second_register = make_pos_register(organization=organization, cashiers=[{"user": user}]).name
        prefix_a = "Ч" + make_tag(3, "АБВГДЕЖ")
        prefix_b = "Ч" + make_tag(3, "ИКЛМНОП")
        self._numbering(first_register, prefix_a)
        self._numbering(second_register, prefix_b)
        shift_a = make_pos_shift(pos_register=first_register, cashier=user)
        shift_b = make_pos_shift(pos_register=second_register, cashier=user)
        one = self._factory("make_pos_receipt", shift=shift_a.name)
        two = self._factory("make_pos_receipt", shift=shift_a.name)
        other = self._factory("make_pos_receipt", shift=shift_b.name)
        self.assertEqual(one.pos_register, first_register)
        self.assertEqual(other.pos_register, second_register)
        for doc, prefix in ((one, prefix_a), (two, prefix_a), (other, prefix_b)):
            self.assertTrue(doc.name.startswith(prefix), doc.name)
            self.assertLessEqual(len(doc.name), 20)
        counter = lambda doc: int(doc.number.rsplit("-", 1)[-1])  # T-2739: «Ч…-00000001», ідентифікатор — номер і рік
        self.assertEqual(counter(two), counter(one) + 1)
        self.assertEqual(counter(other), counter(one), "another register has its own counter")

    def test_roles(self):
        self._ensure_role(CASHIER)
        self._ensure_role(ACCOUNTANT)
        source = self._factory("make_pos_receipt")
        foreign = self._factory("make_pos_receipt")
        with self.as_user([CASHIER]):
            self._allow_register(source.pos_register)
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = self._copy(source)
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)
            doc.comment = "Чек " + frappe.generate_hash(length=6)
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)
        with self.as_user([ACCOUNTANT]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(accountant=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                self._copy(source).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "Чек " + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_head_full_rights(self):
        self._ensure_role(HEAD)
        source = self._factory("make_pos_receipt")
        with self.as_user([HEAD]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=source.name))
            doc = self._copy(source)
            doc.insert()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)
            doc.reload()
            doc.cancel()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

    def test_cashier_rls_by_register(self):
        self._ensure_role(CASHIER)
        mine = self._factory("make_pos_receipt")
        foreign = self._factory("make_pos_receipt")
        self.assertNotEqual(mine.pos_register, foreign.pos_register)
        with self.as_user([CASHIER]):
            self._allow_register(mine.pos_register)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=mine.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            names = frappe.get_list(DOCTYPE, pluck="name", limit_page_length=0)
            self.assertIn(mine.name, names)
            self.assertNotIn(foreign.name, names)

    # ---------------------------------------------------------------- factories

    def test_factories(self):
        receipt = self._factory("make_pos_receipt")
        self.assertTrue(frappe.db.exists(DOCTYPE, receipt.name))
        self.assertEqual(receipt.docstatus, 0)
        self.assertEqual(receipt.receipt_status, "draft")
        self.assertEqual(len(receipt.inventory), 1)
        self.assertEqual(len(receipt.payments), 1)
        self.assertEqual(receipt.payments[0].payment_kind, "cash")
        shift = frappe.get_doc("POS Shift", receipt.shift)
        self.assertEqual(shift.shift_state, "open")
        self.assertEqual(receipt.pos_register, shift.pos_register)
        register = frappe.get_doc("POS Register", receipt.pos_register)
        self.assertEqual(receipt.store, register.store)
        self.assertEqual(receipt.organization, register.organization)
        self.assertNotEqual(receipt.name, self._factory("make_pos_receipt").name)
        fiscalized = self._factory("make_fiscalized_pos_receipt")
        fiscalized.reload()
        self.assertEqual(fiscalized.docstatus, 1)
        self.assertEqual(fiscalized.receipt_status, "fiscalized")
        self.assertEqual(fiscalized.fiscal_code, "EMU-0001-1-00001")

    def test_factory_overrides(self):
        receipt = self._factory("make_pos_receipt", comment="Коментар чека")
        self.assertEqual(receipt.comment, "Коментар чека")

    # ---------------------------------------------------------------- platform and translations

    def test_posted_editable_registered(self):
        platform = importlib.import_module("beeone_app.retail.platform")
        self.assertIn(DOCTYPE, getattr(platform, "POSTED_EDITABLE", []))
        rule = platform.POSTED_EDITABLE
        if isinstance(rule, dict):
            self.assertEqual(list(rule[DOCTYPE]), ["comment"])
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())

    def test_desk_registered(self):
        platform = importlib.import_module("beeone_app.retail.platform")
        desk = platform.DESK
        # T-1328: the DESK sections are keyed by the section id
        self.assertIn(DOCTYPE, desk_names(desk.get("retail", [])))
        for earlier in ("Fiscal Device Setting", "POS Register", "POS Shift"):
            self.assertIn(earlier, desk_names(desk.get("retail", [])), "the earlier registration stays")
        self.assertNotIn(DOCTYPE, getattr(platform, "CHANGE_LOG", []))

    def test_translations(self):
        import csv

        path = self._app_root() / "retail" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            translations = {row[0].strip(): row[1].strip() for row in csv.reader(f) if len(row) >= 2 and row[0].strip()}
        missing = []
        for doctype in (DOCTYPE, ITEM_DT, SERIAL_DT, PAYMENT_DT):
            meta = self._meta(doctype)
            if not translations.get(doctype):
                missing.append(doctype)
            for field in meta.fields:
                if field.label and not translations.get(field.label):
                    missing.append(f"{doctype}.{field.label}")
        self.assertEqual(missing, [], f"uk.csv must translate: {missing}")
