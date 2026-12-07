# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-009: Ledger Period Closing («Закриття періоду (бухоблік)») and its table «Кроки» — structure.

Source of truth: docs/бухоблік/закриття-періоду.md (sections: Призначення, Види операцій, Нумерація і дата,
Поля шапки, Табличні частини, Підсумки документа, Права), docs/компанія/нумерація.md, docs/бухоблік/перерахування.md.
Where the task text differs from the docs, the tests follow the docs (the differences are listed in the handoff):
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  ``<префікс організації>ЗПБ-26-00000001``, not ``…ЗПБ-000001`` (the autoname is ``numbering``); the names are unique
  in the whole database, so another organization in the same test has another prefix;
- the date is the last day of ``period`` (docs, «Нумерація і дата»), so the numbering rule reads ``posting_date``
  and the controller must compute it before the name is given;
- the author is the standard ``owner`` of Frappe (set to the session user), not a separate field;
- the accountant role of the project is «Бухгалтер-обліковець» (the role «Бухгалтер» does not exist);
- «Права»: execute and cancel (= submit and cancel) — accountant; view — accountant and head; the head changes nothing;
- «Копіювання заборонене»: the DocType hides the copy command (``allow_copy`` of Frappe means «Hide Copy»).

Not covered here (behaviour belongs to BUH-110/111, the steps to BUH-112…117, posting to BUH-118, print to BUH-119,
list to BUH-120): defaults, field reactions, filling of the steps, the uniqueness of (organization, month), the closed
period, the movements of the register. The editing of a posted document is checked by the registration only.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.ledger import enums
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Ledger Period Closing"
CHILD = "Ledger Period Closing Step"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing"
CHILD_CONTROLLER = "beeone_app.ledger.doctype.ledger_period_closing_step.ledger_period_closing_step"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
OTHERS = ("Касир", "Комірник", "Менеджер з продажу")

HEADER_TYPES = {
    "organization": "Link",
    "period": "Date",
    "posting_date": "Date",
    "posting_time": "Time",
    "closing_state": "Select",
    "responsible": "Link",
    "comment": "Text",
    "steps": "Table",
}
HEADER_LINKS = {"organization": "Organization", "responsible": "Employee", "steps": CHILD}
HEADER_REQUIRED = {"organization", "period", "posting_date", "posting_time"}
HEADER_READ_ONLY = {"posting_date", "posting_time", "closing_state"}

CHILD_TYPES = {
    "step": "Select",
    "state": "Select",
    "entries_count": "Int",
    "entries_amount": "Currency",
    "message": "Text",
    "executed_at": "Datetime",
}
CHILD_REQUIRED = {"step", "state"}
CHILD_READ_ONLY = set(CHILD_TYPES)


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _select(doctype, fieldname):
    return [o.strip() for o in str(_fields(doctype)[fieldname].options or "").splitlines() if o.strip()]


def _values(pairs):
    return [value for value, _label in pairs]


def make_ledger_period_closing(**values):
    try:
        from beeone_app.tests.factories.ledger import make_ledger_period_closing as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_ledger_period_closing is missing") from exc
    return factory(**values)


def _step(step="check", state="done", **values):
    return {"step": step, "state": state, **values}


def _steps(*given):
    """The full К0–К5 composition in order (BUH-111: «Склад кроків … має бути повним і впорядкованим»).

    The given rows take their places; the other steps are «skipped», the lowest state, so the worst state is the given one.
    """
    from beeone_app.ledger.closing import STEPS

    by_step = {row["step"]: row for row in given}
    return [by_step.get(step) or _step(step, "skipped") for step in STEPS]


