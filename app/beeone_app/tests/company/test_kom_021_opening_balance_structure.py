# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Opening Balance Entry"
SUBSECTION = "Введення початкових залишків"
READ_ROLES = ["Адміністратор", "Бухгалтер-обліковець", "Керівник"]
NO_ACCESS_ROLES = ["Менеджер з продажу", "Комірник"]
PERM_ERRORS = (frappe.PermissionError, PermissionError)

# table field -> (child DocType, directory)
TABLES = {
    "inventory": ("Opening Balance Inventory", "opening_balance_inventory"),
    "cash": ("Opening Balance Cash", "opening_balance_cash"),
    "customer_settlements": ("Opening Balance Customer Settlement", "opening_balance_customer_settlement"),
    "supplier_settlements": ("Opening Balance Supplier Settlement", "opening_balance_supplier_settlement"),
    "advance_holders": ("Opening Balance Advance Holder", "opening_balance_advance_holder"),
    "payroll_settlements": ("Opening Balance Payroll", "opening_balance_payroll"),
    "fixed_assets": ("Opening Balance Asset", "opening_balance_asset"),
    "inventory_serials": ("Opening Balance Serial", "opening_balance_serial"),
    "commission_stock": ("Opening Balance Commission", "opening_balance_commission"),
}

STOCK_COLUMNS = {
    "item": ("Link", "Item"),
    "item_variant": ("Link", "Item Variant"),
    "batch": ("Link", "Item Batch"),
    "qty": ("Float", None),
    "uom_doctype": ("Select", None),
    "uom": ("Dynamic Link", "uom_doctype"),
    "conversion_factor": ("Float", None),
    "price": ("Currency", None),
    "amount": ("Currency", None),
}
CURRENCY_COLUMNS = {
    "currency": ("Link", "Currency"),
    "exchange_rate": ("Float", None),
    "exchange_multiplicity": ("Int", None),
}
SETTLEMENT_COLUMNS = {
    "counterparty": ("Link", "Counterparty"),
    "contract": ("Link", "Counterparty Contract"),
    "settlement_type": ("Select", None),
    "settlement_self": ("Check", None),
    "settlement_document_type": ("Link", "DocType"),
    "settlement_document": ("Dynamic Link", "settlement_document_type"),
    "payment_due_date": ("Date", None),
    "overdue": ("Check", None),
    **CURRENCY_COLUMNS,
    "amount_currency": ("Currency", None),
    "amount": ("Currency", None),
}


