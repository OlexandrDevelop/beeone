# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for BUH-005: Параметри бухобліку — регістр відомостей «Ledger Policy» і зріз на дату.

Acceptance criteria:
- AC1: DocType Ledger Policy створений як періодичний регістр відомостей бухобліку.
- AC2: Реалізовано зріз останніх на дату та фабрику make_ledger_policy.
- AC3: Усі тести test_buh_005_ledger_policy_structure.py проходять (кожен <= 20 с).
"""

import csv
import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

from hivefirm.tests.factories import make_tag


class TestBuh005LedgerPolicyStructure(HiveFirmTestCase):
    """Specification and contract tests for Register 'Ledger Policy' structure (BUH-005)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if frappe is None:
            return

        # Ensure minimal Organization DocType exists for Link field validation in tests
        if not frappe.db.exists("DocType", "Organization"):
            frappe.get_doc({
                "doctype": "DocType",
                "name": "Organization",
                "module": "Company",
                "custom": 1,
                "fields": [
                    {"fieldname": "code", "fieldtype": "Data", "unique": 1},
                    {"fieldname": "title", "fieldtype": "Data", "reqd": 1},
                    {"fieldname": "full_name", "fieldtype": "Data"},
                    {"fieldname": "legal_entity_kind", "fieldtype": "Select", "options": "legal_entity\nindividual_entrepreneur"},
                ],
                "permissions": [
                    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                ],
            }).insert(ignore_permissions=True)
            frappe.db.commit()

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "ledger"
            / "doctype"
            / "ledger_policy"
            / "ledger_policy.json"
        )

    def _load_doctype(self) -> dict:
        path = self._get_doctype_json_path()
        if not path.is_file():
            self.fail(f"DocType 'Ledger Policy' JSON file is missing at: {path}")
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _get_fields_dict(self, meta: dict) -> dict[str, dict]:
        return {field.get("fieldname"): field for field in meta.get("fields", []) if field.get("fieldname")}

    def _load_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.ledger.doctype.ledger_policy.ledger_policy"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Controller module 'ledger_policy.py' is missing: {exc}")
        cls = getattr(mod, "LedgerPolicy", None)
        if cls is None:
            self.fail("Class 'LedgerPolicy' not found in ledger_policy.py")
        return cls

    def _load_policy_module(self):
        try:
            return importlib.import_module("hivefirm.ledger.policy")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Module 'hivefirm.ledger.policy' is missing: {exc}")

    def _get_factory(self):
        try:
            mod = importlib.import_module("hivefirm.tests.factories.ledger")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Factory module 'hivefirm.tests.factories.ledger' is missing: {exc}")
        factory = getattr(mod, "make_ledger_policy", None)
        if factory is None or not callable(factory):
            self.fail("Factory 'make_ledger_policy' not found in hivefirm.tests.factories.ledger")
        return factory

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "ledger" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return {}
        translations = {}
        with csv_path.open("r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _ensure_organization(self, name: str | None = None, legal_entity_kind: str = "legal_entity"):
        """Creates or retrieves a test Organization document."""
        if name is None:
            name = f"Org-{make_tag()}"
        if not frappe.db.exists("Organization", name):
            doc = frappe.get_doc({
                "doctype": "Organization",
                "name": name,
                "title": name,
                "full_name": f"ТОВ {name}",
                "legal_entity_kind": legal_entity_kind,
            })
            doc.insert(ignore_permissions=True)
            return doc
        return frappe.get_doc("Organization", name)

    def _assert_doctype_exists_in_db(self):
        if not frappe.db.exists("DocType", "Ledger Policy"):
            self.fail("DocType 'Ledger Policy' is not registered in the database (missing migrate or definition)")

    def _create_policy_record(self, **overrides):
        """Creates and inserts a Ledger Policy record with administrator permissions."""
        self._assert_doctype_exists_in_db()
        org = overrides.pop("organization", None)
        if not org:
            org_doc = self._ensure_organization()
            org = org_doc.name
        elif not frappe.db.exists("Organization", org):
            self._ensure_organization(org)

        defaults = {
            "doctype": "Ledger Policy",
            "organization": org,
            "period": "2026-01-01",
            "ledger_enabled": 1,
            "statement_form": "small",
            "result_closing_period": "month",
            "comment": "Default test policy",
        }
        defaults.update(overrides)
        doc = frappe.get_doc(defaults)
        doc.insert(ignore_permissions=True)
        return doc

    # -------------------------------------------------------------------------
    # 1. test_register_kind_periodic (AC1)
    # -------------------------------------------------------------------------
    def test_register_kind_periodic(self):
        """AC1: Регістр Ledger Policy має вид 'Information: Periodic', без реєстратора й totals; вимір organization, ресурси за описом."""
        # 1. Platform Register doc check
        if not frappe.db.exists("Register", "Ledger Policy"):
            self.fail("Register 'Ledger Policy' is not registered in platform Register table")

        reg = frappe.get_doc("Register", "Ledger Policy")
        self.assertEqual(
            reg.register_kind,
            "Information: Periodic",
            f"Register 'Ledger Policy' must have register_kind='Information: Periodic', got '{reg.register_kind}'",
        )
        self.assertEqual(
            reg.date_field,
            "period",
            f"Register 'Ledger Policy' must have date_field='period', got '{reg.date_field}'",
        )
        self.assertIn(
            reg.registrar_field,
            (None, False, ""),
            "Register 'Ledger Policy' is independent and must have no registrar_field",
        )
        self.assertIn(
            reg.totals,
            (None, False, "", "None"),
            "Register 'Ledger Policy' must have no totals",
        )

        # Check register fields roles
        reg_fields = {f.fieldname: f for f in reg.fields}
        self.assertIn("organization", reg_fields, "Register 'Ledger Policy' missing 'organization' field")
        self.assertEqual(reg_fields["organization"].role, "Dimension", "organization must have role='Dimension'")
        self.assertTrue(bool(reg_fields["organization"].restrict_rows), "organization dimension must set restrict_rows=1 (RLS)")

        expected_resources = {"ledger_enabled", "statement_form", "result_closing_period"}
        for res_name in expected_resources:
            self.assertIn(res_name, reg_fields, f"Register 'Ledger Policy' missing resource '{res_name}'")
            self.assertEqual(reg_fields[res_name].role, "Resource", f"Field '{res_name}' must have role='Resource'")

        self.assertIn("comment", reg_fields, "Register 'Ledger Policy' missing attribute 'comment'")
        self.assertEqual(reg_fields["comment"].role, "Attribute", "Field 'comment' must have role='Attribute'")

        # 2. DocType JSON check
        doctype_data = self._load_doctype()
        self.assertEqual(doctype_data.get("name"), "Ledger Policy")
        self.assertEqual(str(doctype_data.get("module", "")).strip().lower(), "ledger")
        self.assertEqual(doctype_data.get("issingle", 0), 0)
        self.assertEqual(doctype_data.get("istable", 0), 0)
        self.assertEqual(doctype_data.get("is_submittable", 0), 0)

    # -------------------------------------------------------------------------
    # 2. test_doctype_fields (AC1)
    # -------------------------------------------------------------------------
    def test_doctype_fields(self):
        """AC1: Перевірка типів полів, обов'язковості та довжини реквізитів у ledger_policy.json."""
        doctype_data = self._load_doctype()
        fields = self._get_fields_dict(doctype_data)

        # organization: Link Organization, reqd=1, in_list_view=1
        self.assertIn("organization", fields, "Field 'organization' missing in DocType JSON")
        self.assertEqual(fields["organization"].get("fieldtype"), "Link")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertTrue(bool(fields["organization"].get("reqd")), "organization must be reqd=1")
        self.assertTrue(bool(fields["organization"].get("in_list_view")), "organization must be in_list_view=1")

        # period: Date, reqd=1, in_list_view=1
        self.assertIn("period", fields, "Field 'period' missing in DocType JSON")
        self.assertEqual(fields["period"].get("fieldtype"), "Date")
        self.assertTrue(bool(fields["period"].get("reqd")), "period must be reqd=1")
        self.assertTrue(bool(fields["period"].get("in_list_view")), "period must be in_list_view=1")

        # ledger_enabled: Check
        self.assertIn("ledger_enabled", fields, "Field 'ledger_enabled' missing in DocType JSON")
        self.assertEqual(fields["ledger_enabled"].get("fieldtype"), "Check")

        # statement_form: Select (full, small, micro)
        self.assertIn("statement_form", fields, "Field 'statement_form' missing in DocType JSON")
        self.assertEqual(fields["statement_form"].get("fieldtype"), "Select")
        st_opts = [opt.strip() for opt in str(fields["statement_form"].get("options", "")).splitlines() if opt.strip()]
        for expected_opt in ("full", "small", "micro"):
            self.assertIn(expected_opt, st_opts, f"statement_form options must contain '{expected_opt}'")

        # result_closing_period: Select (month, quarter, year), default month
        self.assertIn("result_closing_period", fields, "Field 'result_closing_period' missing in DocType JSON")
        self.assertEqual(fields["result_closing_period"].get("fieldtype"), "Select")
        rc_opts = [opt.strip() for opt in str(fields["result_closing_period"].get("options", "")).splitlines() if opt.strip()]
        for expected_opt in ("month", "quarter", "year"):
            self.assertIn(expected_opt, rc_opts, f"result_closing_period options must contain '{expected_opt}'")
        self.assertEqual(str(fields["result_closing_period"].get("default", "")).strip(), "month")

        # comment: Data 250
        self.assertIn("comment", fields, "Field 'comment' missing in DocType JSON")
        self.assertEqual(fields["comment"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["comment"].get("length") or 0), 250)

        # Controller class inherits from Document
        controller_cls = self._load_controller_class()
        from frappe.model.document import Document
        self.assertTrue(issubclass(controller_cls, Document), "LedgerPolicy must subclass frappe.model.document.Document")

    # -------------------------------------------------------------------------
    # 3. test_unique_key_enforced_in_db (AC1)
    # -------------------------------------------------------------------------
    def test_unique_key_enforced_in_db(self):
        """AC1: Два записи з однаковими (організація, період) відхиляються унікальним індексом / перевіркою."""
        org_doc = self._ensure_organization()
        self._create_policy_record(organization=org_doc.name, period="2026-01-01", ledger_enabled=1)

        # Attempt to insert second record with identical organization and period
        duplicate_doc = frappe.get_doc({
            "doctype": "Ledger Policy",
            "organization": org_doc.name,
            "period": "2026-01-01",
            "ledger_enabled": 1,
            "statement_form": "full",
            "result_closing_period": "quarter",
        })
        with self.assertRaises(Exception, msg="Duplicate entry with same (organization, period) must raise uniqueness error"):
            duplicate_doc.insert(ignore_permissions=True)

        # Same organization, different period must succeed
        policy_other_period = self._create_policy_record(
            organization=org_doc.name, period="2026-02-01", ledger_enabled=1
        )
        self.assertTrue(frappe.db.exists("Ledger Policy", policy_other_period.name))

        # Different organization, same period must succeed
        org_other = self._ensure_organization()
        policy_other_org = self._create_policy_record(
            organization=org_other.name, period="2026-01-01", ledger_enabled=1
        )
        self.assertTrue(frappe.db.exists("Ledger Policy", policy_other_org.name))

    # -------------------------------------------------------------------------
    # 4. test_slice_last_returns_latest_before_date (AC2)
    # -------------------------------------------------------------------------
    def test_slice_last_returns_latest_before_date(self):
        """AC2: Записи з period 2026-01-01 (quarter) і 2026-04-01 (month): зріз на 2026-03-31 -> quarter, на 2026-04-01 -> month."""
        policy_mod = self._load_policy_module()
        policy_on = getattr(policy_mod, "policy_on", None)
        if policy_on is None or not callable(policy_on):
            self.fail("Function 'policy_on' is not implemented in hivefirm.ledger.policy")

        org = self._ensure_organization().name

        self._create_policy_record(
            organization=org,
            period="2026-01-01",
            statement_form="small",
            result_closing_period="quarter",
            ledger_enabled=1,
        )
        self._create_policy_record(
            organization=org,
            period="2026-04-01",
            statement_form="full",
            result_closing_period="month",
            ledger_enabled=1,
        )

        # Slice on 2026-03-31 -> quarter, small
        p_mar = policy_on(org, "2026-03-31")
        self.assertIsNotNone(p_mar, "policy_on(org, '2026-03-31') must return policy dict")
        res_closing_mar = p_mar.get("result_closing_period") if isinstance(p_mar, dict) else getattr(p_mar, "result_closing_period", None)
        st_form_mar = p_mar.get("statement_form") if isinstance(p_mar, dict) else getattr(p_mar, "statement_form", None)
        self.assertEqual(res_closing_mar, "quarter", f"Expected result_closing_period='quarter', got '{res_closing_mar}'")
        self.assertEqual(st_form_mar, "small", f"Expected statement_form='small', got '{st_form_mar}'")

        # Slice on 2026-04-01 -> month, full
        p_apr = policy_on(org, "2026-04-01")
        self.assertIsNotNone(p_apr, "policy_on(org, '2026-04-01') must return policy dict")
        res_closing_apr = p_apr.get("result_closing_period") if isinstance(p_apr, dict) else getattr(p_apr, "result_closing_period", None)
        st_form_apr = p_apr.get("statement_form") if isinstance(p_apr, dict) else getattr(p_apr, "statement_form", None)
        self.assertEqual(res_closing_apr, "month", f"Expected result_closing_period='month', got '{res_closing_apr}'")
        self.assertEqual(st_form_apr, "full", f"Expected statement_form='full', got '{st_form_apr}'")

        # Slice later on 2026-05-15 -> month, full
        p_may = policy_on(org, "2026-05-15")
        self.assertIsNotNone(p_may, "policy_on(org, '2026-05-15') must return policy dict")
        res_closing_may = p_may.get("result_closing_period") if isinstance(p_may, dict) else getattr(p_may, "result_closing_period", None)
        self.assertEqual(res_closing_may, "month")

    # -------------------------------------------------------------------------
    # 5. test_no_record_means_disabled (AC2)
    # -------------------------------------------------------------------------
    def test_no_record_means_disabled(self):
        """AC2: Організація без записів: policy_on(...) is None, ledger_enabled_on(...) is False."""
        policy_mod = self._load_policy_module()
        policy_on = getattr(policy_mod, "policy_on", None)
        ledger_enabled_on = getattr(policy_mod, "ledger_enabled_on", None)
        if policy_on is None or not callable(policy_on):
            self.fail("Function 'policy_on' is not implemented in hivefirm.ledger.policy")
        if ledger_enabled_on is None or not callable(ledger_enabled_on):
            self.fail("Function 'ledger_enabled_on' is not implemented in hivefirm.ledger.policy")

        org_empty = self._ensure_organization().name

        # Organization without any records
        self.assertIsNone(policy_on(org_empty, "2026-01-01"))
        self.assertFalse(ledger_enabled_on(org_empty, "2026-01-01"))

        # Organization with a record starting 2026-02-01: before that date it is disabled
        org_with_rec = self._ensure_organization().name
        self._create_policy_record(
            organization=org_with_rec,
            period="2026-02-01",
            ledger_enabled=1,
        )
        self.assertIsNone(policy_on(org_with_rec, "2026-01-31"))
        self.assertFalse(ledger_enabled_on(org_with_rec, "2026-01-31"))

    # -------------------------------------------------------------------------
    # 6. test_ledger_enabled_on_true (AC2)
    # -------------------------------------------------------------------------
    def test_ledger_enabled_on_true(self):
        """AC2: Запис з ledger_enabled = 1 від 2026-01-01: ledger_enabled_on(org, '2026-02-10') істинне, на 2025-12-31 — ні."""
        policy_mod = self._load_policy_module()
        ledger_enabled_on = getattr(policy_mod, "ledger_enabled_on", None)
        if ledger_enabled_on is None or not callable(ledger_enabled_on):
            self.fail("Function 'ledger_enabled_on' is not implemented in hivefirm.ledger.policy")

        org = self._ensure_organization().name
        self._create_policy_record(
            organization=org,
            period="2026-01-01",
            ledger_enabled=1,
        )

        self.assertTrue(ledger_enabled_on(org, "2026-02-10"))
        self.assertTrue(ledger_enabled_on(org, "2026-01-01"))
        self.assertFalse(ledger_enabled_on(org, "2025-12-31"))

    # -------------------------------------------------------------------------
    # 7. test_organizations_with_ledger (AC2)
    # -------------------------------------------------------------------------
    def test_organizations_with_ledger(self):
        """AC2: Дві організації, лише в однієї запис з «так» -> organizations_with_ledger повертає список з однієї."""
        policy_mod = self._load_policy_module()
        orgs_fn = getattr(policy_mod, "organizations_with_ledger", None)
        if orgs_fn is None or not callable(orgs_fn):
            self.fail("Function 'organizations_with_ledger' is not implemented in hivefirm.ledger.policy")

        org1 = self._ensure_organization().name
        org2 = self._ensure_organization().name

        self._create_policy_record(
            organization=org1,
            period="2026-01-01",
            ledger_enabled=1,
        )
        self._create_policy_record(
            organization=org2,
            period="2026-01-01",
            ledger_enabled=0,
        )

        active_on_feb = orgs_fn("2026-02-01")
        self.assertIn(org1, active_on_feb, f"Organization '{org1}' must be in organizations_with_ledger")
        self.assertNotIn(org2, active_on_feb, f"Organization '{org2}' with ledger_enabled=0 must NOT be in organizations_with_ledger")

        # Prior to effective date, neither organization has active ledger
        active_prior = orgs_fn("2025-12-31")
        self.assertNotIn(org1, active_prior)
        self.assertNotIn(org2, active_prior)

    # -------------------------------------------------------------------------
    # 8. test_cache_within_transaction (AC2)
    # -------------------------------------------------------------------------
    def test_cache_within_transaction(self):
        """AC2: Другий виклик policy_on у тій самій транзакції кешується на frappe.local і не робить повторного SQL-запиту."""
        policy_mod = self._load_policy_module()
        policy_on = getattr(policy_mod, "policy_on", None)
        if policy_on is None or not callable(policy_on):
            self.fail("Function 'policy_on' is not implemented in hivefirm.ledger.policy")

        org = self._ensure_organization().name
        self._create_policy_record(organization=org, period="2026-01-01", ledger_enabled=1)

        # Clear any existing local cache
        if hasattr(frappe.local, "ledger_policy_cache"):
            delattr(frappe.local, "ledger_policy_cache")

        # First call warms cache
        res1 = policy_on(org, "2026-02-01")
        self.assertIsNotNone(res1)

        # Second call in same request/transaction should execute 0 SQL queries
        if hasattr(self, "assertQueryCount"):
            with self.assertQueryCount(0):
                res2 = policy_on(org, "2026-02-01")
        else:
            # Fallback assertion via sql interceptor or cache inspection
            queries = []
            orig_sql = frappe.db.__class__.sql

            def _count_sql(*args, **kwargs):
                queries.append(args)
                return orig_sql(*args, **kwargs)

            try:
                frappe.db.__class__.sql = _count_sql
                res2 = policy_on(org, "2026-02-01")
                self.assertEqual(len(queries), 0, f"Expected 0 SQL queries on second cached call, got {len(queries)}")
            finally:
                frappe.db.__class__.sql = orig_sql

        self.assertEqual(res1.get("result_closing_period") if isinstance(res1, dict) else getattr(res1, "result_closing_period", None),
                         res2.get("result_closing_period") if isinstance(res2, dict) else getattr(res2, "result_closing_period", None))

    # -------------------------------------------------------------------------
    # 9. test_rls_by_organization (AC1)
    # -------------------------------------------------------------------------
    def test_rls_by_organization(self):
        """AC1: Користувач з обмеженням на організацію A не бачить записи організації B."""
        self._assert_doctype_exists_in_db()
        from frappe.permissions import add_user_permission, clear_user_permissions_for_doctype

        org_a = self._ensure_organization().name
        org_b = self._ensure_organization().name

        self._create_policy_record(organization=org_a, period="2026-01-01", ledger_enabled=1)
        self._create_policy_record(organization=org_b, period="2026-01-01", ledger_enabled=1)

        # Create temporary user with Бухгалтер role
        user_email = f"buh_rls_{make_tag()}@example.com"
        user_doc = frappe.get_doc({
            "doctype": "User",
            "email": user_email,
            "first_name": "Test",
            "last_name": "RLS",
            "roles": [{"role": "Бухгалтер"}],
        })
        user_doc.insert(ignore_permissions=True)

        try:
            add_user_permission("Organization", org_a, user_email)
            frappe.set_user(user_email)

            # frappe.get_list must apply RLS
            records = frappe.get_list("Ledger Policy", fields=["organization", "period"])
            visible_orgs = {r.get("organization") for r in records}
            self.assertIn(org_a, visible_orgs, f"User with permission for {org_a} must see it in get_list")
            self.assertNotIn(org_b, visible_orgs, f"User without permission for {org_b} must NOT see it in get_list")

            # policy_on must also respect RLS
            policy_mod = self._load_policy_module()
            p_a = policy_mod.policy_on(org_a, "2026-02-01")
            self.assertIsNotNone(p_a, f"policy_on for permitted org {org_a} should return record")
            p_b = policy_mod.policy_on(org_b, "2026-02-01")
            self.assertIsNone(p_b, f"policy_on for restricted org {org_b} should return None under RLS")
        finally:
            frappe.set_user("Administrator")
            clear_user_permissions_for_doctype("Organization", user_email)
            frappe.delete_doc("User", user_email, force=True, ignore_permissions=True)

    # -------------------------------------------------------------------------
    # 10. test_roles_permissions_configuration (AC1)
    # -------------------------------------------------------------------------
    def test_roles_permissions_configuration(self):
        """AC1: Конфігурація прав: читання ролям бухобліку (Бухгалтер, Керівник, Адміністратор); запис — Бухгалтер, Адміністратор."""
        doctype_data = self._load_doctype()
        perms = doctype_data.get("permissions", [])
        perms_by_role = {p.get("role"): p for p in perms if p.get("role")}

        # Бухгалтер: read, write, create; no delete
        self.assertIn("Бухгалтер", perms_by_role, "Permissions must include role 'Бухгалтер'")
        acc_perm = perms_by_role["Бухгалтер"]
        self.assertTrue(bool(acc_perm.get("read")), "Бухгалтер must have read=1")
        self.assertTrue(bool(acc_perm.get("write")), "Бухгалтер must have write=1")
        self.assertTrue(bool(acc_perm.get("create")), "Бухгалтер must have create=1")
        self.assertFalse(bool(acc_perm.get("delete")), "Бухгалтер must NOT have delete permission")

        # Адміністратор: read, write, create
        admin_roles = [r for r in perms_by_role if r in ("Адміністратор", "Administrator", "System Manager")]
        self.assertTrue(bool(admin_roles), "Permissions must include Administrator / System Manager")
        adm_perm = perms_by_role[admin_roles[0]]
        self.assertTrue(bool(adm_perm.get("read")))
        self.assertTrue(bool(adm_perm.get("write")))
        self.assertTrue(bool(adm_perm.get("create")))

        # Керівник: read only
        if "Керівник" in perms_by_role:
            lead_perm = perms_by_role["Керівник"]
            self.assertTrue(bool(lead_perm.get("read")), "Керівник must have read=1")
            self.assertFalse(bool(lead_perm.get("write")), "Керівник must NOT have write permission")
            self.assertFalse(bool(lead_perm.get("create")), "Керівник must NOT have create permission")

        # Unauthorized roles must NOT have permissions
        unauthorized_roles = ("Менеджер з продажу", "Комірник", "Касир", "Закупівельник")
        for u_role in unauthorized_roles:
            if u_role in perms_by_role:
                self.assertFalse(bool(perms_by_role[u_role].get("read")), f"Role '{u_role}' must NOT have read permission")
                self.assertFalse(bool(perms_by_role[u_role].get("write")), f"Role '{u_role}' must NOT have write permission")

    # -------------------------------------------------------------------------
    # 11. test_role_actions_in_practice (AC1)
    # -------------------------------------------------------------------------
    def test_role_actions_in_practice(self):
        """AC1: Реальні дії ролей: Бухгалтер створює запис; Касир отримує PermissionError при створенні та читанні."""
        self._assert_doctype_exists_in_db()
        org = self._ensure_organization().name

        # 1. User with Бухгалтер role creates record successfully
        with self.as_user(["Бухгалтер"]):
            doc = frappe.get_doc({
                "doctype": "Ledger Policy",
                "organization": org,
                "period": "2026-03-01",
                "ledger_enabled": 1,
                "statement_form": "small",
                "result_closing_period": "month",
            })
            doc.insert()
            self.assertTrue(frappe.db.exists("Ledger Policy", doc.name))

        # 2. User with Касир role cannot create or read
        with self.as_user(["Касир"]):
            # Attempt to create
            doc_forbidden = frappe.get_doc({
                "doctype": "Ledger Policy",
                "organization": org,
                "period": "2026-04-01",
                "ledger_enabled": 1,
                "statement_form": "small",
                "result_closing_period": "month",
            })
            with self.assertRaises(frappe.PermissionError, msg="Role 'Касир' must raise PermissionError on insert"):
                doc_forbidden.insert()

            # Attempt to read
            with self.assertRaises(frappe.PermissionError, msg="Role 'Касир' must raise PermissionError on get_doc"):
                frappe.get_doc("Ledger Policy", doc.name)

    # -------------------------------------------------------------------------
    # 12. test_desk_entry (AC1)
    # -------------------------------------------------------------------------
    def test_desk_entry(self):
        """AC1: Ledger Policy додано в DESK модуля ledger у hivefirm/ledger/platform.py."""
        try:
            platform_mod = importlib.import_module("hivefirm.ledger.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Module 'hivefirm.ledger.platform' is missing: {exc}")

        desk = getattr(platform_mod, "DESK", None)
        if not desk or not isinstance(desk, dict):
            self.fail("DESK dictionary is missing or empty in hivefirm.ledger.platform")

        self.assertIn("ledger", desk, f"'ledger' section missing in DESK: {list(desk.keys())}")
        ledger_items = desk["ledger"]
        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in ledger_items
        ]
        self.assertIn(
            "Ledger Policy",
            str_items,
            f"'Ledger Policy' not found in DESK['ledger']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 13. test_factory_make_ledger_policy (AC2)
    # -------------------------------------------------------------------------
    def test_factory_make_ledger_policy(self):
        """AC2: Фабрика make_ledger_policy(organization=None, period=None, **values) створює валідний запис Ledger Policy."""
        make_ledger_policy = self._get_factory()

        # 1. Default creation
        doc1 = make_ledger_policy()
        self.assertIsNotNone(doc1, "make_ledger_policy() returned None")
        self.assertEqual(doc1.doctype, "Ledger Policy")
        self.assertTrue(bool(doc1.organization), "make_ledger_policy() must populate organization")
        self.assertTrue(bool(doc1.period), "make_ledger_policy() must populate period")
        self.assertTrue(frappe.db.exists("Ledger Policy", doc1.name))

        # 2. Custom values
        org_custom = self._ensure_organization().name
        doc2 = make_ledger_policy(
            organization=org_custom,
            period="2026-06-01",
            statement_form="full",
            result_closing_period="quarter",
            ledger_enabled=1,
            comment="Custom factory test",
        )
        self.assertEqual(doc2.organization, org_custom)
        self.assertEqual(str(doc2.period), "2026-06-01")
        self.assertEqual(doc2.statement_form, "full")
        self.assertEqual(doc2.result_closing_period, "quarter")
        self.assertEqual(doc2.comment, "Custom factory test")

    # -------------------------------------------------------------------------
    # 14. test_translations (AC1)
    # -------------------------------------------------------------------------
    def test_translations(self):
        """AC1: Переклади назви DocType і полів українською наявні в hivefirm/ledger/translations/uk.csv."""
        translations = self._load_uk_translations()

        # DocType translation
        self.assertIn(
            "Ledger Policy",
            translations,
            "'Ledger Policy' must be translated into Ukrainian in hivefirm/ledger/translations/uk.csv",
        )
        self.assertTrue(
            bool(translations["Ledger Policy"].strip()),
            "Translation for 'Ledger Policy' must not be empty",
        )

        # Field translations
        expected_fields = [
            ("Organization", "organization"),
            ("Period", "period"),
            ("Ledger Enabled", "ledger_enabled"),
            ("Statement Form", "statement_form"),
            ("Result Closing Period", "result_closing_period"),
            ("Comment", "comment"),
        ]
        missing_fields = []
        for label, fieldname in expected_fields:
            if label not in translations and fieldname not in translations:
                missing_fields.append(f"{label} ({fieldname})")

        self.assertEqual(
            missing_fields,
            [],
            f"Missing field translations in hivefirm/ledger/translations/uk.csv: {missing_fields}",
        )
