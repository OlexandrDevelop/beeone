# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for GRO-008: technical DocType «Bank Statement Line» — structure and rights.

Source of truth: docs/гроші/рядок-банківської-виписки.md («Призначення», «Структура», «Поля», «Права»).
Behaviour (GRO-267), checks (GRO-268), forms (GRO-269) and archiving (GRO-270) belong to other tasks.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Bank Statement Line"
ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
CASHIER = "Касир"
SALES_MANAGER = "Менеджер з продажу"
ADMIN = "Адміністратор"

APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "money" / "doctype" / "bank_statement_line" / "bank_statement_line.json"
UK_CSV = APP / "money" / "translations" / "uk.csv"
CONTROLLER = "beeone_app.money.doctype.bank_statement_line.bank_statement_line"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"] if f.get("fieldname")}


def _is_set(value):
    return bool(int(value or 0))


def _factory():
    try:
        from beeone_app.tests.factories.money import make_bank_statement_line
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_bank_statement_line is missing in beeone_app.tests.factories.money") from exc
    return make_bank_statement_line


def _raw(account, **values):
    """An unsaved line of a bank account built by hand (not by the factory)."""
    data = {
        "doctype": DOCTYPE,
        "bank_account": account.name,
        "operation_date": "2026-03-15",
        "amount": 100,
        "currency": account.currency,
        "external_id": "ext-" + frappe.generate_hash(length=12),
        "line_state": "new",
    }
    data.update(values)
    return frappe.get_doc(data)


@contextmanager
def _bank_import(enabled=True):
    """Set or clear the flag of the exchange processing and restore the previous value."""
    previous = frappe.flags.get("bank_import")
    frappe.flags.bank_import = enabled
    try:
        yield
    finally:
        frappe.flags.bank_import = previous


@contextmanager
def _session_user(roles, user_permissions=()):
    """Switch the session to a new user with the roles and User Permissions."""
    from beeone_app.tests.factories.company import make_user

    user = make_user(roles=list(roles))
    for allow, value in user_permissions:
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": allow, "for_value": value}
        ).insert(ignore_permissions=True)
    previous = frappe.session.user
    frappe.set_user(user.name)
    try:
        yield user.name
    finally:
        frappe.set_user(previous)


