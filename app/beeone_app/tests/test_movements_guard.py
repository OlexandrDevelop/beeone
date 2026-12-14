# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Guard test of T-2266: every submittable BeeOne DocType writes movements, or is listed here as an exception.

Why: on 2026-11-19 about 25 of 59 submittable DocTypes were posted with no movements (no make_movements, a stub `{}`,
or registers not declared in Document Movements) and no test noticed.

Rules for every submittable DocType of the app (the whole list is read from the database, so a new DocType is
checked at once):
1. it declares registers in Document Movements (the declaration is made by an `ensure_*` function connected in
   `beeone_app/core/registration.py`) and has its own `make_movements` (or its own `_post_movements`);
2. the registers declared for it agree with the keys of its `make_movements`:
   - a key written by `make_movements` on a blank document that is not declared is dropped silently on posting;
   - a declared register that `make_movements` never mentions is dead (the register is listed for nothing);
3. otherwise it must be in one of the two lists below.

EXCEPTIONS (the documented list of documents without movements)
- `NO_MOVEMENTS`: the docs say that the document writes nothing; each entry gives the docs file. The test checks that
  the file exists, that its section «Рухи по регістрах» says so, and that the DocType really declares no registers.
- `KNOWN_GAPS`: the docs say the document writes movements but the code does not do it yet; each entry gives the docs
  file and the task that closes the gap. A gap is a debt, not a decision: remove the entry when the movements appear.
- `UNDECLARED_KEYS`: keys of `make_movements` that are not declared in Document Movements yet (the same kind of debt).
- `EXTENDER_REGISTERS`: registers written by the movement extenders of the platform (MOVEMENT_EXTENDERS), not by
  `make_movements`; they are declared for the document but are not among its keys.

To add a submittable DocType that writes nothing, add it to `NO_MOVEMENTS` with the docs file; never to hide a gap.

