"""T-2829: sick leaves and vacations — the fund pays a work injury, care and quarantine from the first day; the vacation pay
is taxed (PIT, military levy) in its accrual month and its ЄСВ goes by the months of the days; the average of a vacation
leaves out the kinds «Не враховувати в середньому» and spreads the bonuses of a period; the vacation reserve takes the
average by calendar days; the unpaid vacations of ст. 25 and up to 15 days of ст. 26 keep the working year; «Заповнити
святкові дні» sets nothing under the martial law; the employer's sick days go to 949.

Source of truth: docs/зарплата/лікарняний.md, відпустка.md, нарахування-зарплати.md, залишки-відпусток.md,
інвентаризація-резерву-відпусток.md, графіки-роботи.md, види-нарахувань-і-утримань.md.
"""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.payroll import absences, average_pay, vacation_balance as vb
from beeone_app.tests.base import BeeOneTestCase

A = "beeone_app.payroll.absences"
D = Decimal
ORG, EMP = "ORG-T2829", "EMP-T2829"
ZERO_TOTALS = dict.fromkeys(("taxable", "ssc_base", "pit", "military_levy", "ssc", "ssc_base_effective",
                             "min_wage_base", "min_wage_topup"), D(0))


def _whole(employee, start, end):
    return set(absences.days_between(start, end))


def _raw(doctype, children=None, **values):
    """A posted document written straight to the tables (the readers are tested, not the posting)."""
    doc = frappe.get_doc({"doctype": doctype, **values})
    doc.name = f"T2829-{frappe.generate_hash(length=10)}"
    doc.docstatus = 1
    for table, rows in (children or {}).items():
        for row in rows:
            doc.append(table, row)
    doc.db_insert()
    for child in doc.get_all_children():
        child.name, child.parent, child.docstatus = frappe.generate_hash(length=12), doc.name, 1
        child.db_insert()
    return doc


def _accrual(month, rows):
    return _raw("Payroll Accrual", {"accruals": [{"employee": EMP, "earning_kind": k, "amount": a} for k, a in rows]},
                organization=ORG, pay_period=month, posting_date=month)


def _vacation(date_from, date_to, accrual_month, parts):
    return _raw("Vacation", {"distribution": [{"month": m, "earning_kind": "vacation_pay", "days": d, "amount": a} for m, d, a in parts]},
                organization=ORG, employee=EMP, vacation_kind="annual_main", date_from=date_from, date_to=date_to,
                accrual_month=accrual_month, amount=sum(a for _m, _d, a in parts))


# vacation 28.06–11.07.2026, 14 days by 328.77: June 3 days, July 11 days
JUNE, JULY = "2026-06-01", "2026-07-01"
JUNE_PART, JULY_PART, VACATION = 986.31, 3616.47, 4602.78