class TestKom021OpeningBalanceStructure(BeeOneTestCase):
    """Structure, permission, desk and factory contracts for KOM-021: Opening Balance Entry, per docs/компанія/введення-початкових-залишків.md."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _json(self, directory: str) -> dict:
        path = self._app_root() / "company" / "doctype" / directory / f"{directory}.json"
        self.assertTrue(path.is_file(), f"DocType JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _header(self) -> dict:
        return self._json("opening_balance_entry")

    def _fields_of(self, data: dict) -> dict:
        return {f["fieldname"]: f for f in data.get("fields", []) if f.get("fieldname")}

    def _header_fields(self) -> dict:
        return self._fields_of(self._header())

    def _child_fields(self, table: str) -> dict:
        data = self._json(TABLES[table][1])
        self.assertEqual(data.get("name"), TABLES[table][0])
        self.assertTrue(int(data.get("istable") or 0), f"{TABLES[table][0]} must be a child table")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        return self._fields_of(data)

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Opening Balance Entry is not installed")

    def _raw_values(self, **overrides):
        """Values for a direct insert; the organization is created before any role switch."""
        self._installed()
        org = self._factory("make_organization")()
        values = {
            "doctype": DOCTYPE,
            "posting_date": "2026-01-31",
            "posting_time": "23:59:59",
            "operation_kind": "cash",
            "organization": org.name,
        }
        values.update(overrides)
        return values

    def _assert_columns(self, fields: dict, expected: dict):
        for fieldname, (fieldtype, options) in expected.items():
            with self.subTest(column=fieldname):
                self.assertIn(fieldname, fields, f"Column '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if options is not None:
                    self.assertEqual(fields[fieldname].get("options"), options)

    def _assert_precision(self, fields: dict, names, precision: int):
        for name in names:
            with self.subTest(precision_of=name):
                self.assertEqual(str(fields[name].get("precision")), str(precision))

    def _assert_read_only(self, fields: dict, names):
        for name in names:
            with self.subTest(read_only=name):
                self.assertTrue(int(fields[name].get("read_only") or 0), f"{name} must be read-only")

    # ------------------------------------------------------------------ header

    def test_header_fields(self):
        data = self._header()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields_of(data)
        expected = {
            "posting_date": ("Date", None),
            "posting_time": ("Time", None),
            "operation_kind": ("Select", None),
            "organization": ("Link", "Organization"),
            "business_unit": ("Link", "Business Unit"),
            "responsible": ("Link", "Employee"),
            "comment": ("Text", None),
            "document_amount": ("Currency", None),
            "deletion_mark": ("Check", None),
        }
        self._assert_columns(fields, expected)
        for name in ("posting_date", "posting_time", "operation_kind", "organization"):
            with self.subTest(required=name):
                self.assertTrue(int(fields[name].get("reqd") or 0), f"{name} must be required")
        for name in ("business_unit", "responsible", "comment", "document_amount", "deletion_mark"):
            with self.subTest(optional=name):
                self.assertFalse(int(fields[name].get("reqd") or 0), f"{name} must not be required in the structure")
        self.assertEqual(str(fields["document_amount"].get("precision")), "2")
        self.assertTrue(int(fields["document_amount"].get("read_only") or 0))

    def test_no_autoname_no_title_no_hierarchy(self):
        data = self._header()
        self.assertEqual(data.get("autoname"), "numbering", "the numbering of the documents (KOM-190)")
        self.assertEqual(data.get("title_field"), "number", "the «Номер» is the title (T-2739)")
        self.assertFalse(data.get("is_tree"))

    def test_operation_kind_options(self):
        from beeone_app.company import enums

        field = self._header_fields()["operation_kind"]
        self.assertEqual(field.get("options"), enums.options("opening_balance_kind"))
        values = field["options"].split("\n")
        self.assertEqual(len(values), 9)
        self.assertEqual(values[0], "inventory")
        self.assertEqual(field.get("default"), "inventory")

    def test_is_submittable_and_class(self):
        data = self._header()
        self.assertEqual(int(data.get("is_submittable") or 0), 1)
        self.assertIn("deletion_mark", self._header_fields())
        try:
            mod = importlib.import_module("beeone_app.company.doctype.opening_balance_entry.opening_balance_entry")
        except ImportError as exc:
            self.fail(f"Opening Balance Entry controller module is missing: {exc}")
        from beeone_app.core.document import BeeOneDocument

        cls = getattr(mod, "OpeningBalanceEntry", None)
        self.assertIsNotNone(cls, "Class OpeningBalanceEntry is missing")
        self.assertTrue(issubclass(cls, BeeOneDocument))

    def test_owner_is_standard_field(self):
        """owner — стандартне поле Frappe «Автор»; окремого поля owner у структурі немає."""
        self.assertNotIn("owner", self._header_fields())
        self._installed()
        doc = self._factory("make_opening_balance_entry")()
        self.assertTrue(doc.owner)
        self.assertTrue(frappe.db.exists("User", doc.owner))

    # ------------------------------------------------------------------ child tables

    def test_child_tables_declared(self):
        fields = self._header_fields()
        tables = {f["fieldname"]: f.get("options") for f in self._header().get("fields", []) if f.get("fieldtype") == "Table"}
        self.assertEqual(len(tables), 9)
        for table, (child, _directory) in TABLES.items():
            with self.subTest(table=table):
                self.assertIn(table, fields)
                self.assertEqual(fields[table].get("fieldtype"), "Table")
                self.assertEqual(fields[table].get("options"), child)
                self._child_fields(table)

    def test_inventory_columns(self):
        fields = self._child_fields("inventory")
        self._assert_columns(
            fields,
            {"bin": ("Link", "Storage Bin"), **STOCK_COLUMNS},
        )
        self._assert_precision(fields, ["qty", "conversion_factor"], 3)
        self._assert_precision(fields, ["price", "amount"], 2)
        self._assert_read_only(fields, ["conversion_factor"])
        self.assertEqual(int(fields["uom_doctype"].get("hidden") or 0), 1)
        self.assertEqual(fields["uom_doctype"].get("options").split("\n"), ["UOM", "Item UOM"])

    def test_cash_columns(self):
        fields = self._child_fields("cash")
        self._assert_columns(
            fields,
            {
                "cash_type": ("Select", None),
                "cash_box": ("Link", "Cash Box"),
                "bank_account": ("Link", "Bank Account"),
                **CURRENCY_COLUMNS,
                "amount": ("Currency", None),
                "amount_accounting": ("Currency", None),
            },
        )
        self.assertEqual(fields["cash_type"].get("options").split("\n"), ["cash", "bank"])
        self.assertEqual(str(fields["exchange_rate"].get("precision")), "4")
        self._assert_precision(fields, ["amount", "amount_accounting"], 2)
        self._assert_read_only(fields, ["amount_accounting"])

    def test_settlement_columns_same_for_customers_and_suppliers(self):
        customers = self._child_fields("customer_settlements")
        suppliers = self._child_fields("supplier_settlements")
        self._assert_columns(customers, SETTLEMENT_COLUMNS)
        self._assert_columns(suppliers, SETTLEMENT_COLUMNS)
        self._assert_columns(customers, {"order": ("Link", "Customer Order")})
        self._assert_columns(suppliers, {"order": ("Link", "Supplier Order")})

        def shape(fields):
            return {
                name: (f.get("fieldtype"), f.get("options"), f.get("precision"), int(f.get("read_only") or 0), int(f.get("hidden") or 0))
                for name, f in fields.items()
                if name != "order"
            }

        self.assertEqual(shape(customers), shape(suppliers))
        for fields in (customers, suppliers):
            self.assertEqual(fields["settlement_type"].get("options").split("\n"), ["debt", "advance"])
            self.assertEqual(int(fields["settlement_self"].get("hidden") or 0), 1)
            self.assertEqual(str(fields["settlement_self"].get("default")), "1")
            self.assertEqual(int(fields["settlement_document_type"].get("hidden") or 0), 1)
            self._assert_precision(fields, ["amount_currency", "amount"], 2)
            self.assertEqual(str(fields["exchange_rate"].get("precision")), "4")
            self._assert_read_only(fields, ["amount"])

    def test_advance_holders_columns(self):
        fields = self._child_fields("advance_holders")
        self._assert_columns(
            fields,
            {
                "employee": ("Link", "Employee"),
                **CURRENCY_COLUMNS,
                "amount_currency": ("Currency", None),
                "amount": ("Currency", None),
            },
        )
        self._assert_precision(fields, ["amount_currency", "amount"], 2)
        self.assertEqual(str(fields["exchange_rate"].get("precision")), "4")
        self._assert_read_only(fields, ["amount"])

    def test_payroll_columns(self):
        fields = self._child_fields("payroll_settlements")
        self._assert_columns(
            fields,
            {"employee": ("Link", "Employee"), "pay_period": ("Date", None), "amount": ("Currency", None)},
        )
        self._assert_precision(fields, ["amount"], 2)

    def test_asset_columns(self):
        fields = self._child_fields("fixed_assets")
        self._assert_columns(
            fields,
            {
                "asset": ("Link", "Fixed Asset"),
                "department": ("Link", "Business Unit"),
                "acceptance_date": ("Date", None),
                "initial_cost": ("Currency", None),
                "accumulated_depreciation": ("Currency", None),
                "residual_value": ("Currency", None),
                "depreciation_method": ("Select", None),
                "useful_life_months": ("Int", None),
                "remaining_life_months": ("Int", None),
            },
        )
        self.assertEqual(
            fields["depreciation_method"].get("options").split("\n"),
            ["straight_line", "reducing_balance", "accelerated_reducing", "cumulative", "production"],
        )
        self._assert_precision(fields, ["initial_cost", "accumulated_depreciation", "residual_value"], 2)
        self._assert_read_only(fields, ["residual_value"])

    def test_serial_columns(self):
        fields = self._child_fields("inventory_serials")
        self._assert_columns(
            fields,
            {
                "inventory_idx": ("Int", None),
                "serial_number": ("Link", "Serial Number"),
                "bin": ("Link", "Storage Bin"),
            },
        )
        self.assertTrue(int(fields["inventory_idx"].get("reqd") or 0))
        self.assertTrue(int(fields["serial_number"].get("reqd") or 0))
        self.assertFalse(int(fields["bin"].get("reqd") or 0))

    def test_commission_columns(self):
        fields = self._child_fields("commission_stock")
        self._assert_columns(
            fields,
            {"counterparty": ("Link", "Counterparty"), "contract": ("Link", "Counterparty Contract"), **STOCK_COLUMNS},
        )
        self._assert_precision(fields, ["qty", "conversion_factor"], 3)
        self._assert_precision(fields, ["price", "amount"], 2)
        self._assert_read_only(fields, ["conversion_factor"])
        self.assertEqual(int(fields["uom_doctype"].get("hidden") or 0), 1)

    def test_child_columns_not_required_except_serials(self):
        """Обов'язковість колонок у структурі не ставиться; виняток — серійні номери."""
        for table in TABLES:
            if table == "inventory_serials":
                continue
            for name, field in self._child_fields(table).items():
                with self.subTest(table=table, column=name):
                    self.assertFalse(int(field.get("reqd") or 0), f"{table}.{name} must not be required in the structure")

    # ------------------------------------------------------------------ permissions

    def test_permission_matrix_in_json(self):
        perms = [p for p in self._header().get("permissions", []) if int(p.get("permlevel") or 0) == 0]
        by_role = {}
        for p in perms:
            by_role.setdefault(p["role"], set()).update(
                k for k in ("read", "create", "write", "submit", "cancel", "delete") if int(p.get(k) or 0)
            )
        self.assertEqual(set(by_role), set(READ_ROLES))
        full = {"read", "create", "write", "submit", "cancel"}
        self.assertEqual(by_role["Бухгалтер-обліковець"], full)
        self.assertEqual(by_role["Адміністратор"], full | {"delete"})
        self.assertEqual(by_role["Керівник"], {"read"})

    def test_permissions_read_roles(self):
        """Адміністратор, Бухгалтер-обліковець, Керівник читають; Менеджер з продажу і Комірник — PermissionError."""
        self._installed()
        doc = self._factory("make_opening_balance_entry")()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])
        for role in NO_ACCESS_ROLES:
            with self.subTest(no_access=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc.name))
                with self.assertRaises(PERM_ERRORS):
                    frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name")

    def test_permissions_write_roles(self):
        """Бухгалтер-обліковець створює, змінює і проводить; Керівник створити не може."""
        # the balances are entered on a date before the accounting start (KOM-207)
        self._factory("make_beeone_settings")(accounting_start_date="2026-02-01")
        values = self._raw_values()
        # posting needs the rows of the chosen kind: the main cash box of the organization with 100 UAH
        box = frappe.db.get_value("Cash Box", {"organization": values["organization"]}, "name")
        values["cash"] = [{"cash_type": "cash", "cash_box": box, "currency": "UAH", "amount": 100,
                           "exchange_rate": 1, "exchange_multiplicity": 1, "amount_accounting": 100}]
        manager_values = self._raw_values()
        with self.as_user(["Бухгалтер-обліковець"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
            doc.comment = "змінено бухгалтером"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено бухгалтером")
            doc.submit()
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "docstatus")), 1)
        with self.as_user(["Керівник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(PERM_ERRORS):
                frappe.get_doc(manager_values).insert()
            self.assertFalse(frappe.has_permission(DOCTYPE, "cancel", doc=doc.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "submit", doc=doc.name))
        with self.as_user(["Бухгалтер-обліковець"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "cancel", doc=doc.name))

    def test_no_write_for_other_roles(self):
        values = self._raw_values()
        for role in NO_ACCESS_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
                with self.assertRaises(PERM_ERRORS):
                    frappe.get_doc(values).insert()

    def test_deletion_mark_admin_only(self):
        """deletion_mark: permlevel 1, запис лише «Адміністратор»."""
        self.assertEqual(int(self._header_fields()["deletion_mark"].get("permlevel") or 0), 1)
        level_one_writers = {
            p["role"] for p in self._header().get("permissions", [])
            if int(p.get("permlevel") or 0) == 1 and int(p.get("write") or 0)
        }
        self.assertEqual(level_one_writers, {"Адміністратор"})

        self._installed()
        doc = self._factory("make_opening_balance_entry")()
        with self.as_user(["Бухгалтер-обліковець"]):
            other = frappe.get_doc(DOCTYPE, doc.name)
            other.deletion_mark = 1
            other.comment = "змінено бухгалтером"
            try:
                other.save()
            except PERM_ERRORS:
                pass
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark") or 0), 0)

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc(DOCTYPE, doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

    # ------------------------------------------------------------------ platform

    def test_desk_entry(self):
        from beeone_app.company.platform import DESK

        found = False
        for item in DESK["company"]:
            if item == DOCTYPE:
                self.fail("Opening Balance Entry must be placed in the subsection, not directly in the section")
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == DOCTYPE:
                found = (item.get("subsection") or item.get("group")) == SUBSECTION
        self.assertTrue(found, f"Opening Balance Entry must be in DESK['Компанія'] subsection '{SUBSECTION}'")

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Бухгалтер-обліковець"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        mine = [i for i in items if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Opening Balance Entry is not visible to a user with read permission")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

        with self.as_user(["Комірник"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertFalse([i for i in items if i.get("doctype") == DOCTYPE])

    def test_posted_editable_registered(self):
        hooks = importlib.import_module("beeone_app.hooks")
        self.assertIn(DOCTYPE, hooks.beeone_posted_editable)
        self.assertNotIn(DOCTYPE, hooks.beeone_change_log_doctypes)
        self.assertIn("Customer Order", hooks.beeone_posted_editable, "the earlier registrations stay")

    def test_no_basis_entries(self):
        hooks = importlib.import_module("beeone_app.hooks")
        for entry in hooks.basis_map:
            with self.subTest(entry=entry):
                self.assertNotIn(DOCTYPE, (entry.get("source"), entry.get("target")))

    def test_no_status_machine(self):
        from beeone_app.core.platform import get_status_machines

        self.assertNotIn(DOCTYPE, get_status_machines())

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        self._installed()
        make = self._factory("make_opening_balance_entry")
        doc = make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "inventory")
        self.assertEqual(str(doc.posting_date), "2026-01-31")
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.get("inventory") or []), 0)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(frappe.db.get_value("Business Unit", doc.business_unit, "unit_type"), "warehouse")

        settings = frappe.get_doc("BeeOne Settings")
        self.assertEqual(str(settings.accounting_start_date), "2026-02-01")
        self.assertEqual(settings.accounting_currency, "UAH")

        second = make()
        self.assertNotEqual(second.name, doc.name)
        self.assertNotEqual(second.organization, doc.organization)

        custom = make(operation_kind="cash", comment="Коментар")
        self.assertEqual(custom.operation_kind, "cash")
        self.assertEqual(custom.comment, "Коментар")

    def test_opening_context(self):
        self._installed()
        context = self._factory("opening_context")()
        self.assertEqual(set(context), {"organization", "business_unit", "currency"})
        self.assertTrue(frappe.db.exists("Organization", context["organization"]))
        self.assertTrue(frappe.db.exists("Business Unit", context["business_unit"]))
        self.assertEqual(context["currency"], "UAH")

    def test_factory_requires_create_permission(self):
        self._installed()
        make = self._factory("make_opening_balance_entry")
        with self.as_user(["Керівник"]):
            with self.assertRaises(PERM_ERRORS):
                make()

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        mapping = {row[0]: row[1] for row in rows if len(row) >= 2 and row[1].strip()}

        self.assertTrue(mapping.get(DOCTYPE), "No uk translation for the DocType name")
        for child, _directory in TABLES.values():
            with self.subTest(doctype=child):
                self.assertTrue(mapping.get(child), f"No uk translation for {child}")
        translated = set(mapping.values())
        for label in ("Каса", "Банківський рахунок", "Борг", "Аванс", "Додатково"):
            with self.subTest(select_label=label):
                self.assertIn(label, translated)

        datas = [self._header()] + [self._json(directory) for _child, directory in TABLES.values()]
        for data in datas:
            for field in data.get("fields", []):
                label = field.get("label")
                if label and field.get("fieldtype") not in ("Section Break", "Column Break"):
                    with self.subTest(doctype=data.get("name"), label=label):
                        self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertNotEqual(frappe._(DOCTYPE, context="company"), DOCTYPE)
        finally:
            if previous:
                frappe.local.lang = previous
