# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-010: Register «Consignment Stock» (Accumulation: Balance) — structure, rights, helper.

Source of truth: docs/склад/регістр-запаси-на-комісії.md («Структура», «Контроль»). The control «Недостатньо комісійних
запасів» belongs to SKL-015, totals and indexes to SKL-018: not tested here.

Decisions on gaps of the docs/spec (the task's handoff records them):
- «RLS за групами доступу» for `counterparty`: a user with a User Permission on a Counterparty Access Group sees only
  the rows whose counterparty belongs to that group (the platform alone filters by the linked DocType, so it needs the
  has_permission / permission_query_conditions hooks of the register). A User Permission on the Counterparty itself is
  honoured by the platform (`restrict_rows`).
- The docs name no read roles; the tests use «Бухгалтер-обліковець» and the administrator only.
- The docs give no uk text of the register name: any translation that mentions «комісі» is accepted.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Consignment Stock"
APP = Path(__file__).resolve().parents[2]
REGISTER_JSON = APP / "inventory" / "doctype" / "consignment_stock" / "consignment_stock.json"
UK_CSV = APP / "inventory" / "translations" / "uk.csv"

DIMENSIONS = ["organization", "kind", "state", "counterparty", "contract", "item", "item_variant", "batch"]
LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
}
RESTRICTED = {"organization", "counterparty"}


