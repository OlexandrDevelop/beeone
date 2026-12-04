# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ROZ-005: Register «POS Cash Register» (Accumulation: Balance) — structure and negative control.

Single source of truth: docs/роздріб/регістр-гроші-в-касах-рро.md («Структура», «Контроль», «Підсумки та продуктивність»).

Task specification vs docs / choices of the tests:
- the control is called as `beeone_app.retail.balances.check_pos_cash(doc, rows)`, `rows` being the list of the rows
  of the document for this register; a helper submittable registrar calls it from `check_balances`, as the posting
  tasks of the real documents will. The documents themselves (Receipt, Return, Cash Movement) are other tasks.
- the exception for the administrator is `beeone_app.retail.balances.allow()` (no arguments, depends on the session
  user); the role is «Адміністратор». «Керівник» stands for a user with the right to post with a negative balance.
- the «code» of the register in the Activity Log text is the name of the POS Register document.
"""

import csv
import json
from pathlib import Path

import frappe
from frappe.utils import flt

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "POS Cash Register"
REGISTRAR = "HF Test POS Cash Doc"
ROW = "HF Test POS Cash Doc Row"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "retail" / "doctype" / "pos_cash_register" / "pos_cash_register.json"
UK_CSV = APP / "retail" / "translations" / "uk.csv"
ADMIN = "Адміністратор"
HEAD = "Керівник"
POST_ROLES = ["System Manager", "Касир"]

DIMENSIONS = ["organization", "pos_register", "currency", "shift"]


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _balance(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)["amount"]


def _ensure_registrar():
    """Create the helper registrar DocType and bind it to the register (idempotent)."""
    if not frappe.db.exists("DocType", ROW):
        frappe.get_doc(
            {
                "doctype": "DocType",
                "name": ROW,
                "module": "Core",
                "custom": 1,
                "istable": 1,
                "fields": [
                    {"fieldname": "direction", "label": "direction", "fieldtype": "Data"},
                    {"fieldname": "shift", "label": "shift", "fieldtype": "Data"},
                    {"fieldname": "amount", "label": "amount", "fieldtype": "Float"},
                ],
            }
        ).insert(ignore_permissions=True)
    if not frappe.db.exists("DocType", REGISTRAR):
        frappe.get_doc(
            {
                "doctype": "DocType",
                "name": REGISTRAR,
                "module": "Core",
                "custom": 1,
                "is_submittable": 1,
                "fields": [
                    {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date"},
                    {"fieldname": "posting_time", "label": "Posting Time", "fieldtype": "Time"},
                    {"fieldname": "deletion_mark", "label": "Deletion Mark", "fieldtype": "Check"},
                    {"fieldname": "pos_register", "label": "POS Register", "fieldtype": "Data"},
                    {"fieldname": "rows", "label": "Rows", "fieldtype": "Table", "options": ROW},
                ],
                "permissions": [
                    {"role": role, "read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1}
                    for role in ("System Manager", "Касир", HEAD, ADMIN)
                ],
            }
        ).insert(ignore_permissions=True)
    # without the register (not implemented yet) the binding is skipped: the tests fail one by one
    if frappe.db.exists("Register", REGISTER) and not frappe.db.exists("Document Movements", REGISTRAR):
        frappe.get_doc(
            {
                "doctype": "Document Movements",
                "document_type": REGISTRAR,
                "registers": [{"doctype": "Document Movements Register", "register": REGISTER}],
            }
        ).insert(ignore_permissions=True)
    frappe.db.commit()
    from frappe.beeone.registers import meta as reg_meta

    reg_meta.clear_cache()


def _bind_controller():
    from beeone_app.core.document import HiveFirmDocument

    class _CashDoc(HiveFirmDocument):
        def make_movements(self):
            register = frappe.get_doc("POS Register", self.pos_register)
            rows = []
            for row in self.rows:
                sign = -1 if row.direction == "expense" else 1
                rows.append(
                    {
                        "organization": register.organization,
                        "pos_register": register.name,
                        "currency": register.currency,
                        "shift": row.shift or None,
                        "amount": sign * abs(flt(row.amount)),
                        "movement_kind": "service_out" if sign < 0 else "service_in",
                        "direction": "expense" if sign < 0 else "receipt",
                    }
                )
            return {REGISTER: rows}

        def check_balances(self):
            from beeone_app.retail.balances import check_pos_cash

            check_pos_cash(self, self._collect_movements().get(REGISTER) or [])

    frappe.controllers.setdefault(frappe.local.site, {})[REGISTRAR] = _CashDoc


def _post(register, direction, amount, shift=None, user=None):
    """Insert and submit a helper document with one row, optionally as `user`; returns the submitted document."""
    doc = frappe.get_doc(
        {
            "doctype": REGISTRAR,
            "posting_date": frappe.utils.nowdate(),
            "posting_time": frappe.utils.nowtime(),
            "pos_register": register.name,
            "rows": [{"direction": direction, "amount": amount, "shift": getattr(shift, "name", shift)}],
        }
    ).insert()
    previous = frappe.session.user
    if user:
        frappe.set_user(user)
    try:
        doc.submit()
    finally:
        frappe.set_user(previous)
    return doc


class TestRoz005PosCashRegisterStructure(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _ensure_registrar()

    def setUp(self):
        super().setUp()
        _bind_controller()
        from beeone_app.tests.factories.company import make_beeone_settings

        # a register needs retail; its contract factory takes a foreign settlement currency
        make_beeone_settings(use_retail=1, use_multi_currency=1)

    def _cash(self):
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.retail import make_pos_register

        # a shift is opened by a cashier of the register (docs/роздріб/зміна.md «користувач є касиром каси»)
        return make_pos_register(cashiers=[{"user": make_user(roles=["Касир"]).name, "can_close_shift": 1}])

    def _rows(self, register):
        return frappe.db.count(REGISTER, {"pos_register": register.name})

    # ------------------------------------------------------------------ structure

    def test_register_kind_and_roles_of_fields(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "retail")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        roles = {row.fieldname: row.role for row in reg.fields}
        self.assertEqual([r for r, role in roles.items() if role == "Dimension"], DIMENSIONS)
        self.assertEqual([r for r, role in roles.items() if role == "Resource"], ["amount"])
        self.assertNotIn("movement_kind", roles)
        fields = _fields()
        for name, options in (
            ("organization", "Organization"),
            ("pos_register", "POS Register"),
            ("currency", "Currency"),
            ("shift", "POS Shift"),
        ):
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), options)
        self.assertIn(fields["amount"]["fieldtype"], ("Currency", "Float"))
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        restricted = {row.fieldname for row in reg.fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})
        self.assertEqual([row.fieldname for row in reg.control_negative], ["amount"])

    def test_movement_kind_options(self):
        field = _fields()["movement_kind"]
        self.assertEqual(field["fieldtype"], "Select")
        self.assertEqual([o for o in field["options"].split("\n") if o], ["sale", "return", "service_in", "service_out"])

    def test_totals_mode(self):
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")

    def test_indexes(self):
        from frappe.beeone import db

        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "pos_register"]))
        self.assertTrue(db.index_on(table, ["shift"]))

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Гроші в касах РРО", by_source.get(REGISTER, set()))
        expected = {
            "organization": "Організація",
            "pos_register": "Каса РРО",
            "currency": "Валюта",
            "shift": "Зміна",
            "amount": "Сума",
            "movement_kind": "Вид руху",
        }
        fields = _fields()
        for name, uk in expected.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label)
                self.assertIn(uk, by_source.get(label, set()), f"no uk translation of '{label}'")
        self.assertIn(
            "У касі РРО недостатньо готівки: залишок {0}",
            by_source,
        )
        for row in rows:
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")

    # ------------------------------------------------------------------ balance and control

    def test_balance_ignores_shift_dimension(self):
        from beeone_app.tests.factories.retail import make_closed_pos_shift, make_pos_shift

        cash = self._cash()
        # the first shift is closed (08:30) before the second one opens (docs/роздріб/зміна.md: one open shift per register,
        # «Дата відкриття раніше за закриття попередньої зміни»)
        shift_a = make_closed_pos_shift(pos_register=cash.name, closed_at=f"{frappe.utils.today()} 08:30:00")
        shift_b = make_pos_shift(pos_register=cash.name, posting_time="09:00:00")
        _post(cash, "receipt", 100, shift=shift_a)
        _post(cash, "expense", 40, shift=shift_b)
        self.assertEqual(_balance(pos_register=cash.name), 60)
        self.assertEqual(_balance(pos_register=cash.name, shift=shift_b.name), -40)

    def test_negative_balance_rejected(self):
        cash = self._cash()
        _post(cash, "receipt", 50)
        with self.assertRaises(frappe.ValidationError) as ctx:
            _post(cash, "expense", 50.01)
        self.assertIn("У касі РРО недостатньо готівки: залишок 50.00", frappe.utils.strip_html_tags(str(ctx.exception)))
        self.assertEqual(self._rows(cash), 1)
        self.assertEqual(_balance(pos_register=cash.name), 50)

    def test_exact_balance_allowed(self):
        cash = self._cash()
        _post(cash, "receipt", 50)
        self.assertEqual(_post(cash, "expense", 50).docstatus, 1)
        self.assertEqual(_balance(pos_register=cash.name), 0)

    def test_other_register_not_affected(self):
        from beeone_app.tests.factories.inventory import put_record
        from beeone_app.tests.factories.retail import make_pos_cash_balance

        broken = self._cash()
        # a negative balance of the other register, written past the control by the fixture
        put_record(
            REGISTER, "expense", organization=broken.organization, pos_register=broken.name,
            currency=broken.currency, amount=10, movement_kind="service_out",
        )
        self.assertEqual(_balance(pos_register=broken.name), -10)
        other = self._cash()
        make_pos_cash_balance(other, 30)
        self.assertEqual(_post(other, "expense", 20).docstatus, 1)
        self.assertEqual(_balance(pos_register=other.name), 10)

    def test_user_with_negative_right_still_blocked(self):
        from beeone_app.tests.factories.company import make_user

        cash = self._cash()
        _post(cash, "receipt", 50)
        head = make_user(roles=[HEAD, *POST_ROLES])
        with self.assertRaises(frappe.ValidationError):
            _post(cash, "expense", 60, user=head.name)
        self.assertEqual(self._rows(cash), 1)
        self.assertEqual(_balance(pos_register=cash.name), 50)

    def test_administrator_override_logged(self):
        from beeone_app.tests.factories.company import make_user

        cash = self._cash()
        _post(cash, "receipt", 50)
        admin = make_user(roles=[ADMIN, *POST_ROLES])
        doc = _post(cash, "expense", 80, user=admin.name)
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(_balance(pos_register=cash.name), -30)
        text = f"Проведення з від'ємним залишком каси РРО {cash.name}"
        self.assertTrue(frappe.db.exists("Activity Log", {"subject": ["like", f"%{text}%"]}), "no Activity Log record")

    def test_allow_only_for_administrator(self):
        from beeone_app.retail.balances import allow
        from beeone_app.tests.factories.company import make_user

        admin = make_user(roles=[ADMIN])
        head = make_user(roles=[HEAD])
        previous = frappe.session.user
        try:
            frappe.set_user(admin.name)
            self.assertTrue(allow())
            frappe.set_user(head.name)
            self.assertFalse(allow())
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ factory

    def test_factory_balance_helper(self):
        from beeone_app.tests.factories.retail import make_pos_cash_balance

        cash = self._cash()
        make_pos_cash_balance(cash, 70)
        self.assertEqual(_balance(pos_register=cash.name), 70)
        row = frappe.get_all(
            REGISTER, filters={"pos_register": cash.name}, fields=["organization", "currency"], limit=1
        )[0]
        self.assertEqual((row.organization, row.currency), (cash.organization, cash.currency))
