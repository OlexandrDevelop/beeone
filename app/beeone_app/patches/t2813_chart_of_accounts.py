# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2813 (аудит 2026-12-11): the chart of accounts by the current Instruction № 291 on existing sites.
Source of truth: docs/бухоблік/план-рахунків.md, docs/бухоблік/рахунки-обліку.md, docs/бухоблік/податки-і-збори.md.

- creates the missing accounts 285, 286, 374, 42/421…425, 48, 61/611/612, 652, 682, 683, 713, 717, 718, 946
  (the class installers skip an existing code);
- renames 742 and 972 and corrects the descriptions of 283 and 981 — only while the name / description is still the
  old predefined one (a user's own name stays); the entries keep their account (the code does not change);
- 1122 / 1322 «(кількісно)»: quantity accounting by item and warehouse — only on an account without entries (the
  platform forbids to change the flag and the subconto of an account with entries);
- «Рахунки обліку» rows are not touched: the built-in accounts of the predefined items (charity aid 746, written-off
  payables 717, …) apply through `default_account` when the register has no row; install_default_mappings never ran on
  a site, so every existing row is the user's own;
- ПДФО gets the budget code 11010100 when it has none.

Every step checks the current value first, so a repeated run changes nothing.
"""

import frappe

RENAMES = {
    # code: (old name, new name, old description, new description)
    "742": ("Дохід від реалізації необоротних активів", "Дохід від відновлення корисності активів",
            "Облік доходу від реалізації необоротних активів", "Облік доходу від відновлення корисності активів"),
    "972": ("Собівартість реалізованих необоротних активів", "Втрати від зменшення корисності активів",
            "Облік собівартості реалізованих необоротних активів", "Облік втрат від зменшення корисності активів"),
}
DESCRIPTIONS = {
    # code: (old description, new description)
    "283": ("Облік товарів, прийнятих на комісію",
            "Облік товарів, переданих на комісію (товари, прийняті на комісію, — забалансовий 024)"),
    "981": ("Облік витрат з податку на прибуток від звичайної діяльності",
            "Облік витрат з податку на прибуток (субрахунок підприємства, як у плані рахунків 1С)"),
}
PIT_BUDGET_CODE = "11010100"


def execute():
    if not frappe.db.exists("DocType", "Ledger Account") or not frappe.db.exists("Ledger Account", "641"):
        return
    from beeone_app.ledger.install import install_accounts_class56

    install_accounts_class56()
    rename_accounts()
    quantity_subaccounts()
    pit_budget_code()


def rename_accounts():
    for code, (old_name, new_name, old_description, new_description) in RENAMES.items():
        row = frappe.db.get_value("Ledger Account", code, ["account_name", "description"], as_dict=True)
        if not row:
            continue
        if row.account_name == old_name:
            frappe.db.set_value("Ledger Account", code, {"account_name": new_name, "display_title": f"{code} {new_name}"},
                update_modified=False)
        if row.description == old_description:
            frappe.db.set_value("Ledger Account", code, "description", new_description, update_modified=False)
    for code, (old_description, new_description) in DESCRIPTIONS.items():
        if frappe.db.get_value("Ledger Account", code, "description") == old_description:
            frappe.db.set_value("Ledger Account", code, "description", new_description, update_modified=False)


def quantity_subaccounts():
    from beeone_app.ledger.chart import has_entries
    from beeone_app.ledger.data.accounts_subaccounts import QUANTITY_SUBACCOUNTS

    for code, kinds in QUANTITY_SUBACCOUNTS.items():
        if not frappe.db.exists("Ledger Account", code):
            continue
        doc = frappe.get_doc("Ledger Account", code)
        current = [r.subconto_kind for r in doc.subconto]
        if doc.quantity_accounting and current == kinds:
            continue
        if has_entries(code):
            print(f"T-2813: account {code} has entries; quantity accounting is left as is (move the entries first)")
            continue
        doc.quantity_accounting = 1
        doc.set("subconto", [{"subconto_kind": k, "turnover_only": 0} for k in kinds])
        # a predefined account: the flags and the subconto are locked for the user, not for the install
        doc.flags.ignore_validate = True
        doc.flags.ignore_links = True
        doc.save(ignore_permissions=True)


def pit_budget_code():
    if frappe.db.exists("Tax Kind", "pit") and not frappe.db.get_value("Tax Kind", "pit", "budget_code"):
        frappe.db.set_value("Tax Kind", "pit", "budget_code", PIT_BUDGET_CODE, update_modified=False)