def _data():
    assert REGISTER_JSON.is_file(), f"DocType definition is missing: {REGISTER_JSON}"
    return json.loads(REGISTER_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _options(field):
    return [o for o in (field.get("options") or "").split("\n") if o]


class TestSkl010ConsignmentStockStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles, **permissions):
        """Session user with the roles and User Permissions: allow DocType -> list of values."""
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for allow, values in permissions.items():
            for value in values:
                frappe.get_doc(
                    {
                        "doctype": "User Permission",
                        "user": user.name,
                        "allow": allow.replace("_", " "),
                        "for_value": value,
                    }
                ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    def _dims(self, **override):
        """Organization, counterparty, its contract and an item: unique per call."""
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.products import make_item

        organization = make_organization().name
        counterparty = override.pop("counterparty", None) or make_counterparty().name
        contract = make_counterparty_contract(counterparty=counterparty, organization=organization).name
        dims = {
            "organization": organization,
            "counterparty": counterparty,
            "contract": contract,
            "item": make_item().name,
        }
        dims.update(override)
        return dims

    # ------------------------------------------------------------------ structure

    def test_dimensions_list(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "inventory")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        self.assertEqual([row.fieldname for row in reg.fields if row.role == "Dimension"], DIMENSIONS)
        self.assertEqual([row.fieldname for row in reg.fields if row.role == "Resource"], ["qty", "amount"])
        fields = _fields()
        for name, doctype in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)

    def test_restrict_rows_organization_and_counterparty(self):
        restricted = {row.fieldname: bool(row.restrict_rows) for row in _register().fields}
        for name in DIMENSIONS:
            with self.subTest(restrict_rows=name):
                self.assertEqual(restricted[name], name in RESTRICTED)

    def test_kind_state_options(self):
        fields = _fields()
        self.assertEqual(fields["kind"]["fieldtype"], "Select")
        self.assertEqual(_options(fields["kind"]), ["transferred", "accepted"])
        self.assertEqual(fields["state"]["fieldtype"], "Select")
        self.assertEqual(_options(fields["state"]), ["on_hand", "sold"])
        from beeone_app.inventory.enums import CONSIGNMENT_KIND, CONSIGNMENT_STATE

        self.assertEqual(tuple(_options(fields["kind"])), CONSIGNMENT_KIND)
        self.assertEqual(tuple(_options(fields["state"])), CONSIGNMENT_STATE)

    def test_resources_and_control(self):
        fields = _fields()
        self.assertEqual(fields["qty"]["fieldtype"], "Float")
        self.assertEqual(str(fields["qty"].get("precision")), "3")
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        self.assertEqual([row.fieldname for row in _register().control_negative], ["qty"])

    # ------------------------------------------------------------------ direct write

    def test_direct_write_forbidden(self):
        dims = self._dims()
        doc = frappe.get_doc({"doctype": REGISTER, **dims, "kind": "accepted", "state": "on_hand", "qty": 5})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"item": dims["item"]}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.inventory import put_consignment

        dims = self._dims()
        put_consignment(**dims, kind="accepted", state="on_hand", qty=3)
        name = frappe.db.get_value(REGISTER, {"item": dims["item"]}, "name")
        self.assertTrue(name)
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        for role in ["Бухгалтер-обліковець", "Адміністратор"]:
            with self.subTest(role=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "create"))
                self.assertFalse(frappe.has_permission(REGISTER, "write", doc=name))
                self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=name))

    def test_rights_hooks_registered(self):
        self.assertTrue(frappe.get_hooks("has_permission").get(REGISTER), "has_permission hook is missing")
        self.assertTrue(
            frappe.get_hooks("permission_query_conditions").get(REGISTER), "permission_query_conditions hook is missing"
        )

    # ------------------------------------------------------------------ helper

    def test_put_consignment_balance(self):
        from beeone_app.tests.factories.inventory import balance, put_consignment

        dims = self._dims()
        registrar = put_consignment(**dims, kind="accepted", state="on_hand", qty=8, amount=400)
        self.assertEqual(registrar.doctype, "Register Fixture")
        self.assertEqual(registrar.docstatus, 1)
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="on_hand"), {"qty": 8, "amount": 400})
        self.assertEqual(balance(REGISTER, **dims, kind="transferred", state="on_hand"), {"qty": 0, "amount": 0})
        put_consignment(**dims, kind="accepted", state="on_hand", qty=3, amount=150, movement="expense")
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="on_hand"), {"qty": 5, "amount": 250})

    def test_state_is_separate_key(self):
        from beeone_app.tests.factories.inventory import balance, put_consignment

        dims = self._dims()
        put_consignment(**dims, kind="accepted", state="on_hand", qty=8, amount=400)
        put_consignment(**dims, kind="accepted", state="sold", qty=3, amount=150)
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="on_hand")["qty"], 8)
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="sold")["qty"], 3)
        put_consignment(**dims, kind="accepted", state="sold", qty=3, amount=150, movement="expense")
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="on_hand")["qty"], 8)
        self.assertEqual(balance(REGISTER, **dims, kind="accepted", state="sold")["qty"], 0)

    # ------------------------------------------------------------------ rights

    def _two_rows(self, **groups):
        """Two rows of one organization for counterparties a and b: (dims_a, dims_b, row_a, row_b)."""
        from beeone_app.tests.factories.inventory import put_consignment

        dims_a = self._dims(**({"counterparty": groups["a"]} if "a" in groups else {}))
        dims_b = self._dims(**({"counterparty": groups["b"]} if "b" in groups else {}))
        put_consignment(**dims_a, kind="transferred", state="on_hand", qty=1)
        put_consignment(**dims_b, kind="transferred", state="on_hand", qty=2)
        row_a = frappe.db.get_value(REGISTER, {"item": dims_a["item"]}, "name")
        row_b = frappe.db.get_value(REGISTER, {"item": dims_b["item"]}, "name")
        self.assertTrue(row_a and row_b)
        return dims_a, dims_b, row_a, row_b

    def test_rls_by_counterparty_group(self):
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_access_group

        group_a = make_counterparty_access_group().name
        group_b = make_counterparty_access_group().name
        cp_a = make_counterparty(access_group=group_a).name
        cp_b = make_counterparty(access_group=group_b).name
        _, _, row_a, row_b = self._two_rows(a=cp_a, b=cp_b)
        names = ["in", [row_a, row_b]]
        with self._user(["Бухгалтер-обліковець"], Counterparty_Access_Group=[group_a]):
            self.assertEqual(frappe.get_list(REGISTER, filters={"name": names}, pluck="name"), [row_a])
            self.assertTrue(frappe.has_permission(REGISTER, "read", doc=row_a))
            self.assertFalse(frappe.has_permission(REGISTER, "read", doc=row_b))
        with self._user(["Бухгалтер-обліковець"], Counterparty_Access_Group=[group_a, group_b]):
            visible = frappe.get_list(REGISTER, filters={"name": names}, pluck="name")
            self.assertEqual(sorted(visible), sorted([row_a, row_b]))
        with self._user(["Бухгалтер-обліковець"], Counterparty_Access_Group=[group_b]):
            self.assertEqual(frappe.get_list(REGISTER, filters={"name": names}, pluck="name"), [row_b])

    def test_rls_by_counterparty(self):
        _, dims_b, row_a, row_b = self._two_rows()
        with self._user(["Бухгалтер-обліковець"], Counterparty=[dims_b["counterparty"]]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(visible, [row_b])
            self.assertFalse(frappe.has_permission(REGISTER, "read", doc=row_a))

    def test_rls_by_organization(self):
        _, dims_b, row_a, row_b = self._two_rows()
        with self._user(["Бухгалтер-обліковець"], Organization=[dims_b["organization"]]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(visible, [row_b])

    # ------------------------------------------------------------------ translations

    def test_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertTrue(
            any("комісі" in text.lower() for text in by_source.get(REGISTER, set())),
            f"no uk translation of '{REGISTER}' that mentions «комісі»",
        )
        for name, field in _fields().items():
            if field["fieldtype"] in ("Section Break", "Column Break", "Tab Break"):
                continue
            label = field.get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertTrue(by_source.get(label), f"no uk translation of the label '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
