# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2820 (audit 2026-12-11): the sums of the profit tax and the single tax declarations, with numeric examples.

Sources: docs/звітність/декларація-прибуток.md (lines 09, 10–11, 16, the appendix АВ, the versions of the form),
docs/бухоблік/звіт-податкові-різниці.md (ст. 139.1 / 139.2, the losses of the past years), docs/звітність/
декларація-єп-фоп.md and декларація-єп-юрособи.md (the excess over the limit, the military levy, the appendix 1 with
ЄСВ, the correction lines). Every XML is built and validated by the official XSD of ДПС (xml_export.build does it).
"""

import frappe
from frappe.utils import getdate

from beeone_app.ledger import tax_differences as td
from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import ep_fop as ep_fop_blank
from beeone_app.tax_reporting.blanks.forms import ep_llc as ep_llc_blank
from beeone_app.tax_reporting.report.profit_tax_return import profit_tax_return as profit
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.payroll import make_employee, make_individual
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.tax_reporting import test_xml_profit
from beeone_app.tests.tax_reporting.test_xml_profit import PROFIT, parameter, report


def rows(section, values):
    return [(section, str(i), v) for i, v in enumerate(values, 1)]


class TestProfitArithmetic(BeeOneTestCase):
    """Lines 09–17 and the appendix АВ as pure arithmetic."""

    def test_line_16_is_the_tax_of_the_previous_period_not_the_paid_one(self):
        # 15 = 900 × 18 % = 162; the declaration of the previous period of the year had 15 = 100 → 16 = 100, 17 = 62
        values, _ = profit.form_values({"01": 1000, "09": 900}, {}, 18, previous=100)
        self.assertEqual((values["12"], values["13"], values["15"], values["16"], values["17"]), (900, 162, 162, 100, 62))

    def test_line_09_is_the_result_of_f2_when_given(self):
        values, _ = profit.form_values({"01": 1000, "05": 300, "09": 650}, {}, 18)
        self.assertEqual((values["04"], values["08"], values["09"]), (1000, 300, 650))

    def test_lines_10_11_come_from_the_tax_differences_with_the_documented_loss(self):
        values, _ = profit.form_values({"09": 900}, {"18": 500, "loss_used": 200}, 18, previous=50,
                                       differences=(100, 40))
        # 11 = 40 differences + 200 used loss; 12 = 900 + 100 − 240 = 760; 13 = 136.8; 17 = 136.8 − 50
        self.assertEqual((values["10"], values["11"], values["12"], values["13"], values["17"]),
                         (100, 240, 760, 136.8, 86.8))

    def test_manual_lines_10_11_replace_the_differences(self):
        values, _ = profit.form_values({"09": 900}, {"11": 10}, 18, differences=(100, 40))
        self.assertEqual((values["10"], values["11"], values["12"]), (0, 10, 890))

    def test_the_advance_on_the_dividends(self):
        # paid 100 000, of them 30 000 to individuals, all over the object: 5 = 70 000, 6 = 70 000 × 18 % = 12 600
        av = profit.advance_values({}, (100000, 30000, 100000), 18, previous=2000)
        self.assertEqual((av["av_1"], av["av_1_1"], av["av_4"], av["av_5"], av["av_6"], av["av_prev"]),
                         (100000, 30000, 100000, 70000, 12600, 2000))
        # line 5 is not above line 4 (the excess over the object, entered by hand)
        av = profit.advance_values({"av_4": 50000}, (100000, 30000, 0), 18)
        self.assertEqual((av["av_5"], av["av_6"]), (50000, 9000))


class TestTaxDifferences(BeeOneTestCase):
    """ст. 139.1 without the reserve of doubtful debts, ст. 139.2 with it; the loss of the past years in full."""

    def setUp(self):
        super().setUp()
        self.org = make_organization().name

    def entry(self, dr, cr, amount, rule, day, registrar_type=None, hopeless=False):
        if registrar_type:
            from frappe.beeone.registers.record_set import RecordSet, register_write

            adjustment = frappe.get_doc({"doctype": "Debt Adjustment", "organization": self.org,
                                         "posting_date": day, "is_hopeless_debt": int(hopeless)})
            adjustment.name = f"T2820-DA-{frappe.generate_hash(length=8)}"
            adjustment.db_insert()
            with register_write():
                RecordSet("Ledger Entry", registrar_type, adjustment.name).replace([{
                    "organization": self.org, "account_dr": dr, "account_cr": cr, "amount": amount,
                    "posting_date": day, "rule_code": rule}])
            return
        make_ledger_entry(dr, cr, amount, organization=self.org, posting_date=day, rule_code=rule)

    def test_reserve_38_is_article_139_2_and_only_hopeless_debts_decrease(self):
        self.entry("944", "38", 10000, "РЕЗ-1", "2026-02-10")            # the reserve accrued: + 10 000
        self.entry("38", "719", 3000, "РЕЗ-2", "2026-03-10")             # the reserve released: − 3 000
        self.entry("38", "361", 4000, "КБ-2", "2026-03-12", "Debt Adjustment", hopeless=True)  # − 4 000
        self.entry("38", "361", 2000, "КБ-2", "2026-03-13", "Debt Adjustment")  # not hopeless: no decrease
        self.entry("944", "361", 1500, "КБ-1", "2026-03-14")             # written off without the reserve: + 1 500
        self.entry("949", "471", 5000, "РЕЗ-3", "2026-03-15")            # ст. 139.1: + 5 000
        self.entry("471", "661", 1200, "РЕЗ-6", "2026-03-20")            # ст. 139.1: − 1 200
        start, end = "2026-01-01", "2026-03-31"
        # the debit of 38 (9 000) is no use of a reserve of ст. 139.1 any more
        self.assertEqual((td.reserves_book(self.org, start, end), td.reserves_tax(self.org, start, end)), (5000, 1200))
        self.assertEqual((td.debts_book(self.org, start, end), td.debts_tax(self.org, start, end)), (11500, 7000))
        kinds = {row["kind"]: row for row in td.kind_rows(self.org, start, end) if not row["indent"]}
        self.assertEqual(kinds["Сумнівні та безнадійні борги"]["adjustment"], 4500)
        self.assertEqual(td.declaration_differences(self.org, start, end), (16500, 8200))

    def test_the_release_is_limited_by_the_reserve_accrued_before(self):
        self.entry("944", "38", 1000, "РЕЗ-1", "2026-01-10")
        self.entry("38", "719", 1500, "РЕЗ-2", "2026-02-10")
        self.assertEqual(td.doubtful_release(self.org, "2026-01-01", "2026-03-31"), 1000)

    def test_the_loss_of_the_previous_year_is_not_cut_to_50_percent(self):
        kind = frappe.db.get_value("Report Kind", {"code": "profit_return"}, "name") or "profit_return"
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": self.org, "report_kind": kind, "year": 2025,
            "periodicity": "year", "period_number": 1, "period_from": "2025-01-01", "period_to": "2025-12-31",
            "report_type": "original", "status": "sent", "posting_date": "2026-02-20", "posting_time": "10:00:00",
            "rows": [{"section": "declaration", "row_code": "12", "row_title": "12", "value": -200000}],
        })
        doc.flags.ignore_validate = doc.flags.ignore_mandatory = doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)
        self.assertEqual(td.prior_loss_amount(self.org, "2026-01-01", "2026-03-31"), 200000)


class TestProfitPreviousPeriod(BeeOneTestCase):
    def test_line_16_is_line_15_of_the_declaration_of_the_previous_period(self):
        org = make_organization().name
        kind = frappe.db.get_value("Report Kind", {"code": "profit_return"}, "name") or "profit_return"
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": kind, "year": 2026,
            "periodicity": "quarter", "period_number": 3, "period_from": "2026-07-01", "period_to": "2026-09-30",
            "report_type": "original", "status": "sent", "posting_date": "2026-11-09", "posting_time": "10:00:00",
            "rows": [{"section": "declaration", "row_code": "15", "row_title": "15", "value": 12345},
                     {"section": "appendix_av", "row_code": "av_6", "row_title": "av_6", "value": 900}],
        })
        doc.flags.ignore_validate = doc.flags.ignore_mandatory = doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)
        filters = frappe._dict(organization=org, periodicity="quarter")
        self.assertEqual(profit.previous_values(filters, getdate("2026-12-31")), {"15": 12345, "av_6": 900})
        # the first quarter and the annual payer have no previous period of the year
        self.assertEqual(profit.previous_values(filters, getdate("2026-03-31")), {})
        self.assertEqual(profit.previous_values(frappe._dict(filters, periodicity="year"), getdate("2026-12-31")), {})

    def test_without_the_stored_declaration_the_previous_period_is_calculated(self):
        from beeone_app.tests.factories.company import make_accounting_policy
        from beeone_app.tests.factories.ledger import make_ledger_policy

        parameter("profit_tax_rate", 18, "2026-01-01")
        org = make_organization().name
        make_accounting_policy(organization=org)
        make_ledger_policy(organization=org)
        # Q1 has no stored declaration: line 15 of its calculation (no turnover — 0)
        filters = frappe._dict(organization=org, periodicity="quarter", year=2026, period_number=2)
        self.assertEqual(profit.previous_values(filters, getdate("2026-06-30")), {"15": 0.0, "av_6": 0.0})

    def test_the_report_shows_the_appendix_av_of_the_dividends_paid(self):
        from beeone_app.tests.factories.company import make_accounting_policy
        from beeone_app.tests.factories.ledger import make_ledger_policy

        parameter("profit_tax_rate", 18, "2026-01-01")
        org = make_organization().name
        make_accounting_policy(organization=org)
        make_ledger_policy(organization=org)
        make_ledger_entry("671", "311", 50000, organization=org, posting_date="2026-02-15")
        result = profit.execute(dict(organization=org, year=2026, periodicity="quarter", period_number=1))
        data = result[1] if isinstance(result, (list, tuple)) else result["result"]
        av = {row["line"]: row["amount"] for row in data if isinstance(row, dict) and row.get("section") == "appendix_av"}
        # no annual declaration of 2025: all the dividends are over the object; 50 000 × 18 % = 9 000
        self.assertEqual((av["av_1"], av["av_4"], av["av_5"], av["av_6"], av["av_prev"]), (50000, 50000, 50000, 9000, 0))


class TestXmlAudit(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.kved = test_xml_profit.TestXmlProfit.make_kved()
        self.org = make_organization(legal_address="Україна, 03062, місто Київ, вул.Чистяківська, будинок 23, офіс 3",
                                     main_kved=self.kved.name).name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        employee = make_employee(organization=self.org, individual=make_individual(tax_id="3474613973").name)
        make_responsible_person(organization=self.org, employee=employee.name, person_name="Владислав ЧОРНОБАЙ")

    def files(self, doc):
        files = xml_export.report_files(doc, fill_date=getdate("2026-10-20"))
        return [(name, *xml_export.parse(data)) for name, data in files]

    def entrepreneur(self):
        fop = make_organization(legal_entity_kind="individual_entrepreneur", main_kved=self.kved.name,
                                legal_address="Україна, 03062, місто Київ, вул. Тестова, 1, кв. 2").name
        make_reporting_setting(organization=fop, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        return fop

    def saved(self, doc, status="sent"):
        """The in-memory report as a stored one (the declaration a correcting one corrects): stored by its quarter, as
        the form keeps it (fill.set_period)."""
        end = getdate(doc.period_to)
        quarter_from = end.replace(day=1, month=end.month - 2) if doc.periodicity == "quarter" else doc.period_from
        stored = frappe.get_doc({**{k: v for k, v in doc.items() if k not in ("flags", "rows")}, "status": status,
                                 "period_from": quarter_from,
                                 "posting_time": "10:00:00",
                                 "rows": [{k: r[k] for k in ("section", "row_code", "row_title", "value")}
                                          for r in doc.rows]})
        stored.flags.ignore_validate = stored.flags.ignore_mandatory = stored.flags.ignore_links = True
        stored.insert(ignore_permissions=True)
        frappe.db.set_value("Regulated Report", stored.name, "creation", "2026-01-01 00:00:00")
        return stored

    # ------------------------------------------------------------ the profit tax

    def test_profit_declaration_with_the_appendix_av(self):
        av = [("appendix_av", code, value) for code, value in (
            ("av_1", 100000), ("av_1_1", 30000), ("av_4", 100000), ("av_5", 70000), ("av_6", 12600), ("av_prev", 2000))]
        files = self.files(report("profit_return", PROFIT + av, self.org, "year", 2025, 1, period_to="2025-12-31"))
        (_m, xsd, head, body), (av_name, av_xsd, _h, av_body), (_r, ri_xsd, _rh, _rb) = files
        self.assertEqual((xsd, av_xsd, ri_xsd), ("J0100129.xsd", "J0111629.xsd", "J0111829.xsd"))
        self.assertEqual((body["HD1"], body["HD6"], body["R020G3"], body["R021G3"], body["R022G3"]),
                         ("1", "1", "12600", "2000", "10600"))
        self.assertEqual(body["R018G3"], "150000")  # line 16 of the report: the tax of the previous period
        self.assertEqual((av_body["R001G3"], av_body["R011G3"], av_body["R004G3"], av_body["R005G3"],
                          av_body["R006G1"], av_body["R006G3"]), ("100000", "30000", "100000", "70000", "18.00", "12600"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], av_name)

    def test_profit_declarations_of_2025_take_the_versions_of_their_periods(self):
        for number, version in ((1, "26"), (2, "27"), (3, "28"), (4, "29")):
            files = self.files(report("profit_return", PROFIT, self.org, "quarter", 2025, number))
            self.assertEqual((files[0][1], files[1][1]), (f"J01001{version}.xsd", f"J01118{version}.xsd"))

    # ------------------------------------------------------------ the single tax of an entrepreneur

    def test_entrepreneur_excess_is_taxed_only_at_15_percent(self):
        fop = self.entrepreneur()
        # 9 000 000 cumulative, 6 000 000 before the quarter, 1 500 000 over the limit 7 500 000, the rate 5 %
        values = rows("ep_group_3_5pct", [3, 9, 0, 9000000, 6000000, 3000000, 5, 0, 0, 0, 0, 0, 0, 1500000, 0])
        form = ep_fop_blank.form_values(report("ep_fop", values, fop, "quarter", 2026, 3))
        self.assertEqual((form["R006G3"], form["R007G3"], form["R008G3"]),
                         ("7 500 000,00", "1 500 000,00", "9 000 000,00"))
        # 7 500 000 × 5 % = 375 000 and 1 500 000 × 15 % = 225 000 — not 9 000 000 × 5 % + 225 000
        self.assertEqual((form["R011G3"], form["R009G3"], form["R012G3"], form["R013G3"], form["R014G3"]),
                         ("375 000,00", "225 000,00", "600 000,00", "300 000,00", "300 000,00"))
        # the previous periods over the limit too: 8 000 000 = 7 500 000 × 5 % + 500 000 × 15 %
        values = rows("ep_group_3_5pct", [3, 9, 0, 9000000, 8000000, 1000000, 5, 0, 0, 0, 0, 0, 0, 1500000, 0])
        form = ep_fop_blank.form_values(report("ep_fop", values, fop, "quarter", 2026, 3))
        self.assertEqual((form["R013G3"], form["R014G3"]), ("450 000,00", "150 000,00"))

    def make_ssc(self, fop, quarter, months):
        doc = frappe.get_doc({
            "doctype": "SSC Self Calculation", "organization": fop, "posting_date": f"2026-{quarter * 3:02d}-28",
            "posting_time": "10:00:00", "year": 2026, "quarter": quarter, "base_kind": "minimum", "rate": 22,
            "months": [{"month": f"2026-{m:02d}-01", "base": 8647, "rate": 22, "amount": 1902.34} for m in months],
        })
        doc.insert(ignore_permissions=True)
        doc.submit()

    def test_entrepreneur_appendix_1_with_the_ssc(self):
        fop = self.entrepreneur()
        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        self.make_ssc(fop, 2, (4, 5, 6))
        self.make_ssc(fop, 3, (7, 8, 9))
        values = rows("ep_group_3_5pct", [3, 9, 2, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 15000, 1200000, 0, 20000])
        (main_name, xsd, head, body), (name, ssc_xsd, ssc_head, ssc) = self.files(report("ep_fop", values, fop, "quarter", 2026, 3))
        self.assertEqual((xsd, ssc_xsd, ssc_head["C_DOC_VER"]), ("F0103309.xsd", "F0133109.xsd", "9"))
        self.assertEqual((body["HD1"], body["R021G3"]), ("1", "5707.02"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], name)
        # the months of the quarter only: 3 × 8 647 base, 22 %, 3 × 1 902,34
        self.assertEqual((ssc["R097G2"], ssc["R097G3"], ssc["R097G4"], ssc["R09G2"], ssc["R09G4"]),
                         ("8647.00", "22.00", "1902.34", "25941.00", "5707.02"))
        self.assertNotIn("R096G4", ssc)
        self.assertEqual((ssc["R081G1"], ssc["H3KV"], ssc["HTIN"]), ("6", "1", body["HTIN"]))

    def test_entrepreneur_annual_appendix_1(self):
        fop = self.entrepreneur()
        for name, value in (("military_levy_ep12_share", 10), ("min_wage", 8647)):
            parameter(name, value, "2026-01-01")
        for quarter in (1, 2, 3, 4):
            self.make_ssc(fop, quarter, range(quarter * 3 - 2, quarter * 3 + 1))
        values = rows("ep_group_2", [2, 12, 0, 900000, 0, 0, 0, 0, 0, 1600, 19200, 19200, 0, 0, 0])
        (_m, xsd, _h, body), (_n, ssc_xsd, _sh, ssc) = self.files(report("ep_fop", values, fop, "year", 2026, 1))
        self.assertEqual((xsd, ssc_xsd), ("F0103407.xsd", "F0134107.xsd"))
        self.assertEqual((ssc["R09G4"], body["R021G3"], ssc["HY"]), ("22828.08", "22828.08", "1"))

    def test_entrepreneur_correcting_declaration(self):
        fop = self.entrepreneur()
        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        self.make_ssc(fop, 3, (7, 8, 9))
        before = rows("ep_group_3_5pct", [3, 9, 2, 1000000, 800000, 200000, 5, 10000, 0, 0, 0, 0, 1000000, 0, 10000])
        self.saved(report("ep_fop", before, fop, "quarter", 2026, 3))
        after = rows("ep_group_3_5pct", [3, 9, 2, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 0, 1200000, 0, 20000])
        (_m, _x, head, body), (_n, _sx, _sh, ssc) = self.files(
            report("ep_fop", after, fop, "quarter", 2026, 3, report_type="correcting"))
        self.assertEqual((head["C_DOC_TYPE"], body["HZU"], body["H3KVP"], body["HZYP"]), ("2", "1", "1", "2026"))
        # to pay: before 10 000, now 20 000 → +10 000 and the fine 3 % = 300
        self.assertEqual((body["R015G3"], body["R016G3"], body["R017G3"], body["R018G3"], body["R019G1"], body["R019G3"]),
                         ("10000.00", "20000.00", "10000.00", "0.00", "3.00", "300.00"))
        # the military levy: 2 000 → 4 000
        self.assertEqual((body["R026G3"], body["R027G3"], body["R028G3"], body["R029G3"]),
                         ("2000.00", "4000.00", "2000.00", "0.00"))
        self.assertEqual((ssc["HZU"], ssc["R0101G3"], ssc["R0102G3"], ssc["R0103G3"], ssc["R0104G3"]),
                         ("1", "5707.02", "5707.02", "0.00", "0.00"))

    def test_a_correcting_declaration_needs_the_corrected_one(self):
        fop = self.entrepreneur()
        values = rows("ep_group_3_5pct", [3, 9, 2, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 0, 1200000, 0, 20000])
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(report("ep_fop", values, fop, "quarter", 2026, 3, report_type="correcting"))

    # ------------------------------------------------------------ the single tax of a legal entity

    def test_legal_entity_excess_is_taxed_and_no_military_levy(self):
        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        # 10 000 000 cumulative, 6 000 000 before, 1 000 000 over the limit, the rate 5 % (column 4)
        values = rows("declaration", [0, 10000000, 6000000, 4000000, 5, 0, 0, 0, 3, 1000000])
        doc = report("ep_llc", values, self.org, "quarter", 2026, 3)
        ((_name, xsd, _head, body),) = self.files(doc)
        self.assertEqual(xsd, "J0103509.xsd")
        # 6: 9 000 000 × 5 % = 450 000; 7: 1 000 000 × 5 % × 2 = 100 000 (the form: (2 + 3 + 4) × С × 2)
        self.assertEqual((body["R001G4"], body["R002G4"], body["R005G4"], body["R006G4"], body["R007G4"]),
                         ("9000000.00", "1000000.00", "10000000.00", "450000.00", "100000.00"))
        self.assertEqual((body["R008G4"], body["R009G4"], body["R010G4"], body["R012G4"]),
                         ("550000.00", "300000.00", "250000.00", "250000.00"))
        for line in ("R019G3", "R019G4", "R020G4", "R021G4", "R022G4"):
            self.assertNotIn(line, body)
        self.assertNotIn("R019G4", ep_llc_blank.form_values(doc))

    def test_legal_entity_correcting_declaration(self):
        before = rows("declaration", [1, 2500000, 1600000, 900000, 3, 27000, 20000, 7000, 3, 0])
        self.saved(report("ep_llc", before, self.org, "quarter", 2026, 3))
        after = rows("declaration", [1, 2600000, 1600000, 1000000, 3, 30000, 20000, 10000, 3, 0])
        ((_name, _xsd, _head, body),) = self.files(
            report("ep_llc", after, self.org, "quarter", 2026, 3, report_type="correcting", correction_number=1))
        # 12: 2 500 000 × 3 % − 48 000 = 27 000 before, 2 600 000 × 3 % − 48 000 = 30 000 now → +3 000, fine 90
        self.assertEqual((body["HZU"], body["HNUM_U"], body["R012G3"]), ("1", "1", "30000.00"))
        self.assertEqual((body["R013G3"], body["R014G3"], body["R015G3"], body["R016G3"], body["R017G3"]),
                         ("27000.00", "30000.00", "3000.00", "0.00", "90.00"))
