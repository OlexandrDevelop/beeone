# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2531: «Відображати в управлінському обліку» (`reflect_in_management`).

Source of truth: docs/бухоблік/проводки-документів.md, А1б. A real purchase receipt of a VAT payer with a ledger
(the setup of the trade cycle test, T-2267 AC4): with the flag off it writes only Ledger Entry and the VAT registers,
reposting and editing in place do not bring the management movements back; both flags off is refused; the data check
«a posted document always has movements» finds a posted document without rows.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import frappe
from frappe.beeone.registers import meta as reg_meta

from beeone_app.core import movements_check
from beeone_app.core.document import kept_without_management
from beeone_app.migration.utp import management
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_business_unit,
    make_currency,
    make_organization,
)
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.ledger import make_ledger_policy
from beeone_app.tests.factories.products import make_item, make_vat_rate

# before the month of today: make_organization opens a first policy (not a VAT payer) from the current month
DATE = "2026-10-15"


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


class TestReflectInManagement(HiveFirmTestCase):
    def setUp(self):
        """A VAT payer with a ledger, as in the trade cycle test of T-2267 (AC4)."""
        super().setUp()
        self.currency = make_currency("UAH").name
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", self.currency)
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_multiple_organizations", 1)
        frappe.db.set_single_value("BeeOne Settings", "use_vat_accounting", 1)  # «VAT First Event» of the receipt
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        organization = make_organization()
        self.organization = organization.name
        frappe.db.set_value("Organization", self.organization, "vat_number", organization.edrpou + "00" if len(organization.edrpou) == 8 else "123456789012")
        make_accounting_policy(organization=self.organization, vat_payer=1, vat_return_periodicity="month")
        make_ledger_policy(organization=self.organization, period="2026-01-01")
        self.supplier = make_counterparty(is_supplier=1).name
        frappe.db.set_value("Counterparty", self.supplier, "itn", "1234567890")
        self.supplier_contract = make_counterparty_contract(
            counterparty=self.supplier, organization=self.organization, contract_kind="with_supplier",
            settlement_currency=self.currency,
        ).name
        # the rate is unique: the factory reuses the 20 % rate of the site when there is one
        self.vat20 = make_vat_rate(vat_kind="taxable").name
        self.item = make_item(vat_rate=self.vat20)
        self.warehouse = make_business_unit(unit_type="warehouse").name
        self.department = make_business_unit(unit_type="department").name

    def _row(self, qty, price):
        net = qty * price
        vat = round(net * 0.2, 2)
        return {"item": self.item.name, "qty": qty, "uom_doctype": "UOM", "uom": self.item.stock_uom,
            "conversion_factor": 1, "price": price, "amount": net, "vat_rate": self.vat20, "vat_amount": vat,
            "total": net + vat}

    def _entries(self, doc):
        return frappe.get_all("Ledger Entry", filters={"registrar_type": doc.doctype, "registrar": doc.name},
            fields=["account_dr", "account_cr", "amount", "rule_code"], order_by="line_no")

    def _receipt(self, **flags):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        row = self._row(10, 100)
        return make_purchase_receipt(
            organization=self.organization,
            counterparty=self.supplier,
            contract=self.supplier_contract,
            currency=self.currency,
            warehouse=self.warehouse,
            department=self.department,
            posting_date=DATE,
            supplier_date=DATE,
            inventory=[row],
            **flags,
        )

    def _rows(self, doc) -> dict:
        """{register: rows of the document}, only registers with rows."""
        out = {}
        for register in reg_meta.movement_registers(doc.doctype):
            n = management.count(register, doc)
            if n:
                out[register] = n
        return out

    def _management(self, doc) -> dict:
        return {register: n for register, n in self._rows(doc).items() if not kept_without_management(register)}

    def _ledger(self, doc) -> dict:
        return {(e.rule_code, e.account_dr, e.account_cr): _d(e.amount) for e in self._entries(doc)}

    def test_default_is_on_and_document_writes_management_registers(self):
        doc = self._receipt()
        self.assertEqual(doc.reflect_in_management, 1)
        doc.submit()
        self.assertIn("Stock", self._management(doc))
        self.assertIn("Supplier Settlements", self._management(doc))

    def test_off_writes_only_ledger_and_vat(self):
        doc = self._receipt(reflect_in_management=0)
        doc.submit()
        rows = self._rows(doc)
        self.assertEqual(self._management(doc), {}, rows)
        ledger = self._ledger(doc)
        self.assertEqual(ledger[("ПН-1", "281", "631")], Decimal("1000"))
        self.assertEqual(ledger[("ПН-3", "6442", "631")], Decimal("200"))
        vat = [register for register in rows if register.startswith("VAT ")]
        self.assertTrue(vat, f"no VAT register rows: {rows}")
        before = rows

        # reposting does not bring the management movements back
        doc.reload()
        doc.repost()
        self.assertEqual(self._management(doc), {})
        self.assertEqual(self._rows(doc), before)
        self.assertEqual(self._ledger(doc), ledger)

    def test_flag_change_in_place_reposts(self):
        """П17: the change of the flag in a posted document reposts it."""
        doc = self._receipt(reflect_in_management=0)
        doc.submit()
        self.assertEqual(self._management(doc), {})
        doc.reload()
        doc.reflect_in_management = 1
        doc.save()
        self.assertIn("Stock", self._management(doc))
        doc.reload()
        doc.reflect_in_management = 0
        doc.save()
        self.assertEqual(self._management(doc), {})
        self.assertTrue(self._ledger(doc))

    def test_both_flags_off_is_refused(self):
        doc = self._receipt(reflect_in_management=0, reflect_in_ledger=0)
        with self.assertRaisesRegex(frappe.ValidationError, "без рухів.*«Відображати в бухобліку».*«Відображати в управлінському обліку»"):
            doc.submit()
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 0)
        self.assertEqual(self._rows(doc), {})

    def test_both_flags_off_in_place_is_refused(self):
        doc = self._receipt(reflect_in_ledger=0)
        doc.submit()
        doc.reload()
        doc.reflect_in_management = 0
        with self.assertRaisesRegex(frappe.ValidationError, "без рухів"):
            doc.save()
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "reflect_in_management"), 1)
        self.assertIn("Stock", self._management(doc))

    def test_ledger_off_management_on_writes_management_only(self):
        doc = self._receipt(reflect_in_ledger=0)
        doc.submit()
        self.assertEqual(self._ledger(doc), {})
        self.assertIn("Stock", self._management(doc))

    def test_data_check_finds_posted_document_without_movements(self):
        doc = self._receipt()
        doc.submit()
        self.assertNotIn(doc.name, movements_check.posted_without_movements([doc.doctype]).get(doc.doctype, []))
        # a document left without rows by a direct write (as the stripped documents of a migration may be)
        for register in reg_meta.movement_registers(doc.doctype):
            reg = reg_meta.get_register(register)
            filters = {reg.registrar_field: doc.name}
            if reg.registrar_type_field:
                filters[reg.registrar_type_field] = doc.doctype
            frappe.db.delete(reg.register_doctype or register, filters)
        self.assertIn(doc.name, movements_check.posted_without_movements([doc.doctype])[doc.doctype])


