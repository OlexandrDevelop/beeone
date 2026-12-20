# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2813 (аудит 2026-12-11): the chart of accounts by the current Instruction № 291.

Source: docs/бухоблік/план-рахунків.md (Предвизначені рахунки, Відкриті питання T-2813), docs/бухоблік/рахунки-обліку.md
(вбудовані рахунки предвизначених статей), docs/бухоблік/податки-і-збори.md (коди бюджетної класифікації),
docs/бухоблік/звіт-ф2-фінансові-результати.md (2120, 2180).
"""

import re

import frappe

from beeone_app.ledger.closing.step_k4 import OPERATING, target_of
from beeone_app.ledger.data.default_accounts import default_account, default_element
from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
from beeone_app.ledger.data.tax_kinds import budget_code
from beeone_app.ledger.install import install_accounts_class56, install_subconto_kinds, install_tax_kinds
from beeone_app.ledger.resolver import account_for
from beeone_app.patches import t2813_chart_of_accounts as patch
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry

CP, CT, FA, IEI = "counterparty", "contract", "fixed_asset", "income_expense_item"
# code: (name, kind, group, currency, subconto, parent)
NEW_ACCOUNTS = {
    "285": ("Торгова націнка", "passive", 0, 0, ["warehouse"], "28"),
    "286": ("Необоротні активи та групи вибуття, утримувані для продажу", "active", 0, 0, [FA], "28"),
    "374": ("Розрахунки за претензіями", "active", 0, 0, [CP, CT], "37"),
    "42": ("Додатковий капітал", "passive", 1, 0, [], None),
    "421": ("Емісійний дохід", "passive", 0, 0, [], "42"),
    "422": ("Інший вкладений капітал", "passive", 0, 0, [], "42"),
    "423": ("Накопичені курсові різниці", "passive", 0, 0, [], "42"),
    "424": ("Безоплатно одержані необоротні активи", "passive", 0, 0, [FA], "42"),
    "425": ("Інший додатковий капітал", "passive", 0, 0, [], "42"),
    "48": ("Цільове фінансування і цільові надходження", "passive", 0, 0, [CP, IEI], None),
    "61": ("Поточна заборгованість за довгостроковими зобов'язаннями", "passive", 1, 0, [], None),
    "611": ("Поточна заборгованість за довгостроковими зобов'язаннями в національній валюті", "passive", 0, 0, [CP, CT], "61"),
    "612": ("Поточна заборгованість за довгостроковими зобов'язаннями в іноземній валюті", "passive", 0, 1, [CP, CT], "61"),
    "652": ("За соціальним страхуванням", "passive", 0, 0, [CP, CT], "65"),
    "682": ("Внутрішні розрахунки", "active_passive", 0, 0, [CP, CT], "68"),
    "683": ("Внутрішньогосподарські розрахунки", "active_passive", 0, 0, ["department"], "68"),
    "713": ("Дохід від операційної оренди активів", "passive", 0, 0, [CP], "71"),
    "717": ("Дохід від списання кредиторської заборгованості", "passive", 0, 0, [CP], "71"),
    "718": ("Дохід від безоплатно одержаних оборотних активів", "passive", 0, 0, [IEI], "71"),
    "946": ("Втрати від знецінення запасів", "active", 0, 0, ["item_category"], "94"),
}
OLD_742 = ("Дохід від реалізації необоротних активів", "Облік доходу від реалізації необоротних активів")


def _kinds(code):
    return frappe.get_all("Ledger Account Subconto", {"parent": code}, pluck="subconto_kind", order_by="idx")


def _item(predefined_id):
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id}, "name")


def _drop(*codes):
    """An old site: the account was not in the chart yet."""
    for code in codes:
        frappe.db.delete("Ledger Account Subconto", {"parent": code})
        frappe.db.delete("Ledger Account", code)


class TestT2813ChartOfAccounts(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        install_subconto_kinds()
        install_accounts_class56()
        install_tax_kinds()
        frappe.local.account_cache = {}

    def test_new_accounts(self):
        for code, (name, kind, group, currency, subconto, parent) in NEW_ACCOUNTS.items():
            row = frappe.db.get_value("Ledger Account", code, ["account_name", "account_kind", "is_group",
                "currency_accounting", "quantity_accounting", "off_balance", "parent_account", "is_predefined"], as_dict=True)
            self.assertTrue(row, code)
            self.assertEqual(row.account_name, name, code)
            self.assertEqual(row.account_kind, kind, code)
            self.assertEqual(int(row.is_group), group, code)
            self.assertEqual(int(row.currency_accounting), currency, code)
            self.assertEqual((int(row.quantity_accounting), int(row.off_balance), int(row.is_predefined)), (0, 0, 1), code)
            self.assertEqual(row.parent_account or None, parent, code)
            self.assertEqual(_kinds(code), subconto, code)

    def test_names_by_the_current_instruction(self):
        self.assertEqual(frappe.db.get_value("Ledger Account", "742", "account_name"), "Дохід від відновлення корисності активів")
        self.assertEqual(frappe.db.get_value("Ledger Account", "972", "account_name"), "Втрати від зменшення корисності активів")
        self.assertIn("переданих на комісію", frappe.db.get_value("Ledger Account", "283", "description"))
        # 981 stays (docs: Відкриті питання, T-2813)
        self.assertEqual(frappe.db.get_value("Ledger Account", "981", "parent_account"), "98")

    def test_vat_accounts_kind_by_the_instruction(self):
        """643 active (Дт 643 Кт 641 on an advance received), 644 passive (Дт 641 Кт 644 on an advance paid)."""
        kinds = {code: frappe.db.get_value("Ledger Account", code, "account_kind")
                 for code in ("643", "644", "6431", "6432", "6441", "6442")}
        self.assertEqual(kinds, {"643": "active", "644": "passive", "6431": "active", "6432": "passive",
                                 "6441": "passive", "6442": "active"})

    def test_quantity_subaccounts(self):
        for code in ("1122", "1322"):
            self.assertEqual(int(frappe.db.get_value("Ledger Account", code, "quantity_accounting")), 1, code)
            self.assertEqual(_kinds(code), ["item", "warehouse"], code)
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "1121", "quantity_accounting")), 0)
        self.assertEqual(_kinds("1121"), ["fixed_asset"])

    def test_closing_and_f2_read_the_new_accounts(self):
        for code in ("713", "717", "718", "946"):
            self.assertEqual(target_of(code), OPERATING, code)
        formulas = {line[0]: line[2] for line in F2_SECTION1_LINES}
        # T-3038: the lines take the group roots (71, 94) as К4 closes by prefix
        roots_2120 = re.findall(r"ЧК\((\d+)\)", formulas["2120"])
        for code in ("713", "717", "718"):
            self.assertTrue(any(code.startswith(root) for root in roots_2120), code)
        self.assertTrue(any("946".startswith(root) for root in re.findall(r"ЧД\((\d+)\)", formulas["2180"])))

    def test_default_accounts(self):
        self.assertEqual(default_account("income_expense", item=_item("charity_aid")), "746")
        self.assertEqual(default_account("income_expense", item=_item("payable_write_off_income")), "717")
        self.assertEqual(default_account("income_expense", item=_item("other_income")), "719")
        for predefined_id, element in (("payroll", "labour"), ("social_contributions", "social"),
                                       ("depreciation", "depreciation"), ("materials", "materials")):
            self.assertEqual(default_account("income_expense", item=_item(predefined_id)), "92", predefined_id)
            self.assertEqual(default_element("income_expense", _item(predefined_id)), element, predefined_id)
        self.assertEqual(default_account("payroll_expense"), "92")
        self.assertEqual(default_account("income_expense", item="income"), "719")
        self.assertEqual(default_account("income_expense", item="expense"), "92")
        self.assertEqual(default_element("income_expense", "expense"), "other")

    def test_resolver_without_a_row(self):
        org = make_organization().name
        for predefined_id, account in (("charity_aid", "746"), ("payable_write_off_income", "717"), ("payroll", "92")):
            item = _item(predefined_id)
            frappe.db.delete("Ledger Account Mapping", {"account_purpose": "income_expense", "object": item})
            self.assertEqual(account_for("income_expense", org, obj=item).account, account, predefined_id)
        self.assertEqual(account_for("income_expense", org, obj=_item("payroll")).expense_element, "labour")

    def test_single_tax_budget_code_by_organization_kind(self):
        legal = make_organization(legal_entity_kind="legal_entity").name
        fop = make_organization(legal_entity_kind="individual_entrepreneur").name
        self.assertEqual(budget_code("single_tax", legal), "18050300")
        self.assertEqual(budget_code("single_tax", fop), "18050400")
        self.assertEqual(budget_code("single_tax"), "18050400")
        self.assertEqual(budget_code("pit", legal), "11010100")
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "budget_code"), "11010100")
        # a code entered by hand is kept for every organization
        frappe.db.set_value("Tax Kind", "single_tax", "budget_code", "18050500")
        self.assertEqual(budget_code("single_tax", legal), "18050500")

    def test_patch_on_a_populated_site(self):
        """An old site: the accounts are missing, 742 has the old name and entries, 972 was renamed by the user,
        1122 is not quantitative, 1322 is not quantitative and has entries, ПДФО has no budget code."""
        org = make_organization().name
        _drop("611", "612", "61", "717", "946")
        frappe.db.set_value("Ledger Account", "742", {"account_name": OLD_742[0], "description": OLD_742[1]})
        frappe.db.set_value("Ledger Account", "972", "account_name", "Моя назва 972")
        for code in ("1122", "1322"):
            frappe.db.set_value("Ledger Account", code, "quantity_accounting", 0)
            frappe.db.delete("Ledger Account Subconto", {"parent": code})
        frappe.db.set_value("Tax Kind", "pit", "budget_code", "")
        make_ledger_entry(account_dr="361", account_cr="742", amount=500, organization=org)
        make_ledger_entry(account_dr="1322", account_cr="000", amount=70, organization=org)
        entries_742 = frappe.db.count("Ledger Entry", {"account_cr": "742"})

        patch.execute()
        patch.execute()  # idempotent

        for code in ("61", "611", "612", "717", "946"):
            self.assertTrue(frappe.db.exists("Ledger Account", code), code)
            self.assertEqual(frappe.db.count("Ledger Account", {"name": code}), 1, code)
        self.assertEqual(frappe.db.get_value("Ledger Account", "612", "parent_account"), "61")
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "61", "is_group")), 1)
        self.assertEqual(frappe.db.get_value("Ledger Account", "742", "account_name"), "Дохід від відновлення корисності активів")
        self.assertEqual(frappe.db.get_value("Ledger Account", "742", "display_title"), "742 Дохід від відновлення корисності активів")
        self.assertEqual(frappe.db.count("Ledger Entry", {"account_cr": "742"}), entries_742)
        self.assertEqual(frappe.db.get_value("Ledger Account", "972", "account_name"), "Моя назва 972")
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "1122", "quantity_accounting")), 1)
        self.assertEqual(_kinds("1122"), ["item", "warehouse"])
        # an account with entries keeps its flags (the platform forbids the change)
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "1322", "quantity_accounting")), 0)
        self.assertEqual(frappe.db.count("Ledger Entry", {"account_dr": "1322"}), 1)
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "budget_code"), "11010100")

    def test_patch_keeps_a_users_pit_code(self):
        frappe.db.set_value("Tax Kind", "pit", "budget_code", "11010400")
        patch.execute()
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "budget_code"), "11010400")