T-2531, T-2535 (docs/бухоблік/проводки-документів.md, А1б п. 4, 6): «Відображати в бухобліку» (`reflect_in_ledger`)
is in a DocType exactly when it has posting rules А1, «Відображати в управлінському обліку» (`reflect_in_management`,
default 1, right after it) exactly when it also declares a management register; posting with every flag of the document
off is refused, so a posted document always has movements; the data check is beeone_app.core.movements_check.
"""

import ast
import importlib
import inspect
import os
import re
import sys

import frappe
from frappe.beeone.registers import meta as reg_meta
from frappe.beeone.registers import posting
from frappe.model.document import get_controller

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

NO_MOVEMENTS = {
    "Asset Count": "docs/майно/інвентаризація-майна.md",
    "Stock Count": "docs/склад/інвентаризація-запасів.md",
    "Timesheet": "docs/зарплата/табель.md",
    "Payroll Advance": "docs/зарплата/розрахунок-авансу.md",
    "Indexation Base Change": "docs/зарплата/індексація.md",
    "Business Trip": "docs/зарплата/відрядження.md",
    "Sick Leave": "docs/зарплата/лікарняний.md",
    "Vacation": "docs/зарплата/відпустка.md",
    "Staffing Table": "docs/зарплата/штатний-розпис.md",
}

KNOWN_GAPS: dict = {}

UNDECLARED_KEYS: dict = {}

EXTENDER_REGISTERS = {"Ledger Entry"}

# the document posts through its own `_post_movements`, so its registers are not the keys of make_movements
OWN_POSTING = {"Month Closing", "Ledger Period Closing"}

# T-2535 (А1б п. 6): entries and no management register — only «Відображати в бухобліку»
LEDGER_ONLY = {
    "Tax Invoice", "Tax Invoice Adjustment", "Incoming Tax Invoice", "Provision Accrual", "Vacation Reserve Inventory",
    "Leased Asset Return", "Inventory Writedown", "Deferred Income", "Revenue Recognition",
}
# no entries (only management registers, or nothing: the payroll statement is not posted) — no flag
WITHOUT_FLAGS = {"POS Receipt", "Time Sheet Entry", "Piecework Order", "Payroll Statement", "Customer Order"}

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_DIR = os.path.dirname(APP_DIR)


def _beeone_doctypes():
    """Names of the submittable DocTypes of the app (standard ones; custom DocTypes of a site are not the app's)."""
    modules = frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")
    return sorted(
        frappe.get_all(
            "DocType", filters={"is_submittable": 1, "custom": 0, "module": ["in", modules]}, pluck="name"
        )
    )


def _writes_movements(doctype):
    return bool(reg_meta.movement_registers(doctype))


def _probe_keys(doctype, registers):
    """Keys `make_movements` returns for a blank document, or None when it cannot be called on one."""
    doc = frappe.new_doc(doctype)
    method = doc.make_movements
    try:
        if inspect.signature(method).parameters:
            movements = posting.Movements(doc, registers)
            result = method(movements)
            rows = result if isinstance(result, dict) else movements.rows
        else:
            rows = method() or {}
    except Exception:
        return None
    return set(rows)


def _beeone_modules(cls, depth=2):
    """The controller module and the beeone_app modules it uses, `depth` levels deep."""
    seen = {}
    pending = [(sys.modules[cls.__module__], 0)]
    while pending:
        module, level = pending.pop()
        if module.__name__ in seen:
            continue
        seen[module.__name__] = module
        if level >= depth:
            continue
        for value in list(vars(module).values()):
            target = value if inspect.ismodule(value) else inspect.getmodule(value)
            if target is not None and target.__name__.startswith("beeone_app.") and ".tests" not in target.__name__:
                pending.append((target, level + 1))
    return list(seen.values())


def _mentioned_names(cls):
    """Every string the code of the controller (and of the modules it uses) holds: literals and constants."""
    names = set()
    for module in _beeone_modules(cls):
        names.update(value for value in vars(module).values() if isinstance(value, str))
        try:
            tree = ast.parse(inspect.getsource(module))
        except (OSError, TypeError, SyntaxError):
            continue
        names.update(
            node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
        )
    return names


def _doctypes_with(fieldname):
    """DocTypes with the field: in their own JSON or as a Custom Field."""
    own = frappe.get_all("DocField", filters={"fieldname": fieldname, "parenttype": "DocType"}, pluck="parent")
    custom = frappe.get_all("Custom Field", filters={"fieldname": fieldname}, pluck="dt")
    return sorted(set(own) | set(custom))


def _has_posting_rules(doctype):
    """The DocType has posting rules А1: the same source as the ledger extender (`engine.extend_movements`)."""
    from beeone_app.ledger.postings import engine
    from beeone_app.tests.ledger.test_t2267_rules_guard import DOCUMENT_MODULES

    for module in DOCUMENT_MODULES:
        importlib.import_module(module)
    return engine._has_any_rules(doctype)


def _management_registers(doctype):
    from beeone_app.core.document import kept_without_management

    return [register for register in reg_meta.movement_registers(doctype) if not kept_without_management(register)]


def _docs_section(path, heading="Рухи по регістрах"):
    with open(os.path.join(REPO_DIR, path), encoding="utf-8") as handle:
        text = handle.read()
    match = re.search(rf"^## {heading}\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return match.group(1) if match else None


class TestMovementsGuard(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        # the declarations are cached in redis, which outlives a database reset: read them from the database
        reg_meta.clear_cache()

    def test_every_submittable_doctype_is_checked(self):
        # the survey is not empty and knows the documents we rely on
        doctypes = _beeone_doctypes()
        self.assertGreater(len(doctypes), 50)
        for name in ("Sales Shipment", "Cash Payment", "Payroll Accrual", "Timesheet"):
            self.assertIn(name, doctypes)

    def test_submittable_doctype_writes_movements_or_is_listed(self):
        """AC1: a new submittable DocType that writes no movements and is not listed fails here."""
        unlisted = [
            name
            for name in _beeone_doctypes()
            if not _writes_movements(name) and name not in NO_MOVEMENTS | KNOWN_GAPS
        ]
        self.assertEqual(
            unlisted,
            [],
            "Submittable DocTypes without registers in Document Movements: declare the registers "
            "(an `ensure_movement_registers` connected in beeone_app/core/registration.py) and write make_movements, "
            "or add the DocType to NO_MOVEMENTS with its docs file",
        )

    def test_writing_doctype_has_make_movements(self):
        problems = []
        for name in _beeone_doctypes():
            # entries only: the platform extender (posting rules) writes them, the document has no make_movements
            if not _writes_movements(name) or set(reg_meta.movement_registers(name)) <= EXTENDER_REGISTERS:
                continue
            cls = get_controller(name)
            own_make = cls.make_movements is not BeeOneDocument.make_movements
            own_post = cls._post_movements is not BeeOneDocument._post_movements
            if not (own_make or own_post):
                problems.append(f"{name}: registers declared but no make_movements")
        self.assertEqual(problems, [])

    def test_stub_make_movements_is_a_known_gap(self):
        """A make_movements that is a stub `return {}` is the gap of 2026-11-19: it must be listed."""
        stubs = []
        for name in _beeone_doctypes():
            cls = get_controller(name)
            if cls.make_movements is BeeOneDocument.make_movements:
                continue
            body = ast.parse(inspect.getsource(cls.make_movements).lstrip()).body[0].body
            body = [node for node in body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Dict) and not body[0].value.keys:
                stubs.append(name)
        unlisted = [name for name in stubs if name not in NO_MOVEMENTS | KNOWN_GAPS]
        self.assertEqual(unlisted, [])

    def test_registers_match_make_movements_keys(self):
        """AC2: movement_registers of each document agree with the keys of its make_movements."""
        problems = []
        for name in _beeone_doctypes():
            registers = reg_meta.movement_registers(name)
            if not registers or name in OWN_POSTING or name in KNOWN_GAPS:
                continue
            cls = get_controller(name)
            keys = _probe_keys(name, registers)
            declared = set(registers)
            known_undeclared = UNDECLARED_KEYS.get(name, (set(), ""))[0]
            if keys:
                undeclared = keys - declared - known_undeclared
                if undeclared:
                    problems.append(f"{name}: make_movements writes {sorted(undeclared)} that are not declared")
            unused = declared - EXTENDER_REGISTERS - (keys or set())
            if unused:
                mentioned = _mentioned_names(cls)
                dead = sorted(register for register in unused if register not in mentioned)
                if dead:
                    problems.append(f"{name}: declared {dead} are not mentioned by make_movements")
        self.assertEqual(problems, [])

    def test_register_declared_for_a_document_exists(self):
        problems = [
            f"{name}: {register}"
            for name in _beeone_doctypes()
            for register in reg_meta.movement_registers(name)
            if not frappe.db.exists("Register", register)
        ]
        self.assertEqual(problems, [])

    def test_no_movements_exceptions_are_documented(self):
        """AC3: every exception has a docs file; documents that write nothing say so in «Рухи по регістрах»."""
        doctypes = set(_beeone_doctypes())
        for name, path in NO_MOVEMENTS.items():
            with self.subTest(name):
                self.assertIn(name, doctypes, "stale exception: the DocType is gone or no longer submittable")
                self.assertTrue(os.path.exists(os.path.join(REPO_DIR, path)), path)
                section = _docs_section(path)
                self.assertIsNotNone(section, f"{path} has no section «Рухи по регістрах»")
                self.assertRegex(section, r"не пише|немає", f"{path} does not say the document writes nothing")
                self.assertFalse(_writes_movements(name), f"{name} writes registers: remove it from NO_MOVEMENTS")

    def test_known_gaps_are_documented(self):
        doctypes = set(_beeone_doctypes())
        for name, (path, reason) in KNOWN_GAPS.items():
            with self.subTest(name):
                self.assertIn(name, doctypes)
                self.assertTrue(reason)
                self.assertTrue(os.path.exists(os.path.join(REPO_DIR, path)), path)
                section = _docs_section(path)
                self.assertIsNotNone(section, f"{path} has no section «Рухи по регістрах»")
        for name, (_keys, path) in UNDECLARED_KEYS.items():
            self.assertIn(name, doctypes)
            self.assertTrue(os.path.exists(os.path.join(REPO_DIR, path.split(" ")[0])), path)

    def test_flags_match_posting_rules_and_management_registers(self):
        """T-2535 AC3 (А1б п. 6): for every DocType of the app and every DocType with a flag,
        `reflect_in_ledger` ⇔ it has posting rules А1; `reflect_in_management` ⇔ it has the rules and declares a
        management register (any register but Ledger Entry and VAT *). A new DocType is checked at once."""
        from beeone_app.core.document import LEDGER_FLAG, MANAGEMENT_FLAG

        doctypes = sorted(set(_beeone_doctypes()) | set(_doctypes_with(LEDGER_FLAG)) | set(_doctypes_with(MANAGEMENT_FLAG)))
        problems = []
        for name in doctypes:
            meta = frappe.get_meta(name)
            ledger = _has_posting_rules(name)
            management = ledger and bool(_management_registers(name))
            if meta.has_field(LEDGER_FLAG) != ledger:
                problems.append(f"{name}: {LEDGER_FLAG} {'missing' if ledger else 'without posting rules'}")
            if meta.has_field(MANAGEMENT_FLAG) != management:
                why = "missing" if management else ("no posting rules" if not ledger else "no management register")
                problems.append(f"{name}: {MANAGEMENT_FLAG} {why}")
        self.assertEqual(problems, [])
        # the classification of T-2535: the documents of one kind of accounting
        for name in LEDGER_ONLY:
            self.assertTrue(frappe.get_meta(name).has_field(LEDGER_FLAG), name)
            self.assertFalse(frappe.get_meta(name).has_field(MANAGEMENT_FLAG), name)
        for name in WITHOUT_FLAGS:
            self.assertFalse(frappe.get_meta(name).has_field(LEDGER_FLAG), name)
            self.assertFalse(frappe.get_meta(name).has_field(MANAGEMENT_FLAG), name)
        for name in ("POS Return", "POS Cash Movement", "Leased Asset Receipt", "Purchase Receipt"):
            self.assertTrue(frappe.get_meta(name).has_field(MANAGEMENT_FLAG), name)

    def test_management_flag_is_right_after_ledger_flag(self):
        """T-2531 AC2: the management flag is next to the ledger flag, on by default, and the label has a uk translation."""
        from beeone_app.core.document import LEDGER_FLAG, MANAGEMENT_FLAG

        with_management = _doctypes_with(MANAGEMENT_FLAG)
        self.assertGreaterEqual(len(with_management), 45)
        problems = []
        for name in with_management:
            meta = frappe.get_meta(name)
            field = meta.get_field(MANAGEMENT_FLAG)
            if field.fieldtype != "Check" or str(field.default) != "1":
                problems.append(f"{name}: {MANAGEMENT_FLAG} is {field.fieldtype} default {field.default!r}")
            names = [df.fieldname for df in meta.fields]
            if LEDGER_FLAG not in names or names.index(MANAGEMENT_FLAG) != names.index(LEDGER_FLAG) + 1:
                problems.append(f"{name}: {MANAGEMENT_FLAG} is not right after {LEDGER_FLAG}")
        self.assertEqual(problems, [])
        self.assertEqual(frappe.get_meta(with_management[0]).get_field(MANAGEMENT_FLAG).label, "Reflect In Management")
        from frappe.translate import get_translations_from_apps

        # T-2754: the short name «Упр» in lists and forms (the full one is the tooltip, test_t2754_flag_chips)
        self.assertEqual(get_translations_from_apps("uk", ["beeone_app"]).get("Reflect In Management"), "Упр")

    def test_only_flag_off_is_refused(self):
        """T-2535 AC4 (А1б п. 6): a document with only «Відображати в бухобліку» is not posted with it off."""
        from beeone_app.core.document import LEDGER_FLAG, MANAGEMENT_FLAG, check_reflect_flags

        problems = []
        for name in _doctypes_with(LEDGER_FLAG):
            if frappe.get_meta(name).has_field(MANAGEMENT_FLAG):
                continue
            doc = frappe.new_doc(name)
            doc.set(LEDGER_FLAG, 0)
            try:
                doc._check_before_post()
            except frappe.ValidationError as error:
                if "без рухів: позначте «Відображати в бухобліку»" not in str(error):
                    problems.append(f"{name}: refused by another check first: {error}")
            else:
                problems.append(f"{name}: the only flag off is not refused")
            doc.set(LEDGER_FLAG, 1)
            try:
                check_reflect_flags(doc)
            except frappe.ValidationError:
                problems.append(f"{name}: refused with {LEDGER_FLAG}=1")
        self.assertEqual(problems, [])
        self.assertEqual(sorted(set(_doctypes_with(LEDGER_FLAG)) - set(_doctypes_with(MANAGEMENT_FLAG))), sorted(LEDGER_ONLY))
        # a document without flags is never refused
        for name in WITHOUT_FLAGS:
            check_reflect_flags(frappe.new_doc(name))

    def test_posting_with_both_flags_off_is_refused(self):
        """T-2531 AC3: the check before posting of every such DocType refuses both flags off, in Ukrainian."""
        from beeone_app.core.document import LEDGER_FLAG, MANAGEMENT_FLAG, check_reflect_flags

        problems = []
        for name in _doctypes_with(MANAGEMENT_FLAG):
            doc = frappe.new_doc(name)
            doc.set(LEDGER_FLAG, 0)
            doc.set(MANAGEMENT_FLAG, 0)
            try:
                doc._check_before_post()
            except frappe.ValidationError as error:
                if "без рухів" not in str(error):
                    problems.append(f"{name}: refused by another check first: {error}")
            else:
                problems.append(f"{name}: both flags off is not refused")
            for ledger, management in ((1, 0), (0, 1), (1, 1)):
                doc.set(LEDGER_FLAG, ledger)
                doc.set(MANAGEMENT_FLAG, management)
                try:
                    check_reflect_flags(doc)
                except frappe.ValidationError:
                    problems.append(f"{name}: refused with {LEDGER_FLAG}={ledger}, {MANAGEMENT_FLAG}={management}")
        self.assertEqual(problems, [])
        # the documents without movements have no flags and are never refused
        for name in NO_MOVEMENTS:
            self.assertFalse(frappe.get_meta(name).has_field(MANAGEMENT_FLAG), name)
            check_reflect_flags(frappe.new_doc(name))

    def test_exception_lists_do_not_overlap(self):
        lists = [set(NO_MOVEMENTS), set(KNOWN_GAPS)]
        for index, first in enumerate(lists):
            for second in lists[index + 1 :]:
                self.assertEqual(first & second, set())


class TestRegistrationOnMigrate(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        reg_meta.clear_cache()

    def _paths(self):
        from beeone_app.core.registration import DOCUMENTS, REGISTERS

        return REGISTERS + DOCUMENTS

    def test_registration_is_run_by_after_migrate(self):
        hooks = frappe.get_hooks("after_migrate", app_name="beeone_app")
        self.assertIn("beeone_app.hooks.run_after_migrate", hooks)
        from beeone_app import hooks as app_hooks

        tree = ast.parse(inspect.getsource(app_hooks.run_after_migrate))
        called = {
            node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("ensure_all", called)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "beeone_app.core.registration"
            for alias in node.names
        }
        self.assertIn("ensure_all", imported)

    def test_every_ensure_function_resolves_and_runs_without_error(self):
        paths = self._paths()
        self.assertEqual(len(paths), len(set(paths)), "an ensure function is listed twice")
        failures = []
        for path in paths:
            try:
                frappe.get_attr(path)()
            except Exception as error:
                failures.append(f"{path}: {type(error).__name__}: {error}")
        self.assertEqual(failures, [])

    def test_ensure_all_logs_no_errors_and_is_idempotent(self):
        from unittest.mock import patch

        from beeone_app.core.registration import ensure_all

        before = {name: reg_meta.movement_registers(name) for name in _beeone_doctypes()}
        with patch("beeone_app.core.registration.frappe.log_error") as log_error:
            ensure_all()
            ensure_all()
        self.assertEqual(log_error.call_args_list, [])
        frappe.clear_cache()
        reg_meta.clear_cache()
        after = {name: reg_meta.movement_registers(name) for name in _beeone_doctypes()}
        changed = {name: (before[name], after[name]) for name in after if before.get(name) != after[name]}
        self.assertEqual(changed, {}, "ensure_all changed the registers declared for these documents (before, after)")

    def test_every_ensure_movement_registers_function_is_connected(self):
        """A document that declares its registers with an ensure function nobody calls is declared on no fresh site."""
        connected = {path for path in self._paths()}
        found = set()
        for root, _dirs, files in os.walk(APP_DIR):
            if os.sep + "tests" in root or "__pycache__" in root or os.sep + "patches" in root:
                continue
            for filename in files:
                if not filename.endswith(".py"):
                    continue
                full = os.path.join(root, filename)
                with open(full, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read())
                module = os.path.relpath(full[:-3], os.path.dirname(APP_DIR)).replace(os.sep, ".")
                for node in tree.body:
                    if (
                        isinstance(node, ast.FunctionDef)
                        and node.name in ("ensure_movement_registers", "ensure_register")
                        and not node.args.args
                    ):
                        found.add(f"{module}.{node.name}")
        self.assertEqual(sorted(found - connected), [], "not connected in beeone_app/core/registration.py")
