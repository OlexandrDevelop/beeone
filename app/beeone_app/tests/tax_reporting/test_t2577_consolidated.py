# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2577: the consolidated statements of a group (fin_consolidated: Ф1-к J0901703 with Ф2-к J0901801, Ф3-к J0901902,
Ф4-к J0902102) and Ф6 «Інформація за сегментами» (fin_segments, S0106007) — the kinds, the group by «Материнська
організація», the intragroup sales and balances excluded, the segments by the business lines, the XML by the XSD."""

import frappe
from frappe.utils import getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.forms import fin_consolidated, fin_segments
from beeone_app.tax_reporting.forms.catalog import CATALOG
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.finance import make_business_line, make_income_expense_entry, make_income_expense_item
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.tax_reporting import make_reporting_setting

KATOTTG = "UA80000000000093317"
FILTERS = dict(date_from="2026-01-01", date_to="2026-12-31")


def _doc(org, kind, rows=None):
    return frappe._dict(doctype="Regulated Report", organization=org, report_kind=kind, periodicity="year", year=2026,
                        period_number=1, period_from="2026-01-01", period_to="2026-12-31", report_type="original",
                        rows=[frappe._dict(r) for r in rows or []], appendix_rows=[], flags=frappe._dict())


def _rows(filters, module):
    """{(section, code): row} of the generator, the rows as «Заповнити все» stores them."""
    from beeone_app.tax_reporting.fill import _rows_of

    lines, _table = _rows_of(module.execute(frappe._dict(filters))[1])
    return {(r["section"], r["row_code"]): r for r in lines}


def _counterparty_of(org):
    """The counterparty that represents the organization (its «Контрагент організації»)."""
    doc = frappe.get_doc("Organization", org)
    counterparty = make_counterparty(edrpou=doc.edrpou, is_supplier=1).name
    doc.own_counterparty = counterparty
    doc.save(ignore_permissions=True)
    return counterparty


def _entry(org, dr, cr, amount, dr_cp=None, cr_cp=None, day="2026-03-10"):
    values = {}
    if dr_cp:
        values.update(subconto_dr_kind_1="counterparty", subconto_dr_1=dr_cp)
    if cr_cp:
        values.update(subconto_cr_kind_1="counterparty", subconto_cr_1=cr_cp)
    return make_ledger_entry(dr, cr, amount, org, day, **values)


class TestKinds(HiveFirmTestCase):
    def test_kinds_and_appendices(self):
        k = report_kinds.BY_CODE["fin_consolidated"]
        self.assertEqual((k["form_code"], k["form_sub"], k["form_version"], k["xsd_name"]), ("J09", "017", "03", "J0901703.xsd"))
        self.assertEqual((k["recipient"], k["periodicity"], k["deadline_days"], k["payment_days"]), ("ДПС", "year", 120, None))
        self.assertEqual([(a["appendix_sub"], a["appendix_xsd"]) for a in report_kinds.APPENDICES["fin_consolidated"]],
                         [("018", "J0901801.xsd"), ("019", "J0901902.xsd"), ("021", "J0902102.xsd")])
        s = report_kinds.BY_CODE["fin_segments"]
        self.assertEqual((s["form_code"], s["form_sub"], s["form_version"], s["xsd_name"]), ("S01", "060", "07", "S0106007.xsd"))
        self.assertEqual((s["periodicity"], s["deadline_days"]), ("year", 59))
        report_kinds.ensure_predefined()
        for code in ("fin_consolidated", "fin_segments"):
            self.assertTrue(frappe.db.exists("Report Kind", {"code": code}), code)
        catalog = {row[3]: row for row in CATALOG if row[3] in ("fin_consolidated", "fin_segments")}
        self.assertEqual(set(catalog), {"fin_consolidated", "fin_segments"})
        self.assertIn("Для груп підприємств", catalog["fin_consolidated"][4])
        self.assertIn("Для підприємств, що розкривають сегменти", catalog["fin_segments"][4])

    def test_consolidation_parent_field(self):
        meta = frappe.get_meta("Organization")
        field = meta.get_field("consolidation_parent")
        self.assertEqual((field.fieldtype, field.options), ("Link", "Organization"))
        parent = make_organization()
        child = make_organization(consolidation_parent=parent.name)
        self.assertEqual(fin_consolidated.group(parent.name), [parent.name, child.name])
        parent.consolidation_parent = parent.name
        self.assertRaises(frappe.ValidationError, parent.save)
        self.assertRaises(frappe.ValidationError, make_organization, consolidation_parent=child.name)


class TestConsolidated(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.parent = make_organization(phone="+38 (044) 123-45-67", katottg=KATOTTG).name
        self.child = make_organization(consolidation_parent=self.parent).name
        for org in (self.parent, self.child):
            make_reporting_setting(organization=org, tax_office_code="2657")
            make_responsible_person(organization=org)
        cp_parent, cp_child = _counterparty_of(self.parent), _counterparty_of(self.child)
        outside = make_counterparty().name
        self.filters = dict(organization=self.parent, **FILTERS)
        p, s = self.parent, self.child
        _entry(p, "311", "401", 300000)
        _entry(p, "281", "631", 500000, cr_cp=outside)                 # goods bought outside
        _entry(p, "361", "702", 1000000, dr_cp=outside)                # sold outside: revenue 1 000
        _entry(p, "902", "281", 600000)
        _entry(s, "281", "631", 300000, cr_cp=outside)
        _entry(s, "361", "702", 800000, dr_cp=outside)                 # sold outside
        _entry(s, "361", "702", 200000, dr_cp=cp_parent)               # sold to the parent: revenue 1 000 in all
        _entry(s, "902", "281", 300000)
        _entry(s, "311", "361", 150000, cr_cp=cp_parent)               # the parent paid 150: 50 owed
        _entry(p, "281", "631", 200000, cr_cp=cp_child)                # the parent bought from the child
        _entry(p, "631", "311", 150000, dr_cp=cp_child)

    def test_income_statement_excludes_the_intragroup_sales(self):
        rows = _rows(self.filters, fin_consolidated)
        self.assertEqual(rows[("Ф2-к", "2000")]["value"], 1800)
        self.assertEqual(rows[("Ф2-к", "2050")]["value"], 700)
        self.assertEqual(rows[("Ф2-к", "2090")]["value"], 1100)
        # the single statement of the parent is not the consolidated one
        alone, _sales = fin_consolidated.results(self.child, "2026-12-31")
        self.assertEqual(alone["2000"]["current"], 1000)

    def test_balance_excludes_the_intragroup_balances(self):
        rows = _rows(self.filters, fin_consolidated)
        # receivables 1 000 (parent) + 850 (child, 50 of them from the parent) − 50
        self.assertEqual(rows[("Ф1-к", "1125")]["value"], 1800)
        # payables 550 (parent, 50 of them to the child) + 300 (child) − 50
        self.assertEqual(rows[("Ф1-к", "1615")]["value"], 800)
        self.assertEqual(rows[("Ф1-к", "1300")]["value"], rows[("Ф1-к", "1900")]["value"])
        _values, excluded = fin_consolidated.balance(self.parent, "2026-12-31")
        self.assertEqual((excluded["1125"]["closing"], excluded["1615"]["closing"]), (50000, 50000))

    def test_cash_flow_and_equity_add_the_group(self):
        rows = _rows(self.filters, fin_consolidated)
        self.assertEqual(rows[("Ф3-к", "3000")]["value"], 150)
        self.assertEqual(rows[("Ф3-к", "3100")]["value"], 150)
        # the registered capital of the parent (the result of the year is not closed to 44)
        self.assertEqual(rows[("Ф4-к", "4300")]["value"], 300)

    def test_minority_share_is_a_warning(self):
        checks = {c["check_code"]: c for c in fin_consolidated.run_controls(self.filters)}
        self.assertEqual(checks["ФК-1"]["result"], "Попередження")
        self.assertEqual(checks["ФК-1"]["check_text"], "Частка неконтрольованих власників не розраховується")
        self.assertEqual(checks["ФК-2"]["result"], "Пройдено")

    def test_xml_passes_the_xsd(self):
        rows = [{"section": r["section"], "row_code": r["row_code"], "value": r["value"], "formula": r["formula"],
                 "is_manual": 0} for r in _rows(self.filters, fin_consolidated).values()]
        files = xml_export.report_files(_doc(self.parent, "fin_consolidated", rows), fill_date=getdate("2027-03-01"))
        self.assertEqual([n[14:22] for n, _d in files], ["J0901703", "J0901801", "J0901902", "J0902102"])
        _name, head, f1 = xml_export.parse(files[0][1])
        self.assertEqual([d["C_DOC_SUB"] for d in head["LINKED_DOCS"]["DOC"]], ["018", "019", "021"])
        self.assertEqual((f1["HKATOTTG"], f1["HZY"]), (KATOTTG, "2026"))
        self.assertEqual(f1["R1125G4"], "1800")
        self.assertEqual(f1["R1300G4"], f1["R1900G4"])
        self.assertNotIn("R1490G4", f1)
        f2 = xml_export.parse(files[1][1])[2]
        self.assertEqual((f2["R2000G3"], f2["R2050G3"]), ("1800", "700"))
        f4 = xml_export.parse(files[3][1])[2]
        self.assertEqual((f4["R4300G10"], f4["R4300G12"]), ("300", "300"))
        self.assertNotIn("R4300G11", f4)

    def test_regulated_report_is_filled_printed_and_exported(self):
        from beeone_app.tax_reporting.blanks import values

        report_kinds.ensure_predefined()
        report_kinds.ensure_appendices()
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": self.parent, "report_kind": "fin_consolidated",
                              "periodicity": "year", "period_from": "2026-01-01", "report_type": "original",
                              "posting_date": "2027-03-01"}).insert()
        doc.fill_all()
        doc.reload()
        rows = {(r.section, r.row_code): r for r in doc.rows}
        self.assertEqual((rows[("Ф2-к", "2000")].value, rows[("Ф1-к", "1125")].value), (1800, 1800))
        self.assertEqual(str(doc.filing_deadline), "2027-04-30")
        self.assertEqual([a.appendix_code for a in doc.appendices], ["Ф2-к", "Ф3-к", "Ф4-к"])
        checks = {c.check_code: c.result for c in doc.checks}
        self.assertEqual((checks["ФК-1"], checks["ФК-3"]), ("Попередження", "Пройдено"))
        # a line changed by hand goes to the XML
        row = rows[("Ф2-к", "2000")]
        row.value, row.is_manual = 1805, 1
        doc.save()
        files = xml_export.report_files(doc.name, fill_date=getdate("2027-03-01"))
        self.assertEqual(xml_export.parse(files[1][1])[2]["R2000G3"], "1805")
        self.assertIn("Консолідований баланс", values.printable(doc))

    def test_print_form(self):
        from beeone_app.tax_reporting.blanks.forms import fin_consolidated as blank

        pages = blank.pages(_doc(self.parent, "fin_consolidated"), {"HBOS": "Іваненко І. І."})
        self.assertEqual(len(pages), 4)
        self.assertIn("Консолідований баланс", pages[0])
        self.assertIn("Дебіторська заборгованість за продукцію, товари, роботи, послуги", pages[0])
        self.assertIn("За аналогічний період попереднього року", pages[1])


class TestSegments(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_reporting_setting(organization=self.org, tax_office_code="2657")
        make_responsible_person(organization=self.org)
        revenue = frappe.db.get_value("Income Expense Item", {"predefined_id": fin_segments.REVENUE_ITEM}) \
            or make_income_expense_item(item_kind="income", expense_class=None, predefined_id=fin_segments.REVENUE_ITEM).name
        cost = make_income_expense_item(expense_class=fin_segments.COST_CLASS).name
        self.lines = [make_business_line(title=f"Напрям {n} {frappe.generate_hash(length=6)}").name for n in (1, 2)]
        for line, income, expense in zip(self.lines, (300000, 700000), (100000, 400000)):
            make_income_expense_entry(organization=self.org, business_line=line, income_expense_item=revenue,
                                      income=income, date="2026-05-10")
            make_income_expense_entry(organization=self.org, business_line=line, income_expense_item=cost,
                                      expense=expense, date="2026-05-10")
        self.filters = dict(organization=self.org, **FILTERS)

    def test_segments_by_the_business_lines(self):
        rows = _rows(self.filters, fin_segments)
        names = {code: r["text_value"] for (_s, code), r in rows.items() if code.startswith("S.")}
        self.assertEqual(len(names), 2)
        self.assertEqual((rows[("Ф6", "011.1")]["value"], rows[("Ф6", "011.2")]["value"]), (700, 300))
        self.assertEqual((rows[("Ф6", "081.1")]["value"], rows[("Ф6", "180.2")]["value"]), (400, 200))
        checks = {c["check_code"]: c["result"] for c in fin_segments.run_controls(self.filters)}
        self.assertEqual((checks["Ф6-1"], checks["Ф6-2"]), ("Попередження", "Пройдено"))

    def test_no_business_lines_is_manual(self):
        org = make_organization().name
        rows = _rows(dict(organization=org, **FILTERS), fin_segments)
        self.assertEqual(rows[("Ф6", "011.1")]["value"], 0)
        checks = {c["check_code"]: c for c in fin_segments.run_controls(dict(organization=org, **FILTERS))}
        self.assertEqual((checks["Ф6-2"]["result"], checks["Ф6-2"]["check_text"]), ("Попередження", "Показники введено вручну"))

    def test_regulated_report_is_filled_and_exported(self):
        report_kinds.ensure_predefined()
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": self.org, "report_kind": "fin_segments",
                              "periodicity": "year", "period_from": "2026-01-01", "report_type": "original",
                              "posting_date": "2027-02-01"}).insert()
        doc.fill_all()
        doc.reload()
        rows = {r.row_code: r for r in doc.rows}
        self.assertEqual((rows["011.1"].value, rows["011.2"].value), (700, 300))
        self.assertTrue(rows["S.1"].text_value)
        self.assertEqual(str(doc.filing_deadline), "2027-03-01")
        files = xml_export.report_files(doc.name, fill_date=getdate("2027-02-01"))
        self.assertEqual(xml_export.parse(files[0][1])[2]["A011_17"], "1000.00")

    def test_xml_passes_the_xsd(self):
        rows = [{"section": r["section"], "row_code": r["row_code"], "value": r["value"], "text_value": r["text_value"],
                 "is_manual": 0} for r in _rows(self.filters, fin_segments).values()]
        rows = [r if r["row_code"] != "011.2" else {**r, "value": 350, "is_manual": 1} for r in rows]  # by hand
        files = xml_export.report_files(_doc(self.org, "fin_segments", rows), fill_date=getdate("2027-02-01"))
        self.assertEqual([n[14:22] for n, _d in files], ["S0106007"])
        body = xml_export.parse(files[0][1])[2]
        # xs:decimal of S0106007 is written with two digits (xml_export._text)
        self.assertEqual((body["A011_3"], body["A011_5"], body["A011_17"]), ("700.00", "350.00", "1050.00"))
        self.assertEqual((body["A180_3"], body["A180_5"], body["A190_17"]), ("300.00", "250.00", "550.00"))
        self.assertEqual(body["S3"], rows[0]["text_value"])
        self.assertEqual(body["REP_NYEAR"], "2026")
