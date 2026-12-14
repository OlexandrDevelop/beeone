# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-008: Ledger Operation («Операція (бухгалтерська)») and its table «Проводки» — structure.

Source of truth: docs/бухоблік/операція-бухгалтерська.md (sections: Призначення, Види операцій, Нумерація і дата,
Поля шапки, Табличні частини, Підсумки документа, Права), docs/компанія/нумерація.md.
Where the task text differs from the docs, the tests follow the docs (the differences are listed in the handoff):
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  ``<префікс організації>БО-26-00000001``, not ``…БО-000001`` (the autoname is ``numbering``); the names are unique in
  the whole database, so another organization in the same test has another prefix;
- the subconto columns are «Динамічне посилання» (docs, «Табличні частини»): Dynamic Link whose type field is the
  service column ``subconto_*_doctype_n`` (the task text allows «Dynamic Link/Data 140»);
- the author is the standard ``owner`` of Frappe (set to the session user), not a separate field;
- the accountant role of the project is «Бухгалтер-обліковець» (the role «Бухгалтер» does not exist);
- «Права»: create, change, post — accountant; view — accountant and head; the head cannot change anything.

Not covered here (behaviour belongs to BUH-100…103, posting to BUH-105, print to BUH-107): defaults, field reactions,
checks of saving and posting, movements of the register, the closed period, the «Сторнувати» command. The
editing of a posted document is checked by the registration in POSTED_EDITABLE only.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Ledger Operation"
CHILD = "Ledger Operation Entry"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.ledger.doctype.ledger_operation.ledger_operation"
CHILD_CONTROLLER = "beeone_app.ledger.doctype.ledger_operation_entry.ledger_operation_entry"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
OTHERS = ("Касир", "Комірник", "Менеджер з продажу")

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "operation_content": "Data",
    "document_amount": "Currency",
    "responsible": "Link",
    "comment": "Text",
    "entries": "Table",
}
HEADER_LINKS = {"organization": "Organization", "responsible": "Employee", "entries": CHILD}
HEADER_REQUIRED = {"posting_date", "posting_time", "organization", "operation_content"}

