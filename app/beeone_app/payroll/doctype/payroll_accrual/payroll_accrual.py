# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Payroll Accrual document (ZAR-047): structure and numbering only.

Calculations, checks and movements are added by ZAR-048…ZAR-071; the checks on posting are ZAR-068.
"""

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import (
    calc_payroll_accrual_totals,
    hr_department,
    month_end,
    month_start,
    working_employees,
)

DEFAULT_PREFIX = "НЗ"
REGISTER = "Payroll Register"
SETTLEMENTS = "Payroll Settlements"
INCOME_EXPENSE = "Income Expense"
WORK_IN_PROGRESS = "Work In Progress"
ROW_REQUIRED = (
    ("employee", "Співробітник"),
    ("earning_kind", "Вид нарахування"),
    ("department", "Підрозділ витрат"),
    ("business_line", "Напрям діяльності"),
    ("income_expense_item", "Стаття витрат"),
)
HEADER_REQUIRED = (("organization", "Організація"), ("pay_period", "Місяць нарахування"))
EDIT_RIGHT = "Змінювати нарахування"
DEDUCTION_RIGHT = "Змінювати утримання"
RIGHT_DEDUCTION_METHODS = ("pit", "military_levy")
FREE_AMOUNT_METHODS = ("manual", "fixed")
TOTALS = ("total_accrued", "total_withheld", "total_net", "total_ssc")
PERIOD_MESSAGE = "Дата документа в закритому періоді"
RECALC_MESSAGE = "Утримання/внески не відповідають розрахунку; виконайте „Розрахувати утримання“"


MOVEMENT_REGISTERS = [REGISTER, SETTLEMENTS, INCOME_EXPENSE, WORK_IN_PROGRESS, "Management Entry"]


def ensure_movement_registers():
    """ZAR-069…071: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Payroll Accrual")
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Payroll Accrual", wanted)


def on_doctype_update():
    ensure_movement_registers()


def _format_amount(value):
    """`# ###,##`: space-grouped thousands, comma as the decimal separator."""
    return f"{frappe.utils.flt(value, 2):,.2f}".replace(",", " ").replace(".", ",")


