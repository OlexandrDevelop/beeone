# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Налаштування» of the mode «ФОП» on one simple page instead of the forms of the organization, the accounting policy and
the reporting settings: my data, the group of the single tax, the tax office and the КЕП, the accounts, the mode."""

import frappe
from frappe import _
from frappe.utils import add_months, getdate, nowdate

from beeone_app.company import fop_mode
from beeone_app.company.policy import policy_on_date

GROUPS = {"simplified_1": "1 група", "simplified_2": "2 група", "simplified_3": "3 група"}
PROFILE = ("proprietor_name", "rnokpp", "legal_address", "phone", "email")


def _org():
    org = fop_mode._organization()
    if not org:
        frappe.throw(_("Не вказано організацію ФОП"))
    frappe.has_permission("Organization", "write", doc=org, throw=True)
    return org


def _accounts(org):
    main = frappe.db.get_value("Organization", org, "main_bank_account")
    rows = frappe.get_all("Bank Account", filters={"owner_type": "organization", "owner": org, "deletion_mark": 0, "is_closed": 0},
                          fields=["name", "iban", "currency", "bank"], order_by="creation asc")
    banks = dict(frappe.get_all("Bank", filters={"name": ["in", [r.bank for r in rows if r.bank] or [""]]},
                                fields=["name", "title"], as_list=True))
    return [{"name": r.name, "iban": r.iban, "currency": r.currency, "bank": banks.get(r.bank) or "", "main": int(r.name == main)}
            for r in rows]


@frappe.whitelist()
def get_settings() -> dict:
    from beeone_app.tax_reporting import fop_declaration

    org = _org()
    doc = frappe.get_doc("Organization", org)
    policy = policy_on_date(org, nowdate()) or {}
    setting = frappe.db.get_value("Reporting Setting", {"organization": org, "disabled": 0},
                                  ["tax_office_code", "tax_office_name"], as_dict=True) or {}
    return {
        "organization": org,
        "profile": {f: doc.get(f) or "" for f in PROFILE},
        "tax": {"group": policy.get("tax_system"), "group_label": GROUPS.get(policy.get("tax_system"), ""),
                "rate": policy.get("single_tax_rate"), "since": str(policy.get("valid_from") or ""), "groups": GROUPS},
        "office": {"code": setting.get("tax_office_code") or "", "name": setting.get("tax_office_name") or ""},
        "key": fop_declaration.key_status(org),
        "accounts": _accounts(org),
        "simple_only": int(fop_mode.simple_only()),
        "demo_locked": int(fop_mode.demo_showcase()),
    }


@frappe.whitelist()
def save_profile(values) -> dict:
    from beeone_app.core.localization import validate_rnokpp

    org = _org()
    values = frappe.parse_json(values) or {}
    doc = frappe.get_doc("Organization", org)
    code = "".join(str(values.get("rnokpp") or "").split())
    if code:
        if len(code) != 10:
            frappe.throw(_("РНОКПП має містити 10 цифр"))
        validate_rnokpp(code)
    for field in PROFILE:
        if field in values:
            doc.set(field, (code if field == "rnokpp" else (values.get(field) or "").strip()) or None)
    doc.save()
    return {"ok": 1}


@frappe.whitelist()
def save_office(code=None, name=None) -> dict:
    """The tax office of the declarations (4 digits and the name): stored in the reporting setting, made when missing."""
    from beeone_app.tax_reporting import fop_declaration

    org = _org()
    code, name = (code or "").strip(), (name or "").strip()
    if not (code.isdigit() and len(code) == 4) or not name:
        frappe.throw(_("Вкажіть код (4 цифри) і назву вашої податкової"))
    setting = fop_declaration._setting(org, (code, name))
    setting.flags.ignore_permissions = True
    setting.tax_office_code, setting.tax_office_name = code, name
    setting.save()
    return {"ok": 1}


@frappe.whitelist()
def change_group(group, valid_from=None) -> dict:
    """A new accounting policy from the first day of a month (by default the next quarter) with the other group."""
    org = _org()
    if group not in GROUPS:
        frappe.throw(_("Оберіть групу 1–3"))
    today = getdate(nowdate())
    start = getdate(valid_from) if valid_from else add_months(today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1), 3)
    current = policy_on_date(org, start) or {}
    doc = frappe.copy_doc(frappe.get_doc("Accounting Policy", current["name"])) if current.get("name") else frappe.new_doc("Accounting Policy")
    doc.update({"organization": org, "valid_from": start.replace(day=1), "tax_system": group, "vat_payer": 0, "single_tax_rate": None})
    doc.insert()
    return {"ok": 1, "valid_from": str(doc.valid_from)}


@frappe.whitelist()
def add_account(iban, currency="UAH", main=0) -> dict:
    from beeone_app.company.first_run import _bank
    from beeone_app.core.localization import validate_iban

    org = _org()
    iban = "".join(str(iban or "").split()).upper()
    validate_iban(iban)
    if frappe.db.exists("Bank Account", {"owner_type": "organization", "owner": org, "iban": iban, "deletion_mark": 0}):
        frappe.throw(_("Такий рахунок уже є"))
    bank = _bank(iban, "")
    name = frappe.get_doc({"doctype": "Bank Account", "owner_type": "organization", "owner": org, "iban": iban, "bank": bank,
                           "currency": currency or "UAH",
                           "title": f"{iban}, {frappe.db.get_value('Bank', bank, 'title')}"}).insert().name
    if frappe.utils.cint(main) or not frappe.db.get_value("Organization", org, "main_bank_account"):
        frappe.db.set_value("Organization", org, "main_bank_account", name)
    frappe.clear_messages()
    return {"ok": 1, "name": name}


@frappe.whitelist()
def set_main_account(name) -> dict:
    org = _org()
    if frappe.db.get_value("Bank Account", name, "owner") != org:
        frappe.throw(_("Це не рахунок вашого ФОП"))
    frappe.db.set_value("Organization", org, "main_bank_account", name)
    return {"ok": 1}
