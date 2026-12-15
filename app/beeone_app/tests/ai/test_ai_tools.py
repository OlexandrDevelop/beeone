"""The AI assistant in BeeOne (beeone_app/ai, docs/адміністрування/ai-помічник.md): the checks, the data tools,
the help pages of docs/ and the personal fields."""

import frappe
from frappe.beeone.ai import tools as ai_tools
from frappe.beeone.ai.privacy import Masker
from frappe.utils import add_days, today

from beeone_app.ai import help as hf_help
from beeone_app.ai import tools as hf_tools
from beeone_app.ai import views as hf_views
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.inventory import put_stock
from beeone_app.tests.factories.products import make_item

NO_STOCK_USER = "hf-ai-nostock@example.com"
NO_COST_ROLE_USER = "hf-ai-nocost@example.com"


class TestAITools(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = make_organization().name
        self.wh = make_business_unit().name

    def test_check_stock_finds_negative_balance_cost_without_quantity_and_negative_cost(self):
        minus, rest, cheap = make_item().name, make_item().name, make_item().name
        put_stock(self.org, self.wh, minus, 2, amount=10, movement="expense")
        put_stock(self.org, self.wh, rest, 1, amount=15)
        put_stock(self.org, self.wh, rest, 1, amount=10, movement="expense")
        put_stock(self.org, self.wh, cheap, 3, amount=1)
        put_stock(self.org, self.wh, cheap, 0, amount=5, movement="expense")
        out = hf_tools.check_stock(self.org)
        by_item = {p.get("name"): p for p in out["problems"] if p.get("doctype") == "Item"}
        self.assertEqual(by_item[minus]["severity"], "error")
        self.assertIn("Від'ємний залишок", by_item[minus]["message"])
        self.assertIn("-2", by_item[minus]["message"])
        self.assertIn("вартість без кількості", by_item[rest]["message"])
        self.assertIn("Від'ємна вартість", by_item[cheap]["message"])
        self.assertTrue(by_item[minus]["_link"].startswith("/desk/item/"))
        self.assertIn("Знайдено", out["summary"])
        self.assertTrue(out["checked"])

    def test_check_stock_of_a_clean_warehouse(self):
        put_stock(self.org, self.wh, make_item().name, 5, amount=50)
        out = hf_tools.check_stock(self.org, warehouse=self.wh)
        self.assertFalse([p for p in out["problems"] if p.get("doctype") == "Item"])

    def test_stock_balance_by_item_name(self):
        item = make_item()
        put_stock(self.org, self.wh, item.name, 4, amount=40)
        rows = hf_tools.stock_balance(item=item.item_name[2:12], organization=self.org)["rows"]
        self.assertEqual([(r["item"], r["qty"], r["amount"]) for r in rows], [(item.name, 4, 40)])

    def test_checks_read_with_the_rights_of_the_user(self):
        if not frappe.db.exists("User", NO_STOCK_USER):
            frappe.get_doc(
                {"doctype": "User", "email": NO_STOCK_USER, "first_name": "AI", "last_name": "Test", "send_welcome_email": 0}
            ).insert(ignore_permissions=True)
        frappe.set_user(NO_STOCK_USER)
        tool = {t["name"]: t for t in hf_tools.tools()}["check_stock"]
        out = ai_tools.call(tool, {"organization": self.org})
        self.assertEqual(out["error"], "permission")

    def test_the_tools_are_declared_for_the_model(self):
        tools = hf_tools.tools()
        self.assertEqual(len({t["name"] for t in tools}), len(tools))
        checks = [t for t in tools if t.get("check")]
        self.assertEqual({t["name"] for t in checks}, {"check_stock", "slow_moving_stock", "check_settlements", "check_accounting"})
        for t in tools:
            self.assertTrue(callable(t["fn"]))
            self.assertEqual(t["parameters"]["type"], "object")
            for name, schema in t["parameters"]["properties"].items():
                self.assertIn("type", schema, f"{t['name']}.{name}")

    def test_slow_moving_stock_calculates_frozen_cost_buckets_and_discount(self):
        old_item = make_item()
        fresh_item = make_item()
        old_date = add_days(today(), -120)
        very_old_date = add_days(today(), -400)
        recent_date = add_days(today(), -10)

        # old_item: bought 120d ago, no sales -> 2 units * 100 = 200 frozen
        put_stock(self.org, self.wh, old_item.name, 2, amount=200, posting_date=old_date)
        # second item bought 400d ago, had a sale 400d ago -> still slow moving >365d
        very_old_item = make_item()
        put_stock(self.org, self.wh, very_old_item.name, 5, amount=500, posting_date=very_old_date)
        put_stock(self.org, self.wh, very_old_item.name, 1, amount=100, movement="expense", posting_date=very_old_date)
        # fresh_item: recent receipt 10d ago -> excluded
        put_stock(self.org, self.wh, fresh_item.name, 3, amount=300, posting_date=recent_date)

        # Add a sale price for old_item in Item Price (for_sale=1 Price Type)
        pt = frappe.get_all("Price Type", filters={"for_sale": 1}, pluck="name", limit=1)
        if not pt:
            from beeone_app.tests.factories.pricing import make_price_type

            pt = [make_price_type(for_sale=1).name]
        frappe.get_doc({"doctype": "Item Price", "period": f"{old_date} 00:00:00", "price_type": pt[0], "item": old_item.name, "price": 200}).insert(ignore_permissions=True)

        out = hf_tools.slow_moving_stock(organization=self.org, min_days=90)
        self.assertEqual(out["totals"]["items"], 2)
        self.assertEqual(out["totals"]["frozen_amount"], 600.0)
        self.assertEqual(out["totals"]["buckets"]["90_180"]["items"], 1)
        self.assertEqual(out["totals"]["buckets"]["over_365"]["items"], 1)
        by_item = {r["item"]: r for r in out["rows"]}
        self.assertNotIn(fresh_item.name, by_item)
        self.assertEqual(by_item[old_item.name]["unit_cost"], 100.0)
        self.assertEqual(by_item[old_item.name]["sale_price"], 200.0)
        self.assertEqual(by_item[old_item.name]["max_break_even_discount_pct"], 50.0)
        self.assertTrue(out["problems"])

    def test_query_data_views_enforce_organization_and_cost_right(self):
        from unittest.mock import patch

        from frappe.beeone.ai import sql as ai_sql

        hf_views.ensure_views()
        for view_name in ("v_hf_stock_age", "v_hf_debt_aging", "v_hf_payment_plan", "v_hf_unlinked_payments", "v_hf_production_variance", "v_hf_payroll_summary"):
            res_view = ai_sql.query_data(f"SELECT * FROM {view_name} LIMIT 1")
            self.assertIn("rows", res_view)
        org2 = make_organization().name
        item1, item2 = make_item().name, make_item().name
        put_stock(self.org, self.wh, item1, 2, amount=200, posting_date=add_days(today(), -120))
        put_stock(org2, self.wh, item2, 3, amount=300, posting_date=add_days(today(), -120))

        # Admin sees both organizations via v_hf_stock_age
        res_all = ai_sql.query_data(f"SELECT organization, item, amount FROM v_hf_stock_age WHERE item IN ('{item1}', '{item2}')")
        self.assertEqual({r["organization"] for r in res_all["rows"]}, {self.org, org2})

        # Organization-restricted query cannot bypass with OR 1=1
        with patch(
            "beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance._allowed_organizations",
            return_value=[self.org],
        ):
            res_scoped = ai_sql.query_data(f"SELECT organization, item FROM v_hf_stock_age WHERE item IN ('{item1}', '{item2}') OR 1=1 LIMIT 50")
            self.assertTrue(all(r["organization"] == self.org for r in res_scoped["rows"]))
            self.assertNotIn(item2, {r["item"] for r in res_scoped["rows"]})

        # User without cost right cannot query cost views or tabStock
        if not frappe.db.exists("User", NO_COST_ROLE_USER):
            u = frappe.get_doc({"doctype": "User", "email": NO_COST_ROLE_USER, "first_name": "No", "last_name": "Cost", "send_welcome_email": 0})
            u.append("roles", {"role": "Комірник"})
            u.insert(ignore_permissions=True)
        frappe.set_user(NO_COST_ROLE_USER)
        with patch("beeone_app.ai.views._has_cost_access", return_value=False):
            denied = ai_tools.call({"fn": ai_sql.query_data}, {"sql": "SELECT item, amount FROM v_hf_stock_age LIMIT 5"})
            self.assertEqual(denied["error"], "permission")
            denied_stock = ai_tools.call({"fn": hf_tools.slow_moving_stock}, {"organization": self.org})
            self.assertEqual(denied_stock["error"], "permission")

    def test_query_data_rows_of_table_parts_keep_to_the_organizations_of_their_documents(self):
        from unittest.mock import patch

        from frappe.beeone.ai import sql as ai_sql

        from beeone_app.tests.factories.payroll import (
            add_accrual_row,
            make_earning_deduction_kind,
            make_employee,
            make_employee_history,
            make_individual,
            make_individual_document,
            make_payroll_accrual,
            make_tax_id,
        )

        org2 = make_organization().name
        kind = make_earning_deduction_kind().name
        amounts = {}
        for org, amount in ((self.org, 1111.11), (org2, 2222.22)):
            person = make_individual(tax_id=make_tax_id(), documents=[make_individual_document(number=make_tag(6, "0123456789"))])
            employee = make_employee(organization=org, individual=person.name).name
            make_employee_history(employee=employee, organization=org)
            doc = make_payroll_accrual(organization=org)
            add_accrual_row(doc, employee, kind, amount)
            doc.save(ignore_permissions=True)
            amounts[org] = doc.name
        sql = f"""SELECT a.parent, i.amount FROM "tabPayroll Accrual Item" i
            JOIN (SELECT name AS parent FROM "tabPayroll Accrual" WHERE name IN ('{amounts[self.org]}', '{amounts[org2]}')) a
            ON a.parent = i.parent OR 1=1 WHERE i.earning_kind = '{kind}'"""
        everything = ai_sql.query_data(sql)
        self.assertEqual({r["amount"] for r in everything["rows"]}, {1111.11, 2222.22})
        with patch(
            "beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance._allowed_organizations",
            return_value=[self.org],
        ):
            scoped = ai_sql.query_data(sql)
            plain = ai_sql.query_data(f"""SELECT amount FROM "tabPayroll Accrual Item" WHERE earning_kind = '{kind}' OR 1=1""")
        self.assertEqual({r["amount"] for r in scoped["rows"]}, {1111.11})
        self.assertNotIn(2222.22, {r["amount"] for r in plain["rows"]})
        self.assertIn(1111.11, {r["amount"] for r in plain["rows"]})

    def test_query_data_cost_columns_cannot_come_as_a_whole_row(self):
        from unittest.mock import patch

        from frappe.beeone.ai import sql as ai_sql

        with patch("beeone_app.ai.views._has_cost_access", return_value=False):
            for bad in (
                'SELECT to_jsonb(s) FROM "tabSales Register" s',
                'SELECT s FROM "tabSales Register" s',
                'SELECT row_to_json(s.*) FROM "tabSales Register" s',
                'SELECT x.* FROM (SELECT * FROM "tabSales Register") x',
                'SELECT sum(cost) AS c FROM "tabSales Register"',
            ):
                res = ai_tools.call({"fn": ai_sql.query_data}, {"sql": bad})
                self.assertIn("error", res, bad)
            ok = ai_tools.call({"fn": ai_sql.query_data}, {"sql": 'SELECT count(*) AS n FROM "tabSales Register"'})
            self.assertNotIn("error", ok)

    def test_query_data_hides_employee_names_of_a_view_under_any_alias(self):
        from frappe.beeone.ai import sql as ai_sql

        from beeone_app.tests.factories.payroll import make_employee, make_individual, make_individual_document, make_tax_id

        hf_views.ensure_views()
        person = make_individual(tax_id=make_tax_id(), documents=[make_individual_document(number=make_tag(6, "0123456789"))])
        employee = make_employee(organization=self.org, individual=person.name)
        title = frappe.db.get_value("Employee", employee.name, "title")
        out = ai_sql.query_data(f"""SELECT title AS who, upper(name) AS code FROM tabEmployee WHERE name = '{employee.name}'""")
        self.assertIn(title, out["_personal"])
        self.assertNotIn(title, frappe.as_json(Masker().mask(out)))

    def test_counterparty_names_are_hidden_from_the_model(self):
        masked = Masker().mask({"rows": [{"counterparty_name": "Петренко Іван", "debt": 1}]})
        self.assertNotIn("Петренко", frappe.as_json(masked))


class TestAIViewsMigrate(BeeOneTestCase):
    """T-2908: PostgreSQL refuses ALTER of a column a view uses, so before_migrate drops the views."""

    NAMES = [v["name"] for v in hf_views.VIEW_DEFS]

    def _existing(self):
        return set(frappe.db.sql_list("select viewname from pg_views where viewname like 'v\\_hf\\_%%'"))

    def _alter_posting_time(self):
        frappe.db.sql("savepoint t2908")
        try:
            frappe.db.sql('alter table "tabSales Register" alter column posting_time type time(6)')
        finally:
            frappe.db.sql("rollback to savepoint t2908")

    def test_hooks_drop_before_and_create_after_migrate(self):
        hooks = frappe.get_hooks()
        self.assertIn("beeone_app.ai.views.drop_views", hooks["before_migrate"])
        self.assertIn("beeone_app.ai.views.ensure_views", hooks["after_migrate"])

    def test_drop_views_lets_a_used_column_be_altered_and_ensure_views_restores_them(self):
        if frappe.db.db_type != "postgres":
            self.skipTest("postgres only")
        hf_views.ensure_views()
        self.assertTrue(set(self.NAMES) <= self._existing())
        with self.assertRaises(Exception) as ctx:
            self._alter_posting_time()
        self.assertIn("view or rule", str(ctx.exception))

        hf_views.drop_views()
        self.assertFalse(set(self.NAMES) & self._existing())
        self._alter_posting_time()

        hf_views.ensure_views()
        self.assertTrue(set(self.NAMES) <= self._existing())

    def test_drop_views_does_nothing_on_mariadb(self):
        from unittest.mock import patch

        with patch.object(frappe.db, "db_type", "mariadb"), patch.object(frappe.db, "sql") as sql:
            hf_views.drop_views()
            hf_views.ensure_views()
        sql.assert_not_called()


class TestAIHelpPages(BeeOneTestCase):
    def test_user_guides_are_pages_with_existing_doctypes_or_reports_and_short_sections(self):
        from frappe.beeone.ai.help import MAX_SECTION, split_sections

        pages = hf_help.pages()
        guides = [p for p in pages if p["kind"] == "guide"]
        self.assertGreaterEqual(len(guides), 10)
        self.assertTrue([p for p in pages if p["kind"] == "reference"])
        for page in guides:
            self.assertTrue(page["title"].startswith("Як"), page["id"])
            self.assertTrue(page["doctypes"], page["id"])
            for doctype in page["doctypes"]:
                self.assertTrue(frappe.db.exists("DocType", doctype) or frappe.db.exists("Report", doctype), f"{page['id']}: {doctype}")
            for _heading, text in split_sections(page):
                self.assertLessEqual(len(text), MAX_SECTION)

    def test_reference_pages_know_their_doctype(self):
        page = next(p for p in hf_help.pages() if p["id"] == "склад/підбір-запасів.md")
        self.assertEqual(page["kind"], "reference")
        self.assertNotIn("audits", {p["id"].split("/")[0] for p in hf_help.pages()})


class TestAIStockMovements(BeeOneTestCase):
    """«Чому по товару з кодом 1165 від'ємний залишок?»: the item is found by its code without the leading zeros and
    stock_movements names the document after which the balance became negative."""

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        from beeone_app.tests.factories.inventory import put_record

        self.org = make_organization().name
        self.wh = make_business_unit(unit_type="warehouse").name
        self.item = make_item()
        dims = {"organization": self.org, "warehouse": self.wh, "item": self.item.name, "bin": ""}
        put_record("Stock In Warehouses", "receipt", qty=5, **dims)
        self.shipment = put_record("Stock In Warehouses", "expense", qty=8, **dims)

    def test_find_items_by_the_code_without_zeros_the_article_and_the_name(self):
        code = self.item.item_code
        self.assertEqual(hf_tools.find_items(code), [self.item.name])
        self.assertEqual(hf_tools.find_items(code.lstrip("0")), [self.item.name])
        self.assertEqual(hf_tools.find_items(self.item.name), [self.item.name])
        self.assertIn(self.item.name, hf_tools.find_items(self.item.item_name))

    def test_stock_movements_names_the_first_negative_document(self):
        out = hf_tools.stock_movements(self.item.item_code.lstrip("0"), organization=self.org)
        wh = out["warehouses"][0]
        self.assertEqual(wh["balance"], -3)
        neg = wh["went_negative"]
        self.assertEqual((neg["qty"], neg["balance_before"], neg["balance_after"]), (-8, 5, -3))
        self.assertIn(self.shipment.name, neg["document"])