class TestGro008BankStatementLineStructure(HiveFirmTestCase):
    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        data = _data()
        self.assertEqual(data["name"], DOCTYPE)
        self.assertEqual(str(data["module"]).lower(), "money")
        fields = _fields()
        expected = {
            "bank_account": ("Link", "Bank Account"),
            "operation_date": ("Date", None),
            "amount": ("Currency", None),
            "currency": ("Link", "Currency"),
            "counterparty_iban": ("Data", None),
            "counterparty_code": ("Data", None),
            "counterparty_name": ("Data", None),
            "bank_document_number": ("Data", None),
            "payment_purpose": ("Data", None),
            "external_id": ("Data", None),
            "line_state": ("Select", None),
            "counterparty": ("Link", "Counterparty"),
            "contract": ("Link", "Counterparty Contract"),
            "document_type": ("Link", "DocType"),
            "document": ("Dynamic Link", "document_type"),
            "error_message": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for name, (fieldtype, options) in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
                if options:
                    self.assertEqual(fields[name].get("options"), options)
        lengths = {
            "counterparty_iban": 34,
            "counterparty_code": 10,
            "counterparty_name": 150,
            "bank_document_number": 20,
            "payment_purpose": 420,
            "external_id": 100,
        }
        for name, length in lengths.items():
            with self.subTest(length=name):
                self.assertEqual(int(fields[name].get("length") or 0), length)
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        mandatory = ("bank_account", "operation_date", "amount", "currency", "external_id", "line_state")
        for name in mandatory:
            with self.subTest(reqd=name):
                self.assertTrue(_is_set(fields[name].get("reqd")))
        optional = (
            "counterparty_iban",
            "counterparty_code",
            "counterparty_name",
            "bank_document_number",
            "payment_purpose",
            "counterparty",
            "contract",
            "document_type",
            "document",
            "error_message",
        )
        for name in optional:
            with self.subTest(optional=name):
                self.assertFalse(_is_set(fields[name].get("reqd")))
        self.assertEqual([f for f in _data()["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")], [])

    def test_line_state_options(self):
        from beeone_app.money.enums import ids

        field = _fields()["line_state"]
        options = [o for o in field["options"].split("\n") if o]
        self.assertEqual(options, ids("statement_line_state"))
        self.assertEqual(options, ["new", "matched", "posted", "skipped"])
        self.assertEqual(field.get("default"), "new")
        line = frappe.new_doc(DOCTYPE)
        self.assertEqual(line.line_state, "new")

    def test_document_dynamic_link(self):
        fields = _fields()
        self.assertEqual(fields["document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["document"]["options"], "document_type")
        self.assertEqual(fields["document_type"]["fieldtype"], "Link")
        self.assertEqual(fields["document_type"]["options"], "DocType")
        self.assertEqual(frappe.get_meta(DOCTYPE).get_field("document").options, "document_type")
        # only «Bank Receipt» and «Bank Payment» may be chosen (their DocTypes belong to GRO-012/013, so the
        # positive side is not checked here): any other document type is rejected on save
        from beeone_app.tests.factories.money import make_cash_payment

        other = make_cash_payment()
        account = self._account()
        with _bank_import():
            line = _raw(account, document_type="Cash Payment", document=other.name)
            with self.assertRaises(frappe.ValidationError):
                line.insert(ignore_permissions=True)
        self.assertFalse(frappe.db.exists(DOCTYPE, {"bank_account": account.name}))

    def test_unique_external_id_per_account(self):
        first_account = self._account()
        second_account = self._account()
        external_id = "dup-" + frappe.generate_hash(length=10)
        with _bank_import():
            _raw(first_account, external_id=external_id).insert(ignore_permissions=True)
            _raw(second_account, external_id=external_id).insert(ignore_permissions=True)
            with self.assertRaises(frappe.DuplicateEntryError):
                _raw(first_account, external_id=external_id).insert(ignore_permissions=True)

    def test_naming_series(self):
        make = _factory()
        before = frappe.db.count(DOCTYPE)
        first = make()
        second = make()
        for doc in (first, second):
            self.assertRegex(doc.name, r"^ВИП-\d{7}$")
            self.assertLessEqual(len(doc.name), 20)
        self.assertEqual(int(second.name[-7:]), int(first.name[-7:]) + 1)
        if before == 0:
            self.assertEqual(first.name, "ВИП-0000001")
        data = _data()
        self.assertIn("ВИП-.#######", str(data.get("autoname")))

    def test_class_flags(self):
        data = _data()
        self.assertFalse(_is_set(data.get("is_submittable")))
        self.assertFalse(_is_set(data.get("is_tree")))
        self.assertFalse(data.get("title_field"))
        self.assertFalse(_is_set(data.get("show_title_field_in_link")))
        self.assertIn("deletion_mark", _fields())
        module = importlib.import_module(CONTROLLER)
        from beeone_app.core.catalog import HiveFirmCatalog

        controller = getattr(module, "BankStatementLine", None)
        self.assertIsNotNone(controller, "class BankStatementLine is missing")
        self.assertTrue(issubclass(controller, HiveFirmCatalog))

    def test_search_fields(self):
        search = [s.strip() for s in (_data().get("search_fields") or "").split(",") if s.strip()]
        for name in ("payment_purpose", "counterparty_name", "bank_document_number"):
            self.assertIn(name, search)

    def test_indexes_exist(self):
        from frappe.beeone import db

        table = "tab" + DOCTYPE
        self.assertTrue(db.index_on(table, ["bank_account", "operation_date"]))
        self.assertTrue(db.index_on(table, ["line_state"]))
        self.assertTrue(db.index_on(table, ["bank_account", "external_id"]))

    # ------------------------------------------------------------------ rights

    def test_manual_create_forbidden(self):
        make = _factory()
        template = make()
        account = frappe.get_doc("Bank Account", template.bank_account)
        with _session_user([ACCOUNTANT]):
            with _bank_import(False):
                with self.assertRaises(PERMISSION_ERRORS):
                    _raw(account).insert()
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with _bank_import(True):
                line = _raw(account).insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, line.name))

    def test_manual_delete_forbidden(self):
        line = _factory()()
        for role in (ACCOUNTANT, HEAD):
            with self.subTest(role=role), _session_user([role]):
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.delete_doc(DOCTYPE, line.name)
                self.assertFalse(frappe.has_permission(DOCTYPE, "delete", doc=line.name))
        self.assertTrue(frappe.db.exists(DOCTYPE, line.name))

    def test_permissions_matrix(self):
        line = _factory()()
        for role in (ACCOUNTANT, HEAD):
            with self.subTest(role=role), _session_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=line.name))
                self.assertTrue(frappe.has_permission(DOCTYPE, "write", doc=line.name))
                self.assertIn(line.name, frappe.get_list(DOCTYPE, pluck="name"))
                record = frappe.get_doc(DOCTYPE, line.name)
                record.error_message = "check by " + role
                record.save()
                record.reload()
                self.assertEqual(record.error_message, "check by " + role)
        for role in (CASHIER, SALES_MANAGER):
            with self.subTest(no_access=role), _session_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=line.name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(DOCTYPE, pluck="name")
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(DOCTYPE, line.name).check_permission("read")
        with _session_user([ADMIN]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=line.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "write", doc=line.name))
            self.assertIn(line.name, frappe.get_list(DOCTYPE, pluck="name"))
        perms = {p["role"]: p for p in _data().get("permissions", []) if not p.get("permlevel")}
        for role in (ACCOUNTANT, HEAD):
            self.assertTrue(_is_set(perms[role].get("read")))
            self.assertTrue(_is_set(perms[role].get("write")))
            self.assertFalse(_is_set(perms[role].get("delete")))
        self.assertIn(ADMIN, perms)
        for role in (CASHIER, SALES_MANAGER):
            self.assertNotIn(role, perms)

    def test_rls_by_organization(self):
        make = _factory()
        account_alpha = self._account()
        account_beta = self._account()
        line_alpha = make(bank_account=account_alpha.name)
        line_beta = make(bank_account=account_beta.name)
        with _session_user([ACCOUNTANT], user_permissions=[("Organization", account_alpha.owner)]) as user:
            names = frappe.get_list(DOCTYPE, filters={"name": ["in", [line_alpha.name, line_beta.name]]}, pluck="name")
            self.assertEqual(names, [line_alpha.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=line_alpha.name, user=user))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=line_beta.name, user=user))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(DOCTYPE, line_beta.name).check_permission("read")
        hooks = importlib.import_module("beeone_app.hooks")
        self.assertIn(DOCTYPE, hooks.has_permission)
        self.assertIn(DOCTYPE, hooks.permission_query_conditions)

    # ------------------------------------------------------------------ presentation

    def test_link_title_format(self):
        from beeone_app.tests.factories.counterparties import make_counterparty

        module = importlib.import_module(CONTROLLER)
        get_link_title = getattr(module, "get_link_title", None)
        self.assertTrue(callable(get_link_title), "get_link_title is missing in the controller")
        make = _factory()
        counterparty = make_counterparty(counterparty_name="ТОВ Ромашка " + frappe.generate_hash(length=6))
        line = make(amount=1500, operation_date="2026-03-15", counterparty=counterparty.name)
        self.assertEqual(get_link_title(line.name), f"2026-03-15 1500.00 {counterparty.counterparty_name}")
        bare = make(amount=-250.5, operation_date="2026-03-16", counterparty_name="ТОВ Ромашка")
        self.assertEqual(get_link_title(bare.name), "2026-03-16 -250.50 ТОВ Ромашка")

    # ------------------------------------------------------------------ platform

    def test_desk_registration(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        self.assertNotIn(DOCTYPE, platform.POSTED_EDITABLE)
        for existing in ("Cash Flow Item", "Cash Payment"):
            self.assertIn(existing, desk_names(platform.DESK["money"]))

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        make = _factory()
        line = make(amount=-250)
        saved = frappe.get_doc(DOCTYPE, line.name)
        self.assertEqual(saved.line_state, "new")
        self.assertEqual(saved.amount, -250)
        self.assertTrue(saved.external_id)
        self.assertEqual(saved.currency, frappe.db.get_value("Bank Account", saved.bank_account, "currency"))
        self.assertTrue(frappe.db.get_value("Bank Account", saved.bank_account, "owner"))
        other = make(bank_account=saved.bank_account)
        self.assertNotEqual(other.external_id, saved.external_id)
        self.assertEqual(other.bank_account, saved.bank_account)
        posted = make(line_state="posted", operation_date="2026-04-01", external_id="own-" + frappe.generate_hash(length=8))
        self.assertEqual(posted.line_state, "posted")
        self.assertEqual(str(posted.operation_date), "2026-04-01")
        self.assertTrue(posted.external_id.startswith("own-"))
        self.assertTrue(frappe.flags.get("bank_import"), "the factory must set frappe.flags.bank_import")

    # ------------------------------------------------------------------ translations

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Рядок банківської виписки", by_source.get(DOCTYPE, set()))
        expected = {
            "bank_account": "Банківський рахунок",
            "operation_date": "Дата операції",
            "amount": "Сума",
            "counterparty_iban": "IBAN контрагента",
            "counterparty_name": "Назва контрагента",
            "payment_purpose": "Призначення платежу",
            "external_id": "Зовнішній ідентифікатор",
            "line_state": "Стан",
            "counterparty": "Контрагент",
            "contract": "Договір",
            "document": "Створений документ",
            "error_message": "Помилка",
        }
        fields = _fields()
        for name, text in expected.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(text, by_source.get(label, set()), f"no uk translation of '{label}'")
        for name, field in fields.items():
            if field.get("fieldtype") in ("Section Break", "Column Break") or field.get("hidden"):
                continue
            with self.subTest(label=name):
                self.assertIn(field["label"], by_source)
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")

    # ------------------------------------------------------------------ helpers

    def _account(self):
        from beeone_app.tests.factories.company import make_bank_account

        return make_bank_account()