class TestOnlyLedgerFlag(HiveFirmTestCase):
    """T-2535 (А1б п. 6): a document with entries and no management register (Vacation Reserve Inventory) has only
    «Відображати в бухобліку»: posted with it, it writes its entries; with it off it is not posted."""

    def setUp(self):
        super().setUp()
        self.currency = make_currency("UAH").name
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", self.currency)
        frappe.db.set_single_value("BeeOne Settings", "use_multiple_organizations", 1)
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.finance import make_income_expense_item
        from beeone_app.tests.factories.ledger import make_provision_settings

        clear_settings_cache()
        self.organization = make_organization().name
        make_ledger_policy(organization=self.organization, period="2026-01-01")
        # the factory gives an income item the expense account 70: take a result account 60… of the site
        income_account = frappe.db.get_value("Management Account", {"code": ["like", "60%"], "is_group": 0,
            "account_type": "result", "off_balance": 0}, "name")
        release_item = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None,
            management_account=income_account).name
        self.item = make_income_expense_item().name
        make_provision_settings(organization=self.organization, vacation_reserve=1, reserve_release_item=release_item,
            planned_vacation_pay_year=120000, planned_wage_fund_year=1200000, ssc_rate=22, vacation_expense_item=self.item)
        from beeone_app.tests.factories.payroll import make_employee

        self.employee = make_employee(organization=self.organization).name

    def _inventory(self, **values):
        """Vacation Reserve Inventory on 31 December: 10 unused days × 100 × (1 + 22 % ЄСВ) = 1220 against 471 = 0."""
        doc = frappe.get_doc({
            "doctype": "Vacation Reserve Inventory", "organization": self.organization, "posting_date": "2026-12-31",
            "posting_time": "23:00:00", "ssc_rate": 22,
            "rows": [{"employee": self.employee, "unused_days": 10, "average_daily_pay": 100}],
            **values,
        })
        return doc.insert(ignore_permissions=True)

    def _entries(self, doc):
        return frappe.get_all("Ledger Entry", filters={"registrar_type": doc.doctype, "registrar": doc.name},
            fields=["account_dr", "account_cr", "amount", "rule_code"])

    def test_document_has_only_the_ledger_flag(self):
        meta = frappe.get_meta("Vacation Reserve Inventory")
        self.assertTrue(meta.has_field("reflect_in_ledger"))
        self.assertFalse(meta.has_field("reflect_in_management"))

    def test_posting_with_the_flag_writes_entries(self):
        doc = self._inventory()
        self.assertEqual(_d(doc.delta), Decimal("1220"))
        doc.submit()
        entries = self._entries(doc)
        self.assertEqual([(e.rule_code, e.account_cr, _d(e.amount)) for e in entries], [("РЕЗ-7", "471", Decimal("1220"))])
        self.assertEqual(movements_check.posted_without_movements([doc.doctype]).get(doc.doctype, []), [])
        # reposting keeps the entries
        doc.reload()
        doc.repost()
        self.assertEqual(len(self._entries(doc)), 1)

    def test_posting_with_the_flag_off_is_refused(self):
        doc = self._inventory(reflect_in_ledger=0)
        with self.assertRaisesRegex(frappe.ValidationError, "без рухів: позначте «Відображати в бухобліку»"):
            doc.submit()
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 0)
        self.assertEqual(self._entries(doc), [])
        # the draft is saved with the flag off
        doc.reload()
        self.assertEqual(doc.reflect_in_ledger, 0)