class PayrollAccrual(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self._check_header_required()
        self._check_payroll_enabled()
        self.pay_period = month_start(self.pay_period) if self.pay_period else self.pay_period
        self._check_pay_period()
        self._check_department()
        self._check_responsible()
        self._check_accrual_rows()
        self._warn_missing_tax_id()
        self._warn_department_mismatch()
        self._check_row_amounts()
        self._check_deduction_amounts()
        self._check_contribution_rows()
        # the totals are counted by the system (ZAR-064), never taken from the form
        if self.is_new():
            for fieldname in TOTALS:
                self.set(fieldname, 0)

    def before_submit(self):
        from beeone_app.payroll.writs import lock, validate_rows

        lock(self.organization)
        self._check_period_open()
        self._check_posting_date_not_before_period()
        self._check_has_accruals()
        self._check_tax_ids()
        self._check_social_benefit()
        # the deductions are calculated automatically before posting when the accruals changed (ZAR-065)
        if self.needs_recalc and not _history():
            from beeone_app.payroll.accrual_calc import recalc_deductions

            recalc_deductions(self)
        from beeone_app.payroll.writs import rebuild

        rebuild(self)
        calc_payroll_accrual_totals(self)
        validate_rows(self)
        if not _history():
            self._check_matches_calculation()
        self._check_net_pay()
        self._warn_duplicate_kinds()

    def before_cancel(self):
        from beeone_app.payroll.writ_payments import check_accrual_change
        from beeone_app.payroll.writs import lock

        lock(self.organization)
        check_accrual_change(self, cancel=True)
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import check_edit_allowed

        self._check_period_open()
        check_edit_allowed(self)

    def on_submit(self):
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import mark_orders_paid

        mark_orders_paid(self)

    def on_cancel(self):
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import release_orders

        release_orders(self)

    def on_update_after_submit(self):
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import mark_orders_paid, release_orders

        release_orders(self)
        mark_orders_paid(self)

    def repost(self):
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import check_edit_allowed

        self._check_period_open()
        check_edit_allowed(self)
        super().repost()

    def before_update_after_submit(self):
        """Editing a posted document in place (П17) is a repost with the recalculation of its own tables;
        the following documents of the month are not recalculated automatically."""
        from beeone_app.payroll.accrual_calc import following_documents, following_message, recalc_deductions
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_payouts import check_edit_allowed

        self._check_period_open()
        check_edit_allowed(self)
        from beeone_app.payroll.writs import lock

        lock(self.organization)
        recalc_deductions(self)
        from beeone_app.payroll.writ_payments import check_accrual_change

        check_accrual_change(self)
        if not self.flags.get("skip_following_notice"):
            names = following_documents(self)
            if names:
                frappe.msgprint(following_message(names), indicator="orange")

    def _check_header_required(self):
        for fieldname, label in HEADER_REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.ValidationError)

    def _check_payroll_enabled(self):
        from beeone_app.company.settings import is_enabled

        if not is_enabled("use_payroll"):
            frappe.throw(_("Зарплату вимкнено в налаштуваннях обліку"), frappe.ValidationError)

    def _check_posting_date_not_before_period(self):
        if self.posting_date and self.pay_period and frappe.utils.getdate(self.posting_date) < month_start(self.pay_period):
            frappe.throw(_("Дата документа раніше за розрахунковий місяць"), frappe.ValidationError)

    def _check_period_open(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_(PERIOD_MESSAGE), frappe.ValidationError)

    def _check_has_accruals(self):
        if not self.accruals:
            frappe.throw(_("Не заповнено список „Нарахування“"), frappe.ValidationError)

    def _accrual_employees(self):
        return list(dict.fromkeys(r.employee for r in self.accruals or [] if r.employee))

    def _check_tax_ids(self):
        for employee in self._accrual_employees():
            individual, title = frappe.db.get_value("Employee", employee, ["individual", "title"]) or (None, None)
            tax_id, refusal = frappe.db.get_value("Individual", individual, ["tax_id", "tax_id_refusal"]) or (None, 0)
            if not tax_id and not refusal:
                frappe.throw(
                    _("У співробітника „{0}“ не заповнено РНОКПП").format(title or employee), frappe.ValidationError
                )

    def _check_social_benefit(self):
        """The social benefit is applied only at the main place of work of the organization."""
        from beeone_app.payroll.calc.pit import psp_application
        from beeone_app.payroll.employee_history import state_on

        if not self.pay_period:
            return
        for employee in self._accrual_employees():
            individual, title = frappe.db.get_value("Employee", employee, ["individual", "title"]) or (None, None)
            if not psp_application(individual, self.pay_period):  # T-2830: the application of the month
                continue
            state = state_on(employee, month_end(self.pay_period))
            if not state or state.get("employment_type") != "main":
                frappe.throw(
                    _("Пільгу ПСП застосовано, але „{0}“ не має основного місця роботи").format(title or employee),
                    frappe.ValidationError,
                )

    def _check_matches_calculation(self):
        """«Утримання» and «Внески» equal what `recalc_deductions` gives for the same accruals."""
        from beeone_app.payroll.accrual_calc import recalc_deductions

        flt = frappe.utils.flt

        def amounts(doc, table):
            result = {}
            for row in doc.get(table) or []:
                key = (row.employee, row.earning_kind, row.get("writ_of_execution"))
                result[key] = flt(result.get(key, 0) + flt(row.amount), 2)
            return result

        expected = frappe.get_doc(self.as_dict())
        recalc_deductions(expected)
        if amounts(self, "deductions") == amounts(expected, "deductions") and amounts(self, "contributions") == amounts(
            expected, "contributions"
        ):
            return
        lines = [_(RECALC_MESSAGE)]
        current, planned = amounts(self, "contributions"), amounts(expected, "contributions")
        mismatched = dict.fromkeys(key[0] for key in {*current, *planned} if current.get(key, 0) != planned.get(key, 0))
        for employee in mismatched:
            title = frappe.db.get_value("Employee", employee, "title") or employee
            lines.append(_("Сума внесків співробітника „{0}“ не відповідає розрахунку").format(title))
        frappe.throw("<br>".join(lines), frappe.ValidationError)

    def _check_net_pay(self):
        flt = frappe.utils.flt
        lines = []
        for total in self.employee_totals or []:
            if flt(total.net_pay, 2) >= 0:
                continue
            title = frappe.db.get_value("Employee", total.employee, "title") or total.employee
            lines.append(_("Сума до виплати співробітника „{0}“ від'ємна").format(title))
            lines.append(
                _("Утримання „{0}“ перевищують нарахування ({1} > {2})").format(
                    title, _format_amount(total.withheld), _format_amount(total.accrued)
                )
            )
        if lines:
            frappe.throw("<br>".join(lines), frappe.ValidationError)

    def _warn_duplicate_kinds(self):
        """A kind (except «Вручну») accrued to the employee for the month in another posted document without a storno."""
        flt = frappe.utils.flt
        month = frappe.utils.getdate(self.pay_period).strftime("%m.%Y")
        warned = set()
        for row in self.accruals or []:
            key = (row.employee, row.earning_kind)
            if key in warned or flt(row.amount) <= 0:
                continue
            kind = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, ["calc_method", "title"], as_dict=True)
            if not kind or kind.calc_method == "manual":
                continue
            others = frappe.db.sql(
                """select item.parent, sum(item.amount) from `tabPayroll Accrual Item` item
                join `tabPayroll Accrual` doc on doc.name = item.parent
                where item.parenttype = %s and doc.docstatus = 1 and doc.name != %s and doc.organization = %s
                and doc.pay_period = %s and item.employee = %s and item.earning_kind = %s
                group by item.parent, doc.posting_date, doc.posting_time, doc.name order by doc.posting_date, doc.posting_time, doc.name""",
                (self.doctype, self.name, self.organization, self.pay_period, row.employee, row.earning_kind),
            )
            if sum(flt(amount) for _parent, amount in others) <= 0:
                continue  # a storno document cancels the earlier accrual
            first = next(parent for parent, amount in others if flt(amount) > 0)
            warned.add(key)
            title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
            frappe.msgprint(
                _("Співробітник „{0}“: вид „{1}“ уже нараховано за {2} документом {3}").format(
                    title, kind.title or row.earning_kind, month, first
                ),
                indicator="orange",
            )

    def _warn_missing_tax_id(self):
        """On save only a warning; posting stops on it (ZAR-068)."""
        for employee in dict.fromkeys(r.employee for r in self.accruals or [] if r.employee):
            individual, title = frappe.db.get_value("Employee", employee, ["individual", "title"]) or (None, None)
            tax_id, refusal = frappe.db.get_value("Individual", individual, ["tax_id", "tax_id_refusal"]) or (None, 0)
            if not tax_id and not refusal:
                frappe.msgprint(
                    _("У співробітника „{0}“ не заповнено РНОКПП").format(title or employee), indicator="orange"
                )

    def _warn_department_mismatch(self):
        if not self.department or not self.pay_period:
            return
        title = frappe.db.get_value("Business Unit", self.department, "title") or self.department
        for employee in dict.fromkeys(r.employee for r in self.accruals or [] if r.employee):
            if hr_department(employee, self.pay_period) != self.department:
                name = frappe.db.get_value("Employee", employee, "title") or employee
                frappe.msgprint(
                    _("Співробітник „{0}“ не належить підрозділу „{1}“ на кінець місяця").format(name, title),
                    indicator="orange",
                )

    def _check_pay_period(self):
        from beeone_app.company.settings import get_setting

        if not self.pay_period:
            return
        period = frappe.utils.getdate(self.pay_period)
        if not self.is_new():
            old = frappe.db.get_value(self.doctype, self.name, "pay_period")
            if old and frappe.utils.getdate(old) != period:
                frappe.throw(_("Місяць нарахування не можна змінювати після запису"), frappe.ValidationError)
            return
        today = frappe.utils.getdate(frappe.utils.nowdate())
        if period > frappe.utils.add_months(frappe.utils.get_first_day(today), 1):
            frappe.throw(_("Місяць нарахування не може бути пізніше наступного місяця"), frappe.ValidationError)
        start = get_setting("accounting_start_date")
        if start and period < frappe.utils.get_first_day(frappe.utils.getdate(start)):
            frappe.throw(_("Місяць нарахування раніше початку обліку"), frappe.ValidationError)
        locked = frappe.db.exists(
            "Period Lock",
            {
                "organization_type": "Organization",
                "organization": self.organization,
                "lock_date": [">=", frappe.utils.get_last_day(period)],
            },
        )
        if locked:
            frappe.throw(_("Місяць {0} закрито").format(period.strftime("%m.%Y")), frappe.ValidationError)

    def _check_department(self):
        if not self.department:
            return
        unit_type, title = frappe.db.get_value("Business Unit", self.department, ["unit_type", "title"])
        if unit_type != "department":
            frappe.throw(
                _("Структурна одиниця „{0}“ не є підрозділом").format(title or self.department),
                frappe.ValidationError,
            )

    def _check_responsible(self):
        if not self.responsible:
            return
        organization, dismissal = frappe.db.get_value(
            "Employee", self.responsible, ["organization", "dismissal_date"]
        )
        gone = dismissal and self.posting_date and frappe.utils.getdate(dismissal) < frappe.utils.getdate(self.posting_date)
        if organization != self.organization or gone:
            frappe.throw(
                _("Відповідальний має бути співробітником організації, діючим на дату документа"),
                frappe.ValidationError,
            )

    def _check_accrual_rows(self):
        """Checks of the table «Нарахування» (ZAR-049); the rows are named by their numbers."""
        if not self.accruals:
            return
        working = working_employees(self) if self.pay_period else None
        month = frappe.utils.getdate(self.pay_period).strftime("%m.%Y") if self.pay_period else ""
        for row in self.accruals:
            n = row.idx
            for fieldname, label in ROW_REQUIRED:
                if not row.get(fieldname):
                    frappe.throw(_("Не заповнено поле „{0}“ (рядок {1})").format(_(label), n), frappe.ValidationError)
            if working is not None and row.employee not in working:
                title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
                frappe.throw(
                    _("Співробітник „{0}“ (рядок {1}) не працював у {2}").format(title, n, month),
                    frappe.ValidationError,
                )
            earning_class = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "earning_class")
            if earning_class and earning_class != "accrual":
                title = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "title") or row.earning_kind
                frappe.throw(_("Вид „{0}“ (рядок {1}) не є нарахуванням").format(title, n), frappe.ValidationError)
            unit_type, title = frappe.db.get_value("Business Unit", row.department, ["unit_type", "title"]) or (None, None)
            if unit_type and unit_type != "department":
                frappe.throw(
                    _("Структурна одиниця „{0}“ не є підрозділом (рядок {1})").format(title or row.department, n),
                    frappe.ValidationError,
                )
            self._check_production_order(row)
            item_kind, title = frappe.db.get_value("Income Expense Item", row.income_expense_item, ["item_kind", "title"]) or (None, None)
            if item_kind and item_kind != "expense":
                frappe.throw(
                    _("Стаття „{0}“ (рядок {1}) не є статтею витрат").format(title or row.income_expense_item, n),
                    frappe.ValidationError,
                )

    def _check_production_order(self, row):
        """ZAR-066: the production order of the row belongs to the organization and is «Планується»/«У виробництві»/«Виконано»."""
        order = row.get("production_order")
        if not order:
            return
        data = frappe.db.get_value("Production Order", order, ["organization", "state"], as_dict=True)
        if not data or data.organization != self.organization or data.state not in ("planned", "in_progress", "completed"):
            title = frappe.db.get_value("Production Order", order, "name") or order
            frappe.throw(
                _("Замовлення на виробництво „{0}“ недоступне (рядок {1})").format(title, row.idx),
                frappe.ValidationError,
            )

    def _check_row_amounts(self):
        """Signs and rights of qty, rate and amount of the table «Нарахування» (ZAR-050)."""
        from beeone_app.payroll.calc.min_wage import is_auto_storno

        flt = frappe.utils.flt
        can_edit = EDIT_RIGHT in frappe.get_roles()
        old = {}
        if not self.is_new():
            old = {
                r.name: flt(r.amount)
                for r in frappe.get_all(
                    "Payroll Accrual Item", filters={"parent": self.name, "parenttype": self.doctype}, fields=["name", "amount"]
                )
            }
        for row in self.accruals or []:
            n = row.idx
            if flt(row.qty) < 0:
                frappe.throw(_("Кількість не може бути від'ємною (рядок {0})").format(n), frappe.ValidationError)
            if flt(row.rate) < 0:
                frappe.throw(_("Ставка не може бути від'ємною"), frappe.ValidationError)
            amount = flt(row.amount, 2)
            if not amount:
                frappe.throw(_("Нульова сума в рядку {0}").format(n), frappe.ValidationError)
            if amount < 0 and not can_edit and not is_auto_storno(self, row):
                frappe.throw(_("Від'ємна сума в рядку {0}").format(n), frappe.ValidationError)
            if row.name in old and flt(old[row.name], 2) != amount:
                method = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "calc_method")
                if method not in FREE_AMOUNT_METHODS and not can_edit:
                    frappe.throw(
                        _("Змінювати суму в рядку {0} може лише користувач з правом „{1}“").format(n, _(EDIT_RIGHT)),
                        frappe.PermissionError,
                    )
                row.is_manual = 1

    def _check_deduction_amounts(self):
        """Checks of the table «Утримання» (ZAR-062); the rows are named by their numbers."""
        if not self.deductions:
            return
        flt = frappe.utils.flt
        employees = {r.employee: None for r in self.accruals or [] if r.employee}
        old = {}
        if not self.is_new():
            old = {
                r.name: flt(r.amount, 2)
                for r in frappe.get_all(
                    "Payroll Accrual Deduction",
                    filters={"parent": self.name, "parenttype": self.doctype},
                    fields=["name", "amount"],
                )
            }
        can_edit = DEDUCTION_RIGHT in frappe.get_roles()
        seen = set()
        for row in self.deductions:
            n = row.idx
            employee_title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
            if row.employee not in employees:
                frappe.throw(
                    _("Співробітника „{0}“ немає в нарахуваннях (рядок {1})").format(employee_title, n),
                    frappe.ValidationError,
                )
            kind = frappe.db.get_value(
                "Earning Deduction Kind", row.earning_kind, ["earning_class", "title", "calc_method"], as_dict=True
            )
            kind_title = (kind and kind.title) or row.earning_kind
            if kind and kind.earning_class != "deduction":
                frappe.throw(_("Вид „{0}“ не є утриманням").format(kind_title), frappe.ValidationError)
            if (row.employee, row.earning_kind, row.get("writ_of_execution")) in seen:
                frappe.throw(
                    _("Утримання „{0}“ співробітника „{1}“ повторюється (рядок {2})").format(
                        kind_title, employee_title, n
                    ),
                    frappe.ValidationError,
                )
            seen.add((row.employee, row.earning_kind, row.get("writ_of_execution")))
            # T-2830 (F-403): a negative base is the storno of a recalculation down, only with a negative amount
            storno = flt(row.base_amount) < 0 and flt(row.amount) < 0
            if (flt(row.base_amount) < 0 and not storno) or not 0 <= flt(row.rate_percent) <= 100:
                frappe.throw(_("База/ставка поза діапазоном (рядок {0})").format(n), frappe.ValidationError)
            if (
                kind
                and kind.calc_method in RIGHT_DEDUCTION_METHODS
                and row.name in old
                and old[row.name] != flt(row.amount, 2)
                and not can_edit
            ):
                frappe.throw(
                    _("Змінювати суму утримання в рядку {0} може лише користувач з правом „{1}“").format(
                        n, _(DEDUCTION_RIGHT)
                    ),
                    frappe.PermissionError,
                )

    def _check_contribution_rows(self):
        """Checks of the table «Внески» (ZAR-063); the rows are named by their numbers."""
        if not self.contributions:
            return
        flt = frappe.utils.flt
        pairs = {
            (r.employee, r.department, r.business_line, r.income_expense_item, r.get("production_order") or None)
            for r in self.accruals or []
        }
        old = {}
        if not self.is_new():
            old = {
                r.name: (flt(r.base_amount, 2), flt(r.rate_percent, 4), flt(r.amount, 2))
                for r in frappe.get_all(
                    "Payroll Accrual Contribution",
                    filters={"parent": self.name, "parenttype": self.doctype},
                    fields=["name", "base_amount", "rate_percent", "amount"],
                )
            }
        can_edit = DEDUCTION_RIGHT in frappe.get_roles()
        employees = {key[0] for key in pairs}
        for row in self.contributions:
            n = row.idx
            if row.employee not in employees:
                frappe.throw(_("Співробітника (рядок {0}) немає серед нарахувань").format(n), frappe.ValidationError)
            kind = frappe.db.get_value(
                "Earning Deduction Kind", row.earning_kind, ["earning_class", "title"], as_dict=True
            )
            if kind and kind.earning_class != "employer_contribution":
                frappe.throw(
                    _("Вид „{0}“ не є внеском роботодавця").format(kind.title or row.earning_kind),
                    frappe.ValidationError,
                )
            if flt(row.base_amount) < 0 or not 0 <= flt(row.rate_percent) <= 100:
                frappe.throw(_("База/ставка поза діапазоном (рядок {0})").format(n), frappe.ValidationError)
            key = (row.employee, row.department, row.business_line, row.income_expense_item, row.get("production_order") or None)
            if key not in pairs:
                frappe.throw(
                    _("Аналітика внеску (рядок {0}) відсутня серед нарахувань").format(n), frappe.ValidationError
                )
            current = (flt(row.base_amount, 2), flt(row.rate_percent, 4), flt(row.amount, 2))
            if row.name in old and old[row.name] != current and not can_edit:
                frappe.throw(
                    _("Змінювати внесок у рядку {0} може лише користувач з правом „{1}“").format(
                        n, _(DEDUCTION_RIGHT)
                    ),
                    frappe.PermissionError,
                )

    def make_movements(self):
        """ZAR-070: the debt to each employee grows by `net_pay` for the accrual month; the employer SSC is not included."""
        flt = frappe.utils.flt
        pay_period = month_start(self.pay_period)
        rows = [
            {
                "organization": self.organization,
                "employee": total.employee,
                "pay_period": pay_period,
                "amount": flt(total.net_pay, 2),
                "direction": "receipt",
            }
            for total in self.employee_totals or []
            if flt(total.net_pay, 2) != 0
        ]
        expenses, wip = self._cost_movements()
        result = {REGISTER: self._register_movements(), SETTLEMENTS: rows, INCOME_EXPENSE: expenses, WORK_IN_PROGRESS: wip}
        # УП-НЗ-1…3: the amounts are those of «Нарахування і утримання»
        from beeone_app.finance.management_postings import payroll_accrual_entries

        result["Management Entry"] = payroll_accrual_entries(self, result)
        return result

    def _register_movements(self):
        """ZAR-069: a receipt (turnover) of «Нарахування і утримання» for every non-zero row of the three tables.
        Storno rows keep their negative sign; deductions take the unit of the employee at the month end from HR data
        and the default business line, without a production order."""
        flt = frappe.utils.flt
        pay_period = month_start(self.pay_period)
        default_line = None
        rows = []
        for table, kind in (
            ("accruals", "accrued"),
            ("deductions", "withheld"),
            ("contributions", "employer_contribution"),
        ):
            for row in self.get(table) or []:
                amount = flt(row.amount, 2)
                if amount == 0:
                    continue
                if kind == "withheld":
                    if default_line is None:
                        from beeone_app.company.settings import get_setting

                        default_line = get_setting("default_business_line") or ""
                    department = hr_department(row.employee, self.pay_period)
                    business_line, production_order = default_line or None, None
                else:
                    department = row.department
                    business_line, production_order = row.business_line, row.get("production_order") or None
                rows.append(
                    {
                        "organization": self.organization,
                        "employee": row.employee,
                        "pay_period": pay_period,
                        "record_kind": kind,
                        "earning_kind": row.earning_kind,
                        "department": department,
                        "business_line": business_line,
                        "production_order": production_order,
                        "amount": amount,
                        "base_amount": flt(row.get("base_amount"), 2) if kind != "accrued" else 0,
                        "qty": flt(row.get("qty"), 3) if kind == "accrued" else 0,
                        "direction": "receipt",
                    }
                )
        return rows

    def _cost_movements(self):
        """ZAR-071: accrual and contribution rows without a production order are expenses; with one, work in progress.
        Deductions are not costs. A negative amount (storno) is written as is. The Tax Book is not written at accrual:
        the expense is recognised at payment (PKU 177.4) by the payment documents."""
        flt = frappe.utils.flt
        expenses, wip = [], []
        for table, cost_element in (("accruals", "labour"), ("contributions", "ssc")):
            for row in self.get(table) or []:
                amount = flt(row.amount, 2)
                if amount == 0:
                    continue
                if row.production_order:
                    wip.append(
                        {
                            "organization": self.organization,
                            "department": row.department,
                            "production_order": row.production_order,
                            "cost_element": cost_element,
                            "amount": amount,
                            "direction": "receipt",
                        }
                    )
                else:
                    expenses.append(
                        {
                            "organization": self.organization,
                            "department": row.department,
                            "business_line": row.business_line,
                            "income_expense_item": row.income_expense_item,
                            "income": 0,
                            "expense": amount,
                            "direction": "expense",
                        }
                    )
        return expenses, wip


