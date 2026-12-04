# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VZR-004: DocType «Debt Offset» — structure, numbering, rights, registry of parts.

Source of truth: docs/взаєморозрахунки/взаємозалік.md (+ docs/компанія/нумерація.md). Where the task text differs
from the docs, the tests follow the docs:
- the number carries the two-digit year of the reset period (`ВЗ-26-00000001`), because `name` is unique in the
  whole database (docs/компанія/нумерація.md, «Період скидання»); the task text says `ВЗ-00000001`;
- for that reason «the same number in another organization» is not tested: the name is globally unique;
- `counterparty` is mandatory for every kind except `debt_transfer` (task text, `mandatory_depends_on`); the docs
  header table lists it for «counter claims / advance offset / inter organization» — the same set.
Behaviour of fields, checks, movements are other tasks (VZR-020…030) and are not tested here. The factory builds no
`advance_offset` document: its rows need payment documents that do not exist yet (not stubbed).
"""

import csv
import importlib
import json
import shutil
import sys
from pathlib import Path

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Debt Offset"
APP = Path(__file__).resolve().parents[2]
FOLDER = APP / "settlements" / "doctype" / "debt_offset"
CONTROLLER = "beeone_app.settlements.doctype.debt_offset.debt_offset"
REGISTRY = "beeone_app.settlements.doctype.debt_offset.debt_offset_registry"
UK_CSV = APP / "settlements" / "translations" / "uk.csv"
DESK_KEY = "settlements"

# fieldname -> (DocType, folder, documented column count incl. the implicit № `idx`)
CHILDREN = {
    "customer_debts": ("Debt Offset Customer Debt", "debt_offset_customer_debt", 8),
    "supplier_debts": ("Debt Offset Supplier Debt", "debt_offset_supplier_debt", 8),
    "debt_transfers": ("Debt Offset Transfer", "debt_offset_transfer", 10),
    "advance_rows": ("Debt Offset Advance", "debt_offset_advance", 6),
}
_DEBT = {"contract", "settlement_document_type", "settlement_document", "settlement_type", "mirror_contract",
         "settlement_amount", "amount"}
# stored fields: the documented columns without `idx`; a composite column is the pair `<field>_type` + `<field>`
STORED = {
    "customer_debts": _DEBT | {"customer_order"},
    "supplier_debts": _DEBT | {"supplier_order"},
    "debt_transfers": {
        "ledger_kind", "from_counterparty", "from_contract", "from_document_type", "from_document",
        "settlement_type", "to_counterparty", "to_contract", "to_document_type", "to_document",
        "settlement_amount",
    },
    "advance_rows": {
        "ledger_kind", "contract", "advance_document_type", "advance_document", "debt_document_type",
        "debt_document", "settlement_amount",
    },
}
HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "counterparty": "Link",
    "second_organization": "Link",
    "second_counterparty": "Link",
    "document_amount": "Currency",
    "basis": "Data",
    "responsible": "Link",
    "comment": "Text",
    "deletion_mark": "Check",
}
HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "second_organization": "Organization",
    "second_counterparty": "Counterparty",
    "responsible": "Employee",
}
KINDS = ["counter_claims", "debt_transfer", "advance_offset", "inter_organization"]
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "debt_offset.json")


def _child(fieldname):
    _doctype, folder, _count = CHILDREN[fieldname]
    return _load(FOLDER.parent / folder / f"{folder}.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def _norm(text):
    return (text or "").replace('"', "'").replace(" ", "")


def make_debt_offset(**values):
    try:
        from beeone_app.tests.factories.settlements import make_debt_offset as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_debt_offset is missing") from exc
    return factory(**values)


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestVzr004DebtOffsetStructure(HiveFirmTestCase):
    def test_doctype_fields_header(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "settlements")
        fields = _fields(meta)
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].get("options"), target)
        self.assertEqual(int(fields["basis"].get("length") or 0), 250)
        self.assertEqual(int(fields["document_amount"].get("precision") or 2), 2)
        for fieldname, (doctype, _folder, _count) in CHILDREN.items():
            with self.subTest(table=fieldname):
                self.assertEqual(fields[fieldname].get("fieldtype"), "Table")
                self.assertEqual(fields[fieldname].get("options"), doctype)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Settlements")
        for doctype, _folder, _count in CHILDREN.values():
            self.assertTrue(frappe.db.get_value("DocType", doctype, "istable"), doctype)

    def test_operation_kind_options(self):
        field = _fields(_header())["operation_kind"]
        self.assertEqual(_options(field), KINDS)
        self.assertEqual(field.get("default"), "counter_claims")

    def test_mandatory_flags(self):
        fields = _fields(_header())
        for fieldname in ("posting_date", "operation_kind", "organization"):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"))
        for fieldname in ("counterparty", "second_organization", "second_counterparty", "basis", "responsible", "comment"):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"))
        self.assertEqual(_norm(fields["counterparty"].get("mandatory_depends_on")), "eval:doc.operation_kind!='debt_transfer'")
        self.assertEqual(_norm(fields["counterparty"].get("depends_on")), "eval:doc.operation_kind!='debt_transfer'")
        for fieldname in ("second_organization", "second_counterparty"):
            with self.subTest(fieldname=fieldname):
                self.assertEqual(
                    _norm(fields[fieldname].get("mandatory_depends_on")), "eval:doc.operation_kind=='inter_organization'"
                )
                # the second counterparty is also the creditor card of «Зустрічні вимоги» (user 2026-11-25)
                expected = (
                    "eval:['inter_organization','counter_claims'].includes(doc.operation_kind)"
                    if fieldname == "second_counterparty"
                    else "eval:doc.operation_kind=='inter_organization'"
                )
                self.assertEqual(_norm(fields[fieldname].get("depends_on")), expected)
        for fieldname in ("basis", "responsible", "comment"):
            self.assertFalse(fields[fieldname].get("mandatory_depends_on"), fieldname)

    def test_required_fields_enforced_on_save(self):
        template = make_debt_offset()
        for omitted in ("organization", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        doc = _clean_copy(template)
        doc.counterparty = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)
        # a debt transfer needs no header counterparty
        make_debt_offset(operation_kind="debt_transfer")

    def test_document_amount_readonly(self):
        self.assertTrue(_fields(_header())["document_amount"].get("read_only"))

    def _columns(self, fieldname):
        meta = _child(fieldname)
        doctype, folder, _count = CHILDREN[fieldname]
        self.assertEqual(meta.get("name"), doctype)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "settlements")
        importlib.import_module(f"beeone_app.settlements.doctype.{folder}.{folder}")
        self.assertTrue(frappe.db.exists("DocType", doctype))
        columns = {
            f["fieldname"] for f in meta["fields"] if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
        }
        self.assertEqual(columns, STORED[fieldname])
        return _fields(meta)

    def _check_pair(self, fields, name):
        self.assertEqual(fields[f"{name}_type"]["fieldtype"], "Link")
        self.assertEqual(fields[f"{name}_type"]["options"], "DocType")
        self.assertTrue(fields[f"{name}_type"].get("hidden"))
        self.assertEqual(fields[name]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields[name]["options"], f"{name}_type")

    def _check_debt_columns(self, fields):
        self.assertEqual(fields["contract"]["options"], "Counterparty Contract")
        self.assertTrue(fields["contract"].get("reqd"))
        self.assertEqual(fields["mirror_contract"]["fieldtype"], "Link")
        self.assertEqual(fields["mirror_contract"]["options"], "Counterparty Contract")
        self.assertEqual(fields["settlement_type"]["fieldtype"], "Select")
        self.assertEqual(_options(fields["settlement_type"]), ["debt", "advance"])
        self.assertEqual(fields["settlement_type"].get("default"), "debt")
        self.assertTrue(fields["settlement_type"].get("reqd"))
        self.assertEqual(fields["settlement_amount"]["fieldtype"], "Currency")
        self.assertTrue(fields["settlement_amount"].get("reqd"))
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self._check_pair(fields, "settlement_document")

    def test_customer_debts_columns(self):
        fields = self._columns("customer_debts")
        self._check_debt_columns(fields)
        self.assertEqual(fields["customer_order"]["fieldtype"], "Link")
        self.assertEqual(fields["customer_order"]["options"], "Customer Order")
        self.assertNotIn("supplier_order", fields)

    def test_supplier_debts_columns(self):
        fields = self._columns("supplier_debts")
        self._check_debt_columns(fields)
        self.assertEqual(fields["supplier_order"]["fieldtype"], "Link")
        self.assertEqual(fields["supplier_order"]["options"], "Supplier Order")
        self.assertNotIn("customer_order", fields)

    def test_debt_transfers_columns(self):
        fields = self._columns("debt_transfers")
        self.assertEqual(fields["ledger_kind"]["fieldtype"], "Select")
        self.assertEqual(_options(fields["ledger_kind"]), ["customer", "supplier"])
        self.assertEqual(fields["ledger_kind"].get("default"), "customer")
        for fieldname in ("from_counterparty", "to_counterparty"):
            self.assertEqual(fields[fieldname]["options"], "Counterparty")
        for fieldname in ("from_contract", "to_contract"):
            self.assertEqual(fields[fieldname]["options"], "Counterparty Contract")
        self.assertEqual(_options(fields["settlement_type"]), ["debt", "advance"])
        self.assertEqual(fields["settlement_type"].get("default"), "debt")
        self._check_pair(fields, "from_document")
        self._check_pair(fields, "to_document")
        for fieldname in ("ledger_kind", "from_counterparty", "from_contract", "to_counterparty", "to_contract", "settlement_amount"):
            self.assertTrue(fields[fieldname].get("reqd"), fieldname)

    def test_advance_rows_columns(self):
        fields = self._columns("advance_rows")
        self.assertEqual(_options(fields["ledger_kind"]), ["customer", "supplier"])
        self.assertEqual(fields["ledger_kind"].get("default"), "customer")
        self.assertEqual(fields["contract"]["options"], "Counterparty Contract")
        self._check_pair(fields, "advance_document")
        self._check_pair(fields, "debt_document")
        self.assertEqual(fields["settlement_amount"]["fieldtype"], "Currency")

    def test_tables_depend_on_operation_kind(self):
        fields = _fields(_header())
        for fieldname in ("customer_debts", "supplier_debts"):
            depends = _norm(fields[fieldname].get("depends_on"))
            with self.subTest(table=fieldname):
                self.assertIn("counter_claims", depends)
                self.assertIn("inter_organization", depends)
                self.assertNotIn("debt_transfer", depends)
                self.assertNotIn("advance_offset", depends)
        for fieldname, kind in (("debt_transfers", "debt_transfer"), ("advance_rows", "advance_offset")):
            depends = _norm(fields[fieldname].get("depends_on"))
            with self.subTest(table=fieldname):
                self.assertIn(kind, depends)
                for other in KINDS:
                    if other != kind:
                        self.assertNotIn(other, depends)

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.DebtOffset, HiveFirmDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ВЗ",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        first = make_debt_offset(organization=organization, posting_date="2026-12-30")
        second = make_debt_offset(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ВЗ-26-00000001")
        self.assertEqual(second.name, "ВЗ-26-00000002")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ВЗ-26-00000003")

    def test_numbering_resets_each_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        for expected in range(1, 5):
            doc = make_debt_offset(organization=organization, posting_date="2026-12-30")
            self.assertEqual(doc.name, f"ВЗ-26-{expected:08d}")
        next_year = make_debt_offset(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ВЗ-27-00000001")

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.settlements.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        from beeone_app.tests.base import desk_names
        self.assertIn(DOCTYPE, desk_names(platform.DESK[DESK_KEY]))

    def test_registry_collects_parts(self):
        """Code added in debt_offset_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_debt_offset()
        module_name = "debt_offset_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.settlements.doctype.debt_offset.{module_name}"
        calls = []
        sys.modules["_hf_vzr004_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_vzr004_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_vzr004_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'vzr004'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(full_name, sys.modules, "the controller must import debt_offset_*_checks.py by itself")
            fresh = controller.DebtOffset(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "vzr004"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "vzr004"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_vzr004_calls", None)
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            if FOLDER.is_dir():
                importlib.import_module(CONTROLLER)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for role in ("Бухгалтер-обліковець", "Керівник"):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(permissions[role].get(ptype))
        manager = permissions["Менеджер з продажу"]
        self.assertTrue(manager.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(manager=ptype):
                self.assertFalse(manager.get(ptype))
        self.assertEqual(
            {role for role in permissions if role != "Адміністратор"},
            {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу"},
        )

    def test_permissions_roles(self):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row, make_supplier_settlements_row

        template = make_debt_offset()
        foreign = make_debt_offset()
        # posting offsets the debts that exist: «Сума в рядку {n} перевищує залишок боргу» (debt_offset_posting_checks)
        for make_row, table in ((make_customer_settlements_row, "customer_debts"), (make_supplier_settlements_row, "supplier_debts")):
            row = template.get(table)[0]
            make_row(template.counterparty, row.contract, row.settlement_amount, posting_date="2026-06-01")

        for role in ("Бухгалтер-обліковець", "Керівник"):
            with self.subTest(role=role), self.as_user([role]):
                for ptype in ("read", "create", "write", "submit", "cancel"):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype), f"{role}: {ptype}")
                self.assertIn(foreign.name, frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"))
                own = _clean_copy(template)
                own.insert()
                own.comment = f"edited by {role}"
                own.save()
                own.submit()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
                own.cancel()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"), [foreign.name])
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(manager=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(PERMISSION_ERRORS):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "manager edit"
            with self.assertRaises(PERMISSION_ERRORS):
                doc.save()
            with self.assertRaises(PERMISSION_ERRORS):
                doc.submit()

        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name")
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            with self.assertRaises(PERMISSION_ERRORS):
                _clean_copy(template).insert()

    def test_factory_creates_valid_document(self):
        doc = make_debt_offset()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "counter_claims")
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.customer_debts), 1)
        self.assertEqual(len(doc.supplier_debts), 1)
        self.assertEqual(doc.customer_debts[0].settlement_amount, doc.supplier_debts[0].settlement_amount)
        kinds = {
            frappe.db.get_value("Counterparty Contract", row.contract, "contract_kind")
            for row in (doc.customer_debts[0], doc.supplier_debts[0])
        }
        self.assertEqual(kinds, {"with_customer", "with_supplier"})
        counterparty = frappe.db.get_value("Counterparty", doc.counterparty, ["is_customer", "is_supplier"], as_dict=True)
        self.assertTrue(counterparty.is_customer and counterparty.is_supplier)

        transfer = make_debt_offset(operation_kind="debt_transfer")
        self.assertEqual(transfer.operation_kind, "debt_transfer")
        self.assertEqual(len(transfer.debt_transfers), 1)
        self.assertEqual(len(transfer.customer_debts or []), 0)
        self.assertTrue(frappe.db.exists(DOCTYPE, transfer.name))
        self.assertEqual(len(frappe.get_doc(DOCTYPE, transfer.name).debt_transfers), 1)
        self.assertNotEqual(doc.name, transfer.name)

    def test_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        for key in [DOCTYPE] + [name for name, _f, _c in CHILDREN.values()]:
            with self.subTest(doctype=key):
                self.assertTrue({t for t in by_source.get(key, set()) if t.strip()}, f"no uk translation of '{key}'")
        metas = [_header()] + [_child(name) for name in CHILDREN]
        for meta in metas:
            for field in meta["fields"]:
                label = field.get("label")
                if not label or field.get("hidden") and not field.get("reqd"):
                    continue
                with self.subTest(doctype=meta["name"], field=field["fieldname"]):
                    self.assertTrue(
                        {t for t in by_source.get(label, set()) if t.strip()}, f"no uk translation of '{label}'"
                    )
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