class TestT2829Absences(BeeOneTestCase):
    def _doc(self, doctype, **values):
        doc = frappe.get_doc({"doctype": doctype, "organization": ORG, "employee": EMP, **values})
        doc.name = None
        return doc

    def _calc(self, doc, earnings=D(10000)):
        with mock.patch(f"{A}.employment_days", side_effect=_whole), \
                mock.patch(f"{A}._month_earnings", return_value=(earnings, True)), \
                mock.patch(f"{A}._max_base", return_value=D(0)), \
                mock.patch(f"{A}.unpaid_days", return_value=set()), \
                mock.patch(f"{A}._posted", return_value=[]):
            if doc.doctype == "Vacation":
                absences.calculate_vacation(doc)
            else:
                absences.calculate_sick(doc)
        return doc

    # ------------------------------------------------------------ AC1: the fund pays from the first day

    def test_work_injury_care_and_quarantine_are_paid_by_the_fund_from_the_first_day(self):
        # the average 120 000 / 365 = 328.77
        injury = self._calc(self._doc("Sick Leave", sick_kind="work_injury", date_from="2026-12-01", date_to="2026-12-10"))
        self.assertEqual((injury.percent, injury.employer_days, injury.fund_days), (100, 0, 10))
        self.assertEqual((injury.employer_amount, injury.fund_amount), (0, 3287.7))  # 328.77 × 10
        self.assertEqual({r.earning_kind for r in injury.distribution}, {"sick_pay_fund"})
        for kind in ("child_care", "family_care", "quarantine"):
            doc = self._calc(self._doc("Sick Leave", sick_kind=kind, insurance_years=6, date_from="2026-12-01", date_to="2026-12-07"))
            # by the insured years: 70 %, 328.77 × 0.7 × 7 = 1610.97, all of it the fund's
            self.assertEqual((doc.percent, doc.employer_days, doc.fund_days, doc.employer_amount, doc.fund_amount),
                             (70, 0, 7, 0, 1610.97), kind)

    def test_an_illness_keeps_the_employers_five_days(self):
        doc = self._calc(self._doc("Sick Leave", sick_kind="illness", insurance_years=6, date_from="2026-12-01", date_to="2026-12-10"))
        self.assertEqual((doc.employer_days, doc.fund_days, doc.employer_amount, doc.fund_amount), (5, 5, 1150.7, 1150.7))

    def test_the_new_kinds_are_options_of_the_sick_leave(self):
        options = frappe.get_meta("Sick Leave").get_field("sick_kind").options.split("\n")
        self.assertTrue({"child_care", "family_care", "quarantine", "work_injury"} <= set(options))
        self.assertEqual([absences.sick_percent(k, 2) for k in ("work_injury", "child_care", "quarantine")], [100, 50, 50])

    # ------------------------------------------------------------ AC2: the vacation pay in its accrual month

    def test_the_accrual_month_is_of_the_document_date_not_later_than_the_start(self):
        cases = [("2026-06-25", "2026-07-01", "2026-06-01"), ("2026-07-05", "2026-06-29", "2026-06-01"),
                 ("2026-07-28", "2026-08-03", "2026-07-01")]
        for posted, start, month in cases:
            doc = frappe._dict(posting_date=posted, date_from=start)
            self.assertEqual(str(absences.accrual_month(doc)), month, (posted, start))

    def test_a_vacation_keeps_its_months_and_gets_the_accrual_month(self):
        doc = self._calc(self._doc("Vacation", vacation_kind="annual_main", posting_date="2026-06-24",
                                   date_from="2026-06-28", date_to="2026-07-11"))
        self.assertEqual((doc.amount, str(doc.accrual_month)), (VACATION, JUNE))
        rows = [(str(r.month), r.days, r.amount) for r in doc.distribution]
        self.assertEqual(rows, [(JUNE, 3, JUNE_PART), (JULY, 11, JULY_PART)])
        unpaid = self._calc(self._doc("Vacation", vacation_kind="unpaid", date_from="2026-06-28", date_to="2026-07-11"))
        self.assertIsNone(unpaid.accrual_month)

    def test_the_whole_vacation_pay_is_a_row_of_the_accrual_month(self):
        _vacation("2026-06-28", "2026-07-11", JUNE, [(JUNE, 3, JUNE_PART), (JULY, 11, JULY_PART)])
        june = absences.accrual_rows(ORG, EMP, JUNE)
        self.assertEqual([(r["earning_kind"], r["qty"], r["amount"]) for r in june], [("vacation_pay", 14, VACATION)])
        self.assertEqual(absences.accrual_rows(ORG, EMP, JULY), [])

    def test_a_vacation_posted_before_keeps_its_parts_by_months(self):
        _vacation("2026-06-28", "2026-07-11", None, [(JUNE, 3, JUNE_PART), (JULY, 11, JULY_PART)])
        self.assertEqual([r["amount"] for r in absences.accrual_rows(ORG, EMP, JUNE)], [JUNE_PART])
        self.assertEqual([r["amount"] for r in absences.accrual_rows(ORG, EMP, JULY)], [JULY_PART])
        self.assertEqual(absences.vacation_shift(ORG, EMP, JULY), (0, 0))

    def _taxes(self, month, rows):
        from beeone_app.payroll.calc import military_levy, pit, ssc

        doc = frappe.get_doc({"doctype": "Payroll Accrual", "organization": ORG, "pay_period": month,
                              "accruals": [{"employee": EMP, "earning_kind": k, "amount": a} for k, a in rows]})
        rates = {"rate": D(22), "min_base": D(0), "max_base": D(0)}
        with mock.patch("beeone_app.payroll.calc.pit.posted_month_totals", return_value=dict(ZERO_TOTALS)), \
                mock.patch("beeone_app.payroll.calc.military_levy.posted_month_totals", return_value=dict(ZERO_TOTALS)), \
                mock.patch("beeone_app.payroll.calc.ssc.posted_month_totals", return_value=dict(ZERO_TOTALS)), \
                mock.patch("beeone_app.payroll.calc.pit.manual_rate", return_value=None), \
                mock.patch("beeone_app.payroll.calc.military_levy.manual_rate", return_value=None), \
                mock.patch("beeone_app.payroll.calc.pit.rate_for_month", return_value={"rate": D(18)}), \
                mock.patch("beeone_app.payroll.calc.military_levy.rate_for_month", return_value={"rate": D(5)}), \
                mock.patch("beeone_app.payroll.calc.pit.psp_for_month", return_value=D(0)), \
                mock.patch("beeone_app.payroll.calc.ssc.employee_rates", return_value=rates):
            return (pit.calc_pit(doc, EMP)["amount"], military_levy.calc_military_levy(doc, EMP)["amount"],
                    ssc.calc_ssc(doc, EMP)["amount"])

    def test_pit_in_the_accrual_month_and_the_ssc_by_the_months_of_the_days(self):
        _vacation("2026-06-28", "2026-07-11", JUNE, [(JUNE, 3, JUNE_PART), (JULY, 11, JULY_PART)])
        # June: PIT and military levy of 20 000 + 4 602.78; ЄСВ of 20 000 + 986.31 (the June days)
        self.assertEqual(self._taxes(JUNE, [("salary", 20000), ("vacation_pay", VACATION)]),
                         (D("4428.50"), D("1230.14"), D("4616.99")))
        # July before the June accrual is posted: nothing comes over
        self.assertEqual(self._taxes(JULY, [("salary", 20000)]), (D("3600.00"), D("1000.00"), D("4400.00")))
        _accrual(JUNE, [("salary", 20000), ("vacation_pay", VACATION)])
        # July: PIT and military levy of 20 000 only; ЄСВ of 20 000 + 3 616.47 (the July days paid in June)
        self.assertEqual(self._taxes(JULY, [("salary", 20000)]), (D("3600.00"), D("1000.00"), D("5195.62")))

    # ------------------------------------------------------------ AC3: the average and the reserve

    def test_the_average_of_a_vacation_leaves_out_the_flagged_kinds_and_a_sick_leave_counts_the_compensation(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        aid = make_earning_deduction_kind(average_excluded=1).name
        _accrual("2026-03-01", [("salary", 10000), (aid, 1000), ("vacation_comp", 500), ("sick_pay", 300), ("severance_pay", 700)])
        self.assertEqual(absences._month_earnings(ORG, EMP, "2026-03-01", sick=False), (D(10000), True))
        # Порядок № 1266: every kind of the ЄСВ base but the benefits — the compensation is in, the severance pay is not
        self.assertEqual(absences._month_earnings(ORG, EMP, "2026-03-01", sick=True), (D(11500), True))

    def test_the_flag_is_for_accruals_only(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        with self.assertRaises(frappe.ValidationError):
            make_earning_deduction_kind(earning_class="deduction", average_excluded=1)

    def test_the_months_of_a_bonus_period(self):
        months = lambda pay, period: [m.strftime("%Y-%m") for m in absences.bonus_months(pay, period)]  # noqa: E731
        self.assertEqual(months("2026-03-01", "quarter"), ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(months("2026-04-01", "quarter"), ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(months("2026-08-01", "half_year"), ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"])
        self.assertEqual(months("2026-01-01", "year")[0], "2025-01")
        self.assertEqual(months("2026-12-01", "year")[-1], "2026-12")

    def test_bonuses_of_a_period_are_spread_over_its_months(self):
        # the vacation from 01.06.2026: the period is 06.2025–05.2026, 10 000 a month; a Q1 bonus of 3 000 accrued in
        # April 2026 gives 1 000 to January–March 2026; the bonus of 2025 (12 000, accrued in January 2026) gives 1 000 to
        # each of June–December 2025, the months January–May 2025 are outside the period
        doc = self._doc("Vacation", vacation_kind="annual_main", posting_date="2026-05-20", date_from="2026-06-01", date_to="2026-06-10")
        bonuses = [(date(2026, 4, 1), D(3000), "quarter"), (date(2026, 1, 1), D(12000), "year")]
        with mock.patch(f"{A}._bonuses", return_value=bonuses):
            self._calc(doc)
        earnings = {r.month.strftime("%Y-%m") if hasattr(r.month, "strftime") else str(r.month)[:7]: r.earnings for r in doc.earnings}
        self.assertEqual((earnings["2025-06"], earnings["2025-12"], earnings["2026-01"], earnings["2026-03"], earnings["2026-04"]),
                         (11000, 11000, 11000, 11000, 10000))
        self.assertEqual((doc.total_earnings, doc.total_days), (130000, 365))
        self.assertEqual(doc.average_daily, 356.16)  # 130 000 / 365

    def test_the_reserve_takes_the_average_of_a_vacation_by_calendar_days(self):
        # 2026: 10 000 a month; a sick leave, maternity and severance pay are not in the average; 120 000 / 365 days
        for month in range(1, 13):
            _accrual(f"2026-{month:02d}-01", [("salary", 10000)])
        _accrual("2026-03-01", [("sick_pay", 5000), ("maternity_pay", 3000)])
        _accrual("2026-12-01", [("severance_pay", 7000), ("vacation_comp", 900)])
        with mock.patch(f"{A}.employment_days", side_effect=_whole), \
                mock.patch(f"{A}.unpaid_days", return_value=set()), \
                mock.patch(f"{A}._posted", return_value=[]):
            average = average_pay.average_daily_pay(EMP, ORG, "2026-12-31")
        self.assertEqual(average, D("328.77"))
        from beeone_app.payroll.doctype.vacation_reserve_inventory.vacation_reserve_inventory import row_amount

        # 10 calendar days of unused vacation × 328.77 × 1.22 (ЄСВ)
        self.assertEqual(row_amount(10, average, 22), D("4010.99"))

    def test_the_reserve_period_is_the_year_of_the_inventory(self):
        with mock.patch(f"{A}.earnings_rows", return_value=[{"counted": D(36500), "days": 365}]) as rows:
            self.assertEqual(average_pay.average_daily_pay(EMP, ORG, "2026-12-31"), D(100))
        self.assertEqual(str(rows.call_args[0][0].date_from), "2027-01-01")

    def test_the_patch_sets_the_flag_of_the_predefined_kinds_once(self):
        from beeone_app.patches import t2829_average_excluded
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        # a database before the patch: the flags are 0, the kinds are used by posted accruals; «severance_pay» there is a
        # kind of the user (not predefined) with the same code — a conflict the patch leaves alone
        user_kind = make_earning_deduction_kind().name
        for name in ("vacation_comp", "sick_pay", "severance_pay", user_kind):
            frappe.db.set_value("Earning Deduction Kind", name, "average_excluded", 0)
        frappe.db.set_value("Earning Deduction Kind", "severance_pay", "is_predefined", 0)
        accrual = _accrual("2026-03-01", [("vacation_comp", 500), ("sick_pay", 300), (user_kind, 100)])
        before = frappe.get_all("Payroll Accrual Item", filters={"parent": accrual.name}, fields=["name", "earning_kind", "amount"], order_by="name")
        t2829_average_excluded.execute()
        t2829_average_excluded.execute()
        names = ("vacation_comp", "sick_pay", "severance_pay", "bonus", user_kind)
        flags = dict(frappe.get_all("Earning Deduction Kind", filters={"name": ("in", names)}, fields=["name", "average_excluded"], as_list=True))
        self.assertEqual(flags, {"vacation_comp": 1, "sick_pay": 1, "severance_pay": 0, "bonus": 0, user_kind: 0})
        after = frappe.get_all("Payroll Accrual Item", filters={"parent": accrual.name}, fields=["name", "earning_kind", "amount"], order_by="name")
        self.assertEqual(after, before)

    # ------------------------------------------------------------ AC4: the working year and the holidays

    def _balance(self, on_date, rows):
        def vacations(employee, kinds, first, last):
            return [frappe._dict(date_from=a, date_to=b) for kind, a, b in rows if kind in kinds]

        with mock.patch(f"{vb.__name__}.days_per_year", return_value=24), \
                mock.patch(f"{vb.__name__}._start", return_value=(date(2026, 1, 1), D(0))), \
                mock.patch(f"{vb.__name__}._hire_date", return_value=date(2026, 1, 1)), \
                mock.patch(f"{A}.employment_days", side_effect=_whole), \
                mock.patch(f"{vb.__name__}._vacations", side_effect=vacations), \
                mock.patch(f"{vb.__name__}.frappe.get_all", return_value=[]):
            return vb.balance(EMP, on_date)

    def test_unpaid_vacations_of_art_25_and_15_days_of_art_26_keep_the_working_year(self):
        rows = [("unpaid", date(2026, 3, 1), date(2026, 3, 20)),  # 20 days by agreement: 5 over 15
                ("unpaid_statutory", date(2026, 5, 1), date(2026, 5, 31)),  # ст. 25: counted whole
                ("childcare", date(2026, 9, 1), date(2026, 9, 10))]  # not counted
        result = self._balance(date(2026, 12, 31), rows)
        self.assertEqual(result["earned"], round(24 * (365 - 5 - 10) / 365, 2))  # 23.01
        self.assertEqual(result["earned"], 23.01)

    def test_the_15_days_are_of_each_working_year(self):
        rows = [("unpaid", date(2026, 12, 20), date(2026, 12, 31)), ("unpaid", date(2027, 1, 1), date(2027, 1, 12))]
        result = self._balance(date(2027, 12, 31), rows)
        self.assertEqual(result["earned"], 48.0)  # 12 + 12 days, each year within 15

    def _schedule(self):
        from beeone_app.payroll.doctype.work_schedule.work_schedule_form import typical_weekdays

        doc = frappe.get_doc({"doctype": "Work Schedule", "title": "T2829", "schedule_type": "five_day"})
        doc.set("weekdays", typical_weekdays("five_day"))
        return doc

    def test_fill_holidays_sets_nothing_under_the_martial_law(self):
        doc = self._schedule()
        result = doc.fill_holidays(2026)
        self.assertEqual((result["added"], len(doc.exceptions)), (0, 0))
        self.assertIn("2136-IX", result["message"])

    def test_fill_holidays_after_the_martial_law(self):
        ws = "beeone_app.payroll.doctype.work_schedule.work_schedule"
        doc = self._schedule()
        with mock.patch(f"{ws}._martial_law_periods", return_value=[(date(2022, 2, 24), date(2026, 6, 30))]):
            doc.fill_holidays(2026)
        holidays = sorted(str(r.exception_date) for r in doc.exceptions if not r.hours)
        # 15.07, 24.08, 01.10, 25.12 are after it; 28.06 and 31.05 (Trinity) are not
        self.assertEqual(holidays, ["2026-07-15", "2026-08-24", "2026-10-01", "2026-12-25"])
        shortened = sorted(str(r.exception_date) for r in doc.exceptions if r.hours)
        self.assertEqual(shortened, ["2026-07-14", "2026-09-30", "2026-12-24"])  # 23.08 is a Sunday
        self.assertTrue(all(r.hours == 7 for r in doc.exceptions if r.hours))

    # ------------------------------------------------------------ AC5: the accounts of a sick leave

    def test_the_employers_sick_days_and_their_ssc_go_to_949(self):
        from beeone_app.ledger.postings import payroll as postings
        from beeone_app.payroll.calc.ssc_distribution import distribute_ssc

        doc = frappe.get_doc({"doctype": "Payroll Accrual", "organization": ORG, "pay_period": "2026-03-01", "accruals": [
            {"employee": EMP, "earning_kind": "salary", "amount": 9000},
            {"employee": EMP, "earning_kind": "sick_pay", "amount": 1000},
            {"employee": EMP, "earning_kind": "sick_pay_fund", "amount": 2000},
        ]})
        with mock.patch("beeone_app.payroll.calc.ssc_distribution.employee_rates", return_value={"rate": D(22)}):
            rows = distribute_ssc(doc, EMP, D("2640"), D("12000"))
        # the ЄСВ of 12 000: 11 000 (salary and the fund's days) and 1 000 of the employer's days with its account
        self.assertEqual([(r.expense_account, r.amount) for r in rows], [(None, D("2420.00")), ("949", D("220.00"))])
        account, _subconto = postings._expense(doc, doc.accruals[1], "payroll")
        self.assertEqual(account, "949")
        self.assertEqual(postings._expense(doc, rows[1], "social_contributions")[0], "949")
        doc.accruals[1].expense_account = "93"  # the account of the row (1С «Способ отражения») wins
        self.assertEqual(postings._expense(doc, doc.accruals[1], "payroll")[0], "93")
        self.assertEqual((postings.FUND_ACCOUNT, postings.FUND_KINDS), ("377", ("sick_pay_fund", "maternity_pay")))
