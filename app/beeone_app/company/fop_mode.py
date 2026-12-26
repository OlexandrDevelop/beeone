# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Режим ФОП (docs/фоп/режим-фоп.md §4): опція сайту use_fop_mode, яка лишає в меню 6 розділів ФОП."""

from __future__ import annotations

import json

import frappe
from frappe.utils import nowdate

from beeone_app.company.settings import ADMIN_ROLE, DOCTYPE, clear_settings_cache, get_setting, is_enabled

OPTION = "use_fop_mode"
SAVED_KEY = "beeone_fop_saved_options"
# опції, які простий режим вимикає й запам'ятовує
SWITCHED_OFF = ("use_vat_accounting", "use_payroll", "use_fixed_assets", "use_retail", "use_crm", "use_production")
SIMPLIFIED = ("simplified_1", "simplified_2", "simplified_3")
# плитки основних дій на стільниці «Мій ФОП» (T-2904): сторінки режиму
FOP_TILES = [
    {"label": "Рахунок", "description": "Виставити рахунок клієнту", "type": "page", "target": "fop-invoice", "icon": "receipt"},
    {"label": "Доходи", "description": "Надходження й книга доходів", "type": "page", "target": "fop-income", "icon": "coins"},
    {"label": "Податки", "description": "Що й коли сплатити", "type": "page", "target": "fop-taxes", "icon": "percent"},
    {"label": "Звіти", "description": "Декларація й календар звітності", "type": "page", "target": "fop-reports", "icon": "clipboard"},
    {"label": "Банк", "description": "Підключити рахунок", "type": "page", "target": "fop-bank", "icon": "wallet"},
]
NOT_ELIGIBLE = "Простий режим доступний ФОП на єдиному податку 1–3 групи без ПДВ"


def is_fop_mode() -> bool:
    return is_enabled(OPTION)


def eligible(org) -> bool:
    """ФОП на єдиному податку 1–3 групи, не платник ПДВ (за обліковою політикою на сьогодні)."""
    if not org:
        return False
    if frappe.db.get_value("Organization", org, "legal_entity_kind") != "individual_entrepreneur":
        return False
    from beeone_app.company.policy import policy_on_date

    policy = policy_on_date(org, nowdate())
    if not policy:
        return False
    return policy.get("tax_system") in SIMPLIFIED and not policy.get("vat_payer")


def _organization(org=None):
    if org:
        return org
    default = get_setting("default_organization")
    if default:
        return default
    names = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return names[0] if len(names) == 1 else None


def enable(org=None) -> None:
    """Запам'ятовує опції, вимикає їх і вмикає простий режим; записи не чіпає."""
    if not eligible(_organization(org)):
        frappe.throw(frappe._(NOT_ELIGIBLE))
    if not is_fop_mode():
        # повторний enable() не затирає збережене вже вимкненими значеннями
        saved = {name: int(bool(get_setting(name))) for name in SWITCHED_OFF}
        frappe.db.set_default(SAVED_KEY, json.dumps(saved))
    for name in SWITCHED_OFF:
        frappe.db.set_single_value(DOCTYPE, name, 0)
    frappe.db.set_single_value(DOCTYPE, OPTION, 1)
    clear_settings_cache()


def disable() -> None:
    """Повертає звичайне меню й запам'ятовані опції; нічого не видаляє. У тарифі «ФОП» хмари — не можна."""
    if simple_only():
        frappe.throw(frappe._(SIMPLE_ONLY), frappe.PermissionError)
    frappe.db.set_single_value(DOCTYPE, OPTION, 0)
    raw = frappe.db.get_default(SAVED_KEY)
    if raw:
        for name, value in json.loads(raw).items():
            if name in SWITCHED_OFF:
                frappe.db.set_single_value(DOCTYPE, name, int(bool(value)))
        frappe.db.set_default(SAVED_KEY, "")
    clear_settings_cache()


@frappe.whitelist()
def set_mode(simple=1) -> dict:
    """«Простий режим» (1) або «Розширений режим» (0); лише Адміністратор або System Manager."""
    roles = set(frappe.get_roles())
    if frappe.session.user != "Administrator" and not roles & {ADMIN_ROLE, "System Manager"}:
        frappe.throw(frappe._("Недостатньо прав для зміни режиму"), frappe.PermissionError)
    if frappe.utils.cint(simple):
        enable()
    else:
        if demo_showcase():
            # the mode is a setting of the whole site: one visitor would switch it for all the others (T-3119)
            frappe.throw(frappe._(DEMO_LOCKED), frappe.PermissionError)
        disable()
    return {"fop_mode": is_fop_mode()}


def fop_premium() -> bool:
    """The features once of the former «ФОП Преміум» plan, which no longer exists (the bank synchronized hourly, Telegram, the cabinet of the ДПС, the AI tools of
    the mode): since 2026-12-15 every plan has them — the cloud plans differ only by organizations and users."""
    return True


FREE_PLAN = "ФОП"
SIMPLE_ONLY = "Розширений режим — у тарифах «Бізнес» і «Підприємство». У тарифі «ФОП» — простий режим ФОП."


DEMO_LOCKED = "У демо простий режим ФОП змінити не можна: його бачать усі відвідувачі"


def demo_showcase() -> bool:
    """A demo site that shows the mode of the FOP (a showcase, `beeone_demo_mode` and the mode on) for a visitor.

    The mode is the setting of the whole site, so the visitor of the demo (any user but Administrator) cannot turn it off.
    An ordinary demo (the extended mode) is not a showcase: there the mode is not on.
    """
    from frappe.beeone import demo_mode

    return bool(demo_mode.restricted() and is_fop_mode())


def simple_only() -> bool:
    """The free cloud plan «ФОП» is the simple interface of a sole proprietor only: the extended mode needs a larger plan."""
    if not frappe.conf.get("beeone_cloud"):
        return False
    from frappe.beeone import plan_limits

    return (plan_limits.plan_name() or "").strip() == FREE_PLAN


def display_name(user: str, full_name: str | None, org=None) -> str | None:
    """The name for the greeting (T-2904): the full name of the user, but not the login; else the name of the sole proprietor.

    The shell greets by the first word, so the proprietor's «Прізвище Ім'я По батькові» is written «Ім'я Прізвище».
    """
    name = (full_name or "").strip()
    # the owner of a cloud site is named after the company of the signup («ФОП Іваненко…», «Власник …»): not a person
    # (the platform stores it «<rest> ФОП»: the word may stand anywhere)
    company = bool({w.upper() for w in name.split()} & {"ФОП", "ТОВ", "ПП", "ВЛАСНИК", "BEEONE"}) if name else False
    if name and not company and name.lower() not in {(user or "").lower(), (user or "").split("@")[0].lower(), "administrator"}:
        return name
    org = _organization(org)
    words = ((frappe.db.get_value("Organization", org, "proprietor_name") if org else "") or "").split()
    if len(words) >= 2:
        return f"{words[1]} {words[0]}"
    return words[0] if words else None


def boot(bootinfo):
    """The flag of the mode and the name of the greeting: the shell takes the name from `user_info` of the boot data."""
    if not is_fop_mode():
        return
    bootinfo["beeone_fop_mode"] = 1
    user = frappe.session.user
    info = (bootinfo.get("user_info") or {}).get(user)
    if info is not None:
        name = display_name(user, info.get("fullname"))
        if name:
            info["fullname"] = name