RECEIPT_1C = "Документ.ПоступлениеТоваровУслуг"


class _Map:
    """utp_map of the loader without its table: (1C type, guid) -> (doctype, name)."""

    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, v, doctype=None):
        hit = self.data.get((v["type"], v["ref"]))
        return hit[1] if hit else None

    def set(self, v, doctype, docname):
        self.data[(v["type"], v["ref"])] = (doctype, docname)


def _record(ref, **values):
    return {"_type": RECEIPT_1C, "Ссылка": {"ref": ref}, "Номер": "БМ0000" + ref[-3:], "Дата": DATE + "T10:00:00",
        "Проведен": True, "ОтражатьВБухгалтерскомУчете": True, **values}


def _context(records, data):
    pkg = SimpleNamespace(records=lambda onec_type: [r for r in records if r["_type"] == onec_type])
    return SimpleNamespace(pkg=pkg, map=_Map(data))


class TestMigrationFlag(TestReflectInManagement):
    test_default_is_on_and_document_writes_management_registers = None
    test_off_writes_only_ledger_and_vat = None
    test_flag_change_in_place_reposts = None
    test_both_flags_off_is_refused = None
    test_both_flags_off_in_place_is_refused = None
    test_ledger_off_management_on_writes_management_only = None
    test_data_check_finds_posted_document_without_movements = None

    def test_flag_from_1c(self):
        self.assertEqual(management.flag({"ОтражатьВУправленческомУчете": False}), 0)
        self.assertEqual(management.flag({"ОтражатьВУправленческомУчете": True}), 1)
        self.assertEqual(management.flag({}), 1)
        bank = "Документ.ПлатежноеПоручениеВходящее"
        self.assertEqual(management.flag({"_type": bank, "ОтражатьВУправленческомУчете": True, "Оплачено": False}), 0)
        self.assertEqual(management.flag({"_type": bank, "ОтражатьВУправленческомУчете": True, "Оплачено": True}), 1)
        self.assertTrue(management.off({"Проведен": True, "ОтражатьВУправленческомУчете": False}))
        self.assertFalse(management.off({"Проведен": False, "ОтражатьВУправленческомУчете": False}))
        self.assertTrue(management.has_flag("Purchase Receipt"))
        self.assertFalse(management.has_flag("Customer Order"))
        # T-2535: no management register (Tax Invoice) or no entries (POS Receipt) — no management flag to set
        self.assertFalse(management.has_flag("Tax Invoice"))
        self.assertFalse(management.has_flag("POS Receipt"))

    def _values(self):
        """Values of a purchase receipt as a mapper gives them (header and table rows)."""
        doc = self._receipt()
        values = doc.as_dict(no_default_fields=True)
        values["inventory"] = [row.as_dict(no_default_fields=True) for row in doc.inventory]
        for key in ("doctype", "docstatus", "reflect_in_management", "naming_series"):
            values.pop(key, None)
        frappe.delete_doc(doc.doctype, doc.name, force=True)
        return values

    def test_loader_sets_flag_before_posting(self):
        from beeone_app.migration.utp import documents

        ctx = SimpleNamespace(map=_Map())
        r = _record("guid-t2531-001", ОтражатьВУправленческомУчете=False)
        name = documents.save(ctx, r, "Purchase Receipt", self._values(), submit=True)
        doc = frappe.get_doc("Purchase Receipt", name)
        self.assertEqual((doc.docstatus, doc.reflect_in_management, doc.reflect_in_ledger), (1, 0, 1))
        self.assertEqual(self._management(doc), {})
        self.assertTrue(self._ledger(doc))

        r = _record("guid-t2531-002", ОтражатьВУправленческомУчете=True)
        doc = frappe.get_doc("Purchase Receipt", documents.save(ctx, r, "Purchase Receipt", self._values(), submit=True))
        self.assertEqual(doc.reflect_in_management, 1)
        self.assertIn("Stock", self._management(doc))

    def test_loader_refuses_both_flags_off(self):
        from beeone_app.migration.utp import documents

        r = _record("guid-t2531-003", ОтражатьВУправленческомУчете=False, ОтражатьВБухгалтерскомУчете=False)
        values = self._values()
        values["reflect_in_ledger"] = 0
        with self.assertRaisesRegex(frappe.ValidationError, "без рухів"):
            documents.save(SimpleNamespace(map=_Map()), r, "Purchase Receipt", values, submit=True)

    def test_one_time_command_sets_flag_without_reposting(self):
        from beeone_app.migration.utp import management_flags

        # loaded before the flag: posted with the flag on, management movements stripped after posting
        old = self._receipt()
        old.submit()
        management.strip(old)
        both = self._receipt(reflect_in_ledger=0)
        both.submit()
        management.strip(both)
        kept = self._receipt()
        kept.submit()
        records = [
            _record("guid-t2531-011", ОтражатьВУправленческомУчете=False),
            _record("guid-t2531-012", ОтражатьВУправленческомУчете=False, ОтражатьВБухгалтерскомУчете=False),
            _record("guid-t2531-013", ОтражатьВУправленческомУчете=True),
        ]
        data = {(RECEIPT_1C, "guid-t2531-011"): ("Purchase Receipt", old.name),
            (RECEIPT_1C, "guid-t2531-012"): ("Purchase Receipt", both.name),
            (RECEIPT_1C, "guid-t2531-013"): ("Purchase Receipt", kept.name)}
        rows = {name: self._rows(frappe.get_doc("Purchase Receipt", name)) for name in (old.name, both.name, kept.name)}
        modified = frappe.db.get_value("Purchase Receipt", old.name, "modified")

        # the command commits its work; the test keeps it in its own transaction
        with mock.patch.object(management_flags, "Context", lambda path: _context(records, data)), \
                mock.patch.object(frappe.db, "commit"):
            dry = management_flags.run(path="-", dry=True)
            self.assertEqual((dry["set"], dry["already"]), (1, 0))
            self.assertEqual(dry["both_off"], [f"Purchase Receipt {both.name}"])
            self.assertEqual(frappe.db.get_value("Purchase Receipt", old.name, "reflect_in_management"), 1)

            done = management_flags.run(path="-", dry=False)
            self.assertEqual(done["set"], 1)
            again = management_flags.run(path="-", dry=False)
            self.assertEqual((again["set"], again["already"]), (0, 1))

        self.assertEqual(frappe.db.get_value("Purchase Receipt", old.name, "reflect_in_management"), 0)
        self.assertEqual(frappe.db.get_value("Purchase Receipt", old.name, "modified"), modified)
        self.assertEqual(frappe.db.get_value("Purchase Receipt", both.name, "reflect_in_management"), 1)
        self.assertEqual(frappe.db.get_value("Purchase Receipt", kept.name, "reflect_in_management"), 1)
        # no reposting: the movements are as they were
        for name, before in rows.items():
            self.assertEqual(self._rows(frappe.get_doc("Purchase Receipt", name)), before, name)
        # and now a repost of the flagged document keeps it without management movements
        doc = frappe.get_doc("Purchase Receipt", old.name)
        doc.repost()
        self.assertEqual(self._management(doc), {})