class TestBuh009PeriodClosingStructure(BeeOneTestCase):
    """Structure contract for the Ledger Period Closing document (BUH-009)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.assertTrue(frappe.db.exists("DocType", CHILD), f"DocType {CHILD} відсутній")

    # ------------------------------------------------------------------ DocType

    def test_header_fields(self):
        meta = _meta()
        self.assertEqual(str(meta.module).lower(), "ledger")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.LedgerPeriodClosing, BeeOneDocument))
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"steps"})
        self.assertEqual(_select(DOCTYPE, "closing_state"), _values(enums.CLOSING_STEP_STATE))
        for fieldname in HEADER_TYPES:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in HEADER_REQUIRED)
            with self.subTest(read_only=fieldname):
                self.assertEqual(bool(fields[fieldname].read_only), fieldname in HEADER_READ_ONLY)
        # the number is the name (no series, no separate code); the author is the standard owner
        for absent in ("naming_series", "code"):  # T-2739: «Номер» окремо від ідентифікатора
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_steps_child_fields(self):
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(str(frappe.db.get_value("DocType", CHILD, "module")).lower(), "ledger")
        module = importlib.import_module(CHILD_CONTROLLER)
        self.assertTrue(issubclass(module.LedgerPeriodClosingStep, frappe.model.document.Document))
        self.assertEqual(_meta().get_field("steps").options, CHILD)
        # the column № is the implicit `idx`
        self.assertEqual(_columns(CHILD), set(CHILD_TYPES))
        fields = _fields(CHILD)
        for fieldname, fieldtype in CHILD_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in CHILD_REQUIRED)
                self.assertEqual(bool(fields[fieldname].read_only), fieldname in CHILD_READ_ONLY)
        self.assertEqual(_select(CHILD, "step"), _values(enums.CLOSING_STEP))
        self.assertEqual(_select(CHILD, "state"), _values(enums.CLOSING_STEP_STATE))
        self.assertEqual(int(fields["entries_amount"].precision or 2), 2)

    def test_required_header_enforced_on_save(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        positive = frappe.get_doc({"doctype": DOCTYPE, "organization": organization, "period": "2026-03-01"})
        positive.insert(ignore_permissions=True)
        for omitted, values in (
            ("organization", {"period": "2026-04-01"}),
            ("period", {"organization": organization}),
        ):
            with self.subTest(omitted=omitted):
                doc = frappe.get_doc({"doctype": DOCTYPE, **values})
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_steps_rows_are_stored(self):
        row = _step("cost_adjustment", "warning", entries_count=12, entries_amount=1500.5, message="Попередження")
        keys = set(row)
        doc = make_ledger_period_closing(steps=_steps(_step("check", "done"), row))
        self.assertTrue(keys <= _columns(CHILD), f"unknown keys in the row: {keys}")
        stored = frappe.get_doc(DOCTYPE, doc.name).steps
        self.assertEqual([r.idx for r in stored], [1, 2, 3, 4, 5, 6])
        self.assertEqual((stored[1].step, stored[1].state), ("cost_adjustment", "warning"))
        self.assertEqual(int(stored[1].entries_count), 12)
        self.assertEqual(float(stored[1].entries_amount), 1500.5)
        self.assertEqual(stored[1].message, "Попередження")

    def test_posting_moment_is_end_of_month(self):
        doc = make_ledger_period_closing(period="2026-02-01")
        self.assertEqual(str(doc.posting_date), "2026-02-28")
        self.assertEqual(str(doc.posting_time), "23:59:59")
        leap = make_ledger_period_closing(period="2028-02-01")
        self.assertEqual(str(leap.posting_date), "2028-02-29")
        stored = frappe.db.get_value(DOCTYPE, doc.name, ["posting_date", "posting_time"], as_dict=True)
        self.assertEqual((str(stored.posting_date), str(stored.posting_time)), ("2026-02-28", "23:59:59"))
        # the server rewrites a value given by the caller
        forced = make_ledger_period_closing(period="2026-03-01", posting_date="2026-03-05", posting_time="08:00:00")
        self.assertEqual((str(forced.posting_date), str(forced.posting_time)), ("2026-03-31", "23:59:59"))

    # ------------------------------------------------------------------ worst state

    def test_worst_state_order(self):
        from beeone_app.ledger.closing import worst_state

        self.assertEqual(worst_state(["done", "warning"]), "warning")
        self.assertEqual(worst_state(["done", "error", "pending"]), "error")
        self.assertEqual(worst_state(["done", "pending"]), "pending")
        self.assertEqual(worst_state(["warning", "pending"]), "pending")
        self.assertEqual(worst_state(["warning", "error"]), "error")
        self.assertEqual(worst_state(["done", "done"]), "done")
        self.assertEqual(worst_state(["skipped", "done"]), "done")
        self.assertEqual(worst_state(["skipped", "warning"]), "warning")
        self.assertEqual(worst_state(["skipped"]), "skipped")
        self.assertEqual(worst_state(["skipped", "skipped"]), "skipped")
        # the order does not matter, and every value of the enumeration is understood
        self.assertEqual(worst_state(["error", "done", "pending", "skipped", "warning"]), "error")
        self.assertEqual(worst_state(["done", "skipped", "pending"]), "pending")
        for value in _values(enums.CLOSING_STEP_STATE):
            with self.subTest(single=value):
                self.assertEqual(worst_state([value]), value)

    def test_closing_state_is_the_worst_state_of_steps(self):
        cases = (
            ([_step("check", "done"), _step("cost_adjustment", "warning")], "warning"),
            ([_step("check", "done"), _step("cost_adjustment", "error"), _step("fx_revaluation", "pending")], "error"),
            ([_step("check", "done"), _step("fx_revaluation", "pending")], "pending"),
            ([_step("check", "skipped"), _step("fx_revaluation", "done")], "done"),
            ([_step("close_result", "skipped")], "skipped"),
        )
        for steps, expected in cases:
            with self.subTest(expected=expected, states=[s["state"] for s in steps]):
                doc = make_ledger_period_closing(steps=_steps(*steps))
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "closing_state"), expected)
        # the state is recalculated when a step changes
        doc = make_ledger_period_closing(steps=_steps(_step("check", "done"), _step("cost_adjustment", "done")))
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "closing_state"), "done")
        stored = frappe.get_doc(DOCTYPE, doc.name)
        stored.steps[1].state = "error"
        stored.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "closing_state"), "error")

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

    def test_numbering_zpb(self):
        from beeone_app.tests.factories.company import make_organization

        self.assertEqual(_meta().autoname, "numbering")
        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "РМШ-ЗПБ")
        self._rule(other, "ЛПА-ЗПБ")
        first = make_ledger_period_closing(organization=organization, period="2026-01-01")
        second = make_ledger_period_closing(organization=organization, period="2026-02-01")
        self.assertEqual(first.name, "РМШ-ЗПБ-00000001-26")
        self.assertEqual(second.name, "РМШ-ЗПБ-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        # the counter of another organization is its own
        self.assertEqual(
            make_ledger_period_closing(organization=other, period="2026-01-01").name, "ЛПА-ЗПБ-00000001-26"
        )

    def test_numbering_resets_yearly(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._rule(organization, "РМШ-ЗПБ")
        make_ledger_period_closing(organization=organization, period="2026-11-01")
        next_year = make_ledger_period_closing(organization=organization, period="2027-01-01")
        self.assertEqual(next_year.name, "РМШ-ЗПБ-00000001-27")
        self.assertTrue(frappe.db.exists(DOCTYPE, next_year.name))
        again = make_ledger_period_closing(organization=organization, period="2026-12-01")
        self.assertEqual(again.name, "РМШ-ЗПБ-00000002-26", "the previous year goes on with its own counter")

    def test_default_numbering_prefix_without_rule(self):
        first = make_ledger_period_closing()
        second = make_ledger_period_closing()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ copy

    def test_copy_forbidden(self):
        # Frappe: allow_copy = «Hide Copy»; the document offers no «Duplicate» command
        self.assertTrue(int(_meta().allow_copy or 0), "the copy of the document must be forbidden")

    # ------------------------------------------------------------------ platform

    def test_not_in_posted_editable(self):
        platform = importlib.import_module("beeone_app.ledger.platform")
        self.assertNotIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn("Ledger Operation", platform.POSTED_EDITABLE, "the earlier registrations stay")
        from beeone_app.core.platform import get_posted_editable

        self.assertNotIn(DOCTYPE, get_posted_editable())
        self.assertIn("Ledger Operation", get_posted_editable())

    def test_in_desk(self):
        platform = importlib.import_module("beeone_app.ledger.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["ledger"]))
        for existing in ("Ledger Policy", "Ledger Operation", "Ledger Entry"):
            self.assertIn(existing, desk_names(platform.DESK["ledger"]), "the earlier registrations stay")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([ACCOUNTANT]):
            items = get_desk_sections(user=frappe.session.user).get("ledger", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_permission_rows(self):
        rows = {p.role: p for p in _meta().permissions if not int(p.permlevel or 0)}
        for ptype in ("read", "create", "write", "submit", "cancel"):
            with self.subTest(accountant=ptype):
                self.assertTrue(rows[ACCOUNTANT].get(ptype))
        self.assertTrue(rows[HEAD].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertFalse(rows[HEAD].get(ptype))
        for role in OTHERS:
            with self.subTest(role=role):
                self.assertNotIn(role, rows)

    def test_permissions(self):
        from beeone_app.tests.factories.company import make_organization

        # data of the factories is created before the role is switched
        foreign = make_ledger_period_closing()
        organization = make_organization().name

        def new(period):
            return frappe.get_doc({"doctype": DOCTYPE, "organization": organization, "period": period})

        with self.as_user([ACCOUNTANT]):
            own = new("2026-05-01")
            own.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "owner"), frappe.session.user)
            own.comment = "edited by the accountant"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            own.cancel()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

        with self.as_user([HEAD]):
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(head=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                new("2026-06-01").insert()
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
                    new("2026-07-01").insert()

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_ledger_period_closing(organization=org_a)
        doc_b = make_ledger_period_closing(organization=org_b)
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

        row = _step("check", "done", message="Перевірка")
        original = dict(row)
        rows = _steps(row)
        doc = make_ledger_period_closing(steps=rows)
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(str(doc.period)[8:10], "01", "the month is given by its first day")
        # the organization keeps the regulated ledger in the month (a ledger policy exists)
        self.assertTrue(ledger_enabled_on(doc.organization, str(doc.period)))
        self.assertEqual(len(doc.steps), 6)
        self.assertEqual(row, original, "the factory does not change the rows it is given")
        self.assertEqual(len(frappe.get_doc(DOCTYPE, doc.name).steps), 6)
        # every call creates a new organization unless one is given
        other = make_ledger_period_closing()
        self.assertNotEqual(other.organization, doc.organization)
        self.assertNotEqual(other.name, doc.name)

    def test_factory_accepts_overrides(self):
        first = make_ledger_period_closing()
        doc = make_ledger_period_closing(organization=first.organization, period="2026-03-01", comment="override")
        self.assertEqual(doc.organization, first.organization)
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "period")), "2026-03-01")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")

    # ------------------------------------------------------------------ translations

    def test_translations(self):
        path = APP / "ledger" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Ledger Operation", rows, "existing rows must stay")
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up
                self.assertEqual(rows[key][2:], [])
        self.assertEqual(rows[DOCTYPE][1], "Закриття періоду (бухоблік)")
        self.assertEqual(frappe._(DOCTYPE, lang="uk", context="ledger"), "Закриття періоду (бухоблік)")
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
            ("organization", "Організація"), ("period", "Місяць"), ("closing_state", "Стан"),
            ("responsible", "Відповідальний"), ("comment", "Коментар"), ("steps", "Кроки"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(DOCTYPE, fieldname)], lang="uk", context="ledger"), expected)
        for fieldname, expected in (
            ("step", "Крок"), ("state", "Стан"), ("entries_count", "Проводок"),
            ("entries_amount", "Сума проводок"), ("message", "Повідомлення"), ("executed_at", "Виконано"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(CHILD, fieldname)], lang="uk", context="ledger"), expected)