def _history():
    """The accruals of the 1С history (migration beeone_app.migration.utp.payroll): PIT, military levy and SSC were
    calculated by 1С (the tax on vacation pay in the month-end document, the rates of 2025), so they are taken as they
    are and not compared with the calculation of BeeOne."""
    return bool(frappe.flags.get("in_migration_utp"))


def check_consistency(document):
    """Control ratio of the report «Перевірка регістрів» (ZAR-070): Σ accrued − Σ withheld of the document by employee
    equals the receipt of «Розрахунки з персоналом» by the same document and month. Returns the list of mismatches
    as dicts {employee, pay_period, expected, actual}; an empty list means consistent."""
    flt = frappe.utils.flt
    doc = frappe.get_doc("Payroll Accrual", document) if isinstance(document, str) else document
    expected = {}
    for table, sign in (("accruals", 1), ("deductions", -1)):
        for row in doc.get(table) or []:
            if row.get("employee"):
                expected[row.employee] = expected.get(row.employee, 0) + sign * flt(row.get("amount"))
    pay_period = month_start(doc.pay_period)
    actual = {}
    for employee, period, amount in frappe.db.sql(
        """select employee, pay_period, amount from `tabPayroll Settlements`
        where registrar_type = %s and registrar = %s and direction = 'receipt'""",
        (doc.doctype, doc.name),
    ):
        key = (employee, frappe.utils.getdate(period))
        actual[key] = flt(actual.get(key, 0) + flt(amount), 2)
    mismatches = []
    for employee in dict.fromkeys([*expected, *(key[0] for key in actual)]):
        want = flt(expected.get(employee, 0), 2)
        for period in dict.fromkeys([pay_period, *(key[1] for key in actual if key[0] == employee)]):
            have = flt(actual.get((employee, period), 0), 2)
            target = want if period == pay_period else 0
            if have != target:
                mismatches.append({"employee": employee, "pay_period": period, "expected": target, "actual": have})
    return mismatches


@frappe.whitelist()
def make_accrual_from_timesheet(name):
    """A draft accrual on the basis of a posted timesheet (ZAR-073): organization, department, month; the date is the end
    of the month. The tables stay empty (command «Заповнити»); the timesheet is only read."""
    timesheet = frappe.db.get_value(
        "Timesheet", name, ["docstatus", "organization", "department", "period_month"], as_dict=True
    )
    if not timesheet:
        frappe.throw(_("Табель „{0}“ не знайдено").format(name), frappe.DoesNotExistError)
    if timesheet.docstatus != 1:
        frappe.throw(_("Табель не проведено"), frappe.ValidationError)
    doc = frappe.new_doc("Payroll Accrual")
    doc.owner = frappe.session.user
    doc.organization = timesheet.organization
    doc.department = timesheet.department
    doc.pay_period = month_start(timesheet.period_month)
    doc.posting_date = month_end(doc.pay_period)
    doc.posting_time = frappe.utils.nowtime()
    return doc