SIDES = ("dr", "cr")
NUMBERS = (1, 2, 3)
SUBCONTO = [f"subconto_{s}_{n}" for s in SIDES for n in NUMBERS]
SUBCONTO_KIND = [f"subconto_{s}_kind_{n}" for s in SIDES for n in NUMBERS]
SUBCONTO_DOCTYPE = [f"subconto_{s}_doctype_{n}" for s in SIDES for n in NUMBERS]
CHILD_COLUMNS = (
    {"account_dr", "account_cr", "qty_dr", "qty_cr", "currency_dr", "currency_cr", "currency_amount_dr",
     "currency_amount_cr", "amount", "content", "deferred_expense"}  # deferred_expense: T-2868
    | set(SUBCONTO) | set(SUBCONTO_KIND) | set(SUBCONTO_DOCTYPE)
)


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are copied too."""
    return frappe.copy_doc(source, ignore_no_copy=False)


def make_ledger_operation(**values):
    try:
        from beeone_app.tests.factories.ledger import make_ledger_operation as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_ledger_operation is missing") from exc
    return factory(**values)


def _row(**values):
    """A row of the table as a dictionary with two fresh accounts unless they are given."""
    from beeone_app.tests.factories.ledger import make_ledger_account

    row = {
        "account_dr": make_ledger_account().name,
        "account_cr": make_ledger_account().name,
        "amount": 100,
        "content": "Проводка",
    }
    row.update(values)
    return row


class TestBuh008LedgerOperationStructure(BeeOneTestCase):
    """Structure contract for the Ledger Operation document (BUH-008)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.assertTrue(frappe.db.exists("DocType", CHILD), f"DocType {CHILD} відсутній")

    # ------------------------------------------------------------------ DocType

    def test_doctype_header_fields(self):
        meta = _meta()
        self.assertEqual(str(meta.module).lower(), "ledger")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.LedgerOperation, BeeOneDocument))
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        self.assertEqual(int(fields["operation_content"].length), 250)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        self.assertTrue(fields["document_amount"].read_only, "the total is calculated, the user does not change it")
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"entries"})
        for fieldname in HEADER_TYPES:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in HEADER_REQUIRED)
        # the number is the name (no series, no separate code); the author is the standard owner
        for absent in ("naming_series", "code"):  # T-2739: «Номер» окремо від ідентифікатора
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_required_header_enforced_on_save(self):
        template = make_ledger_operation(entries=[_row()])
        # positive control: the copy of the template is valid
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # the content has its own check of the docs on save: «Не заповнено зміст операції»
        doc = _clean_copy(template)
        doc.operation_content = None
        with self.assertRaisesRegex(frappe.ValidationError, "Не заповнено зміст операції"):
            doc.insert(ignore_permissions=True)

    def test_entries_child_fields(self):
        meta = _meta()
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(str(frappe.db.get_value("DocType", CHILD, "module")).lower(), "ledger")
        importlib.import_module(CHILD_CONTROLLER)
        self.assertEqual(meta.get_field("entries").options, CHILD)
        self.assertEqual(_columns(CHILD), CHILD_COLUMNS)
        fields = _fields(CHILD)
        for fieldname in ("account_dr", "account_cr"):
            with self.subTest(account=fieldname):
                self.assertEqual((fields[fieldname].fieldtype, fields[fieldname].options), ("Link", "Ledger Account"))
                self.assertFalse(fields[fieldname].reqd, "required only for a not one-sided off-balance entry")
        for fieldname in ("currency_dr", "currency_cr"):
            with self.subTest(currency=fieldname):
                self.assertEqual((fields[fieldname].fieldtype, fields[fieldname].options), ("Link", "Currency"))
                self.assertFalse(fields[fieldname].reqd, "required only for a currency account")
        for fieldname in ("qty_dr", "qty_cr"):
            with self.subTest(quantity=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Float")
                self.assertEqual(int(fields[fieldname].precision), 3)
                self.assertFalse(fields[fieldname].reqd)
        for fieldname in ("currency_amount_dr", "currency_amount_cr", "amount"):
            with self.subTest(money=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
                self.assertEqual(int(fields[fieldname].precision or 2), 2)
        for fieldname in _columns(CHILD) - {"amount"}:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].reqd)
        self.assertTrue(fields["amount"].reqd)
        self.assertEqual((fields["content"].fieldtype, int(fields["content"].length)), ("Data", 250))

    def test_entries_subconto_columns(self):
        fields = _fields(CHILD)
        for side in SIDES:
            for number in NUMBERS:
                value = f"subconto_{side}_{number}"
                kind = f"subconto_{side}_kind_{number}"
                doctype = f"subconto_{side}_doctype_{number}"
                with self.subTest(column=value):
                    # the value is a dynamic link whose type is the service column of the same row
                    self.assertEqual(fields[value].fieldtype, "Dynamic Link")
                    self.assertEqual(fields[value].options, doctype)
                    self.assertFalse(fields[value].reqd, "an empty subconto is allowed, as in 1C")
                    self.assertFalse(fields[value].hidden, "the cell is shown (its availability depends on the account)")
                    self.assertEqual((fields[kind].fieldtype, fields[kind].options), ("Link", "Subconto Kind"))
                    self.assertEqual((fields[doctype].fieldtype, fields[doctype].options), ("Link", "DocType"))
                    for service in (kind, doctype):
                        self.assertTrue(fields[service].hidden, f"{service} is a service column, not shown in the form")
                        self.assertFalse(fields[service].reqd)

    def test_entry_rows_are_stored(self):
        accounts_row = _row()
        keys = set(accounts_row)
        doc = make_ledger_operation(entries=[accounts_row, _row(amount=0, qty_dr=5)])
        keys |= {"qty_dr"}
        stored = frappe.get_doc(DOCTYPE, doc.name).entries
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual(float(stored[0].amount), 100.0)
        self.assertEqual(stored[0].account_dr, accounts_row["account_dr"])
        self.assertEqual(stored[0].account_cr, accounts_row["account_cr"])
        self.assertEqual(float(stored[1].amount), 0.0, "a zero amount is allowed")
        self.assertEqual(float(stored[1].qty_dr), 5.0)
        self.assertTrue(keys <= _columns(CHILD), f"unknown keys in the row: {keys}")
        # a one-sided entry (no credit account) is stored: the account columns are not statically mandatory
        one_sided = make_ledger_operation(entries=[_row(account_cr=None)])
        self.assertFalse(one_sided.entries[0].account_cr)
        # a negative amount is allowed (storno)
        storno = make_ledger_operation(entries=[_row(amount=-25.5)])
        self.assertEqual(float(frappe.get_doc(DOCTYPE, storno.name).entries[0].amount), -25.5)

    def test_document_amount_is_sum_of_rows(self):
        doc = make_ledger_operation(entries=[_row(amount=100), _row(amount=50.5), _row(amount=-20)])
        self.assertEqual(float(doc.document_amount), 130.5)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 130.5)
        stored = frappe.get_doc(DOCTYPE, doc.name)
        stored.entries[0].amount = 10
        stored.save(ignore_permissions=True)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 40.5)
        stored.remove(stored.entries[2])
        stored.save(ignore_permissions=True)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 60.5)

    # ------------------------------------------------------------------ numbering

    def _rule(self, organization, prefix):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix=prefix,
            digits=8,
            scope_chars=0,
            reset="yearly",
        )

    def test_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        self.assertEqual(_meta().autoname, "numbering")
        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "РМШ-БО")
        self._rule(other, "ЛПА-БО")
        first = make_ledger_operation(organization=organization, entries=[])
        second = make_ledger_operation(organization=organization, entries=[])
        self.assertEqual(first.name, "РМШ-БО-00000001-26")
        self.assertEqual(second.name, "РМШ-БО-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "РМШ-БО-00000003-26", "a copy gets a new number")
        # the counter of another organization is its own
        self.assertEqual(make_ledger_operation(organization=other, entries=[]).name, "ЛПА-БО-00000001-26")

    def test_numbering_resets_yearly(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._rule(organization, "РМШ-БО")
        make_ledger_operation(organization=organization, entries=[])
        next_year = make_ledger_operation(organization=organization, posting_date="2027-01-31", entries=[])
        self.assertEqual(next_year.name, "РМШ-БО-00000001-27")
        self.assertTrue(frappe.db.exists(DOCTYPE, next_year.name))
        again = make_ledger_operation(organization=organization, entries=[])
        self.assertEqual(again.name, "РМШ-БО-00000002-26", "the previous year goes on with its own counter")

    def test_default_numbering_prefix_without_rule(self):
        first = make_ledger_operation(entries=[])
        second = make_ledger_operation(entries=[])
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ platform

    def test_submittable_and_posted_editable(self):
        self.assertEqual(int(_meta().is_submittable or 0), 1)
        platform = importlib.import_module("beeone_app.ledger.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())
        self.assertIn("Cash Payment", get_posted_editable(), "the earlier registrations stay")

    def test_in_desk(self):
        platform = importlib.import_module("beeone_app.ledger.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["ledger"]))
        self.assertIn("Ledger Policy", desk_names(platform.DESK["ledger"]), "the earlier registrations stay")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([ACCOUNTANT]):
            items = get_desk_sections(user=frappe.session.user).get("ledger", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_permission_rows(self):
        rows = {p.role: p for p in _meta().permissions if not int(p.permlevel or 0)}
        for ptype in ("read", "create", "write", "submit"):
            with self.subTest(accountant=ptype):
                self.assertTrue(rows[ACCOUNTANT].get(ptype))
        self.assertTrue(rows[HEAD].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertFalse(rows[HEAD].get(ptype))
        for role in OTHERS:
            with self.subTest(role=role):
                self.assertNotIn(role, rows)

    def test_permissions_accountant_only(self):
        # data of the factories is created before the role is switched
        template = make_ledger_operation(entries=[_row()])
        foreign = make_ledger_operation(entries=[_row()])

        with self.as_user([ACCOUNTANT]):
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "owner"), frappe.session.user)
            own.comment = "edited by the accountant"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)

        with self.as_user([HEAD]):
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(head=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 0)

        # a role without rights on the document does not see it; a user without roles neither
        for role_set in [[role] for role in OTHERS] + [[]]:
            with self.subTest(roles=role_set), self.as_user(role_set):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_list(DOCTYPE, pluck="name")
                with self.assertRaises(frappe.PermissionError):
                    _clean_copy(template).insert()

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_ledger_operation(organization=org_a, entries=[_row()])
        doc_b = make_ledger_operation(organization=org_b, entries=[_row()])
        user = make_user(roles=[ACCOUNTANT])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": org_a}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        from beeone_app.ledger.policy import ledger_enabled_on
        from beeone_app.tests.factories.ledger import make_ledger_account

        debit, credit = make_ledger_account().name, make_ledger_account().name
        row = {"account_dr": debit, "account_cr": credit, "amount": 100, "content": "Перша"}
        keys = set(row)
        doc = make_ledger_operation(entries=[row])
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertTrue(doc.operation_content)
        self.assertTrue(doc.posting_date and doc.posting_time)
        # the organization keeps the regulated ledger on the date of the document (a ledger policy exists)
        self.assertTrue(ledger_enabled_on(doc.organization, str(doc.posting_date)))
        self.assertEqual(len(doc.entries), 1)
        self.assertEqual((doc.entries[0].account_dr, doc.entries[0].account_cr), (debit, credit))
        self.assertEqual(float(doc.entries[0].amount), 100.0)
        self.assertEqual(float(doc.document_amount), 100.0)
        self.assertEqual(row, {"account_dr": debit, "account_cr": credit, "amount": 100, "content": "Перша"},
                         "the factory does not change the rows it is given")
        self.assertTrue(keys <= _columns(CHILD))
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.entries), 1)
        # every call creates a new organization unless one is given
        self.assertNotEqual(make_ledger_operation(entries=[]).organization, doc.organization)
        self.assertEqual(make_ledger_operation(organization=doc.organization, entries=[]).organization, doc.organization)

    def test_factory_accepts_overrides(self):
        first = make_ledger_operation(entries=[])
        doc = make_ledger_operation(
            organization=first.organization, entries=[], comment="override", operation_content="Нарахування резерву",
            posting_date="2026-05-05",
        )
        self.assertEqual(doc.organization, first.organization)
        self.assertEqual(len(doc.entries), 0)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "operation_content"), "Нарахування резерву")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")
        self.assertEqual(float(doc.document_amount or 0), 0.0)

    # ------------------------------------------------------------------ translations

    def test_translations(self):
        path = APP / "ledger" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Ledger Policy", rows, "existing rows must stay")
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up
                self.assertEqual(rows[key][2:], [])
        self.assertEqual(rows[DOCTYPE][1], "Операція (бухгалтерська)")
        self.assertEqual(frappe._(DOCTYPE, lang="uk", context="ledger"), "Операція (бухгалтерська)")
        # every label resolves in the context of the module ledger: a row without context or a row of ledger
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip() and (len(row) == 2 or row[2] == "ledger"):
                        known.add(row[0])
        labels = {}
        for doctype in (DOCTYPE, CHILD):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype not in LAYOUT:
                    labels[(doctype, field.fieldname)] = field.label
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
        for fieldname, expected in (
            ("operation_content", "Зміст операції"), ("document_amount", "Сума операції"),
            ("responsible", "Відповідальний"), ("entries", "Проводки"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(DOCTYPE, fieldname)], lang="uk", context="ledger"), expected)
        for fieldname, expected in (
            ("account_dr", "Рахунок Дт"), ("account_cr", "Рахунок Кт"), ("subconto_dr_1", "Субконто Дт 1"),
            ("subconto_cr_3", "Субконто Кт 3"), ("qty_dr", "Кількість Дт"), ("qty_cr", "Кількість Кт"),
            ("currency_dr", "Валюта Дт"), ("currency_amount_cr", "Валютна сума Кт"), ("amount", "Сума"),
            ("content", "Зміст проводки"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(CHILD, fieldname)], lang="uk", context="ledger"), expected)
