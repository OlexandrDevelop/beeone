# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «компанія»."""

import builtins
import string
import secrets
from typing import Optional

import frappe

from beeone_app.tests.factories import make_tag
from beeone_app.company.enums import ENUMS


def make_edrpou(seed):
    """Build an eight-digit EDRPOU with its official checksum."""
    seed = int(seed)
    if not 0 <= seed < 10_000_000:
        raise ValueError("EDRPOU seed must fit seven digits")
    base = f"{seed:07d}"
    weights = (7, 1, 2, 3, 4, 5, 6) if 3_000_000 <= seed < 6_000_000 else (1, 2, 3, 4, 5, 6, 7)
    check = sum(int(d) * w for d, w in zip(base, weights)) % 11
    if check == 10:
        check = sum(int(d) * (w + 2) for d, w in zip(base, weights)) % 11
    return base + str(check if check < 10 else 0)


def make_rnokpp(seed):
    """Build a ten-digit RNOKPP with its official checksum."""
    seed = int(seed)
    if not 0 <= seed < 1_000_000_000:
        raise ValueError("RNOKPP seed must fit nine digits")
    base = f"{seed:09d}"
    check = sum(int(d) * w for d, w in zip(base, (-1, 5, 7, 9, 4, 6, 10, 5, 7))) % 11 % 10
    return base + str(check)


def make_organization(**values):
    """Create an organization with valid, unique default identifiers."""
    if not frappe.has_permission("Organization", "create"):
        raise builtins.PermissionError("Not permitted to create Organization")
    title = "Організація " + make_tag()
    defaults = dict(doctype="Organization", title=title, full_name=title,
                    legal_entity_kind="legal_entity", legal_address="м. Київ, вул. Тестова, 1")
    fop = values.get("legal_entity_kind") == "individual_entrepreneur"
    field, helper, limit = ("rnokpp", make_rnokpp, 1_000_000_000) if fop else ("edrpou", make_edrpou, 10_000_000)
    while True:
        code = helper(secrets.randbelow(limit))
        if not frappe.db.exists("Organization", {field: code}):
            break
    defaults[field] = code
    if fop:
        defaults.update(proprietor_name="Тестовий Підприємець", activity_start_date=frappe.utils.today())
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_enum_value(name: str, value: Optional[str] = None) -> str:
    """Повертає ідентифікатор значення для переліку підсистеми компанія.

    Якщо value не вказано, повертає перше значення переліку.
    Якщо value вказано, перевіряє його належність переліку і повертає його.
    Якщо name не існує в ENUMS, викликає KeyError.
    Якщо value вказано, але відсутнє в переліку, викликає ValueError.
    """
    if name not in ENUMS:
        raise KeyError(f"Unknown enum '{name}'")

    valid_ids = [ident for ident, _ in ENUMS[name]]
    if value is None:
        return valid_ids[0]

    if value not in valid_ids:
        raise ValueError(f"Invalid value '{value}' for enum '{name}'. Valid values: {valid_ids}")

    return value


def _currency_code_from_tag(tag: str) -> str:
    """Convert a unique random tag into a three-letter uppercase identifier."""
    letters = []
    for char in tag.upper():
        if char.isdigit():
            letters.append(chr(ord("A") + int(char)))
        else:
            letters.append(char)
    return "".join(letters)[-3:].rjust(3, "A")


def make_currency(code: Optional[str] = None, **values):
    """Create a Currency using unique, valid defaults and return the saved doc."""
    if code:
        code = code.upper()
        existing = frappe.db.exists("Currency", code)
        if existing:
            doc = frappe.get_doc("Currency", code)
            while True:
                tag = make_tag(6)
                title = f"Currency {tag}"
                if not frappe.db.exists("Currency", {"title": title}):
                    break
            while True:
                numeric_code = make_tag(3, alphabet=string.digits)
                if not frappe.db.exists("Currency", {"numeric_code": numeric_code}):
                    break
            defaults = {
                "currency_name": code,
                "numeric_code": numeric_code,
                "title": title,
                "rate_method": "manual",
                "fraction_digits": 2,
                "words_main_forms": "одиниця, одиниці, одиниць",
                "words_main_gender": "feminine",
                "words_fraction_forms": "соту, соті, сотих",
                "words_fraction_gender": "feminine",
                "deletion_mark": 0,
            }
            defaults.update(values)
            changed = False
            for fieldname, value in defaults.items():
                if fieldname in values or not doc.get(fieldname):
                    if doc.get(fieldname) != value:
                        changed = True
                    doc.set(fieldname, value)
            if changed:
                doc.save(ignore_permissions=True)
            return doc

    while True:
        tag = make_tag(6)
        currency_code = code or _currency_code_from_tag(tag)
        numeric_code = make_tag(3, alphabet=string.digits)
        title = f"Currency {tag}"
        code_exists = not code and frappe.db.exists("Currency", currency_code)
        numeric_exists = frappe.db.exists("Currency", {"numeric_code": numeric_code})
        title_exists = frappe.db.exists("Currency", {"title": title})
        if not code_exists and not numeric_exists and not title_exists:
            break

    defaults = {
        "doctype": "Currency",
        "name": currency_code,
        "currency_name": currency_code,
        "numeric_code": numeric_code,
        "title": title,
        "rate_method": "manual",
        "fraction_digits": 2,
        "words_main_forms": "одиниця, одиниці, одиниць",
        "words_main_gender": "feminine",
        "words_fraction_forms": "соту, соті, сотих",
        "words_fraction_gender": "feminine",
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    if not frappe.has_permission("Currency", "create"):
        raise builtins.PermissionError("Not permitted to create Currency")
    doc.insert(ignore_permissions=True)
    return doc


def make_economic_activity(code: Optional[str] = None, **values):
    """Створює елемент або групу КВЕД (Economic Activity) і повертає збережений документ."""
    if not frappe.has_permission("Economic Activity", "create"):
        raise builtins.PermissionError("Not permitted to create Economic Activity")

    is_group = values.get("is_group", 0)
    parent_req = values.pop("parent", False)

    parent_kved = values.get("parent_kved")
    if parent_req and not parent_kved:
        parent_group = make_economic_activity(is_group=1)
        parent_kved = parent_group.name

    if code is None:
        while True:
            tag = make_tag(4, alphabet=string.digits)
            if is_group:
                # NN.N format for groups
                cand = f"{tag[:2]}.{tag[2]}"
            else:
                # NN.NN format for classes
                cand = f"{tag[:2]}.{tag[2:]}"
            if not frappe.db.exists("Economic Activity", cand):
                code = cand
                break

    defaults = {
        "doctype": "Economic Activity",
        "code": code,
        "title": values.get("title") or f"Economic Activity {code}",
        "is_group": is_group,
        "is_active": values.get("is_active", 1),
        "deletion_mark": values.get("deletion_mark", 0),
    }
    if parent_kved:
        defaults["parent_kved"] = parent_kved
    elif "parent_kved" not in values and not (is_group and len(str(code)) == 1):
        # only a section (a letter) has no parent: «Батьківський КВЕД має бути групою» (KOM-043)
        defaults["parent_kved"] = _kved_section()

    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def _kved_section():
    """A section of КВЕД (a letter group) to hang the made codes on: an existing one, else the first free letter."""
    letters = [chr(c) for c in range(ord("A"), ord("V"))]
    for letter in letters:
        if frappe.db.get_value("Economic Activity", letter, "is_group"):
            return letter
    letter = next(c for c in letters if not frappe.db.exists("Economic Activity", c))
    return frappe.get_doc({"doctype": "Economic Activity", "code": letter, "title": f"Секція {letter}", "is_group": 1}).insert(ignore_permissions=True).name


def make_additional_attribute_kind(code: Optional[str] = None, **values):
    """Створює вид додаткового реквізиту (Additional Attribute Kind) і повертає збережений документ."""
    if not frappe.has_permission("Additional Attribute Kind", "create"):
        raise builtins.PermissionError("Not permitted to create Additional Attribute Kind")

    try:
        from beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart,
        )

        ensure_characteristic_chart()
    except Exception:
        pass

    defaults = {
        "doctype": "Additional Attribute Kind",
        "scope": "item",
        "title": values.get("title") or f"Attribute {make_tag(6)}",
        "value_types": [{"value_type": "Data"}],
    }
    if code:
        defaults["code"] = code
    defaults.update(values)
    from beeone_app.company.attributes import SCOPE_OPTIONS

    # a scope tied to a functional option is chosen only with the option on (KOM-011)
    if defaults["scope"] in SCOPE_OPTIONS:
        enable_options(SCOPE_OPTIONS[defaults["scope"]])
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_additional_attribute(kinds=None, **values):
    """Створює набір додаткових реквізитів (Additional Attribute); kinds — види (документи або імена)."""
    if not frappe.has_permission("Additional Attribute", "create"):
        raise builtins.PermissionError("Not permitted to create Additional Attribute")

    defaults = {
        "doctype": "Additional Attribute",
        "scope": "item",
        "title": f"Набір {make_tag(6)}",
    }
    defaults.update(values)
    if "attributes" not in defaults:
        defaults["attributes"] = [
            {"attribute_kind": getattr(k, "name", k)} for k in (kinds or [])
        ]
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc



def make_numbering_setting(**values):
    """Створює правило нумерації для тестового DocType 'HF Test Numbered Doc' (унікальна область)."""
    if not frappe.has_permission("Numbering Setting", "create"):
        raise builtins.PermissionError("Not permitted to create Numbering Setting")

    defaults = {
        "doctype": "Numbering Setting",
        "ref_doctype": "HF Test Numbered Doc",
        "scope": f"ORG-{make_tag(6)}",
        "prefix": "ТЕСТ",
        "digits": 8,
        "reset": "yearly",
    }
    defaults.update(values)
    if defaults.get("scope") and "scope_field" not in values and defaults["ref_doctype"] == "HF Test Numbered Doc":
        # an area needs the field it is taken from: «Вкажіть поле області» (KOM-017 checks)
        defaults["scope_field"] = "title"
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_business_unit(**values):
    """Create a business unit: a warehouse by default, a group or a retail store (retail switched on) on request."""
    if not frappe.has_permission("Business Unit", "create"):
        raise builtins.PermissionError("Not permitted to create Business Unit")
    defaults = {"doctype": "Business Unit"}
    if values.get("is_group"):
        defaults["title"] = "Група " + make_tag()
    else:
        unit_type = values.get("unit_type", "warehouse")
        defaults["unit_type"] = unit_type
        defaults["title"] = {"retail_store": "Магазин ", "department": "Підрозділ "}.get(unit_type, "Склад ") + make_tag()
        if unit_type == "retail_store":
            from beeone_app.tests.factories.pricing import make_price_type

            enable_options("use_retail")
            defaults["retail_point_kind"] = "automated"
            defaults["retail_price_type"] = values.get("retail_price_type") or make_price_type().name
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_beeone_settings(**values):
    """Update the BeeOne Settings single record with the given values as the administrator."""
    from beeone_app.company.settings import clear_settings_cache

    previous = frappe.session.user
    frappe.set_user("Administrator")
    try:
        doc = frappe.get_doc("BeeOne Settings")
        doc.update(values)
        doc.save()
    finally:
        frappe.set_user(previous)
    clear_settings_cache()
    return doc


def enable_options(*options):
    """Switch on the functional options a test needs: a reset database has every use_* off (KOM-100).

    Only the options still off are saved; a dependent option needs its main one in the list (KOM-105).
    """
    missing = {name: 1 for name in options if not frappe.db.get_single_value("BeeOne Settings", name)}
    if missing:
        make_beeone_settings(**missing)


def make_bank(mfo: Optional[str] = None, **values):
    """Створює банк (Bank) з унікальним 6-значним МФО і повертає збережений документ."""
    if not frappe.has_permission("Bank", "create"):
        raise builtins.PermissionError("Not permitted to create Bank")

    if mfo is None:
        while True:
            mfo = make_tag(6, alphabet=string.digits)
            if not frappe.db.exists("Bank", mfo):
                break

    defaults = {
        "doctype": "Bank",
        "mfo": mfo,
        "title": values.get("title") or f"Bank {mfo}-{make_tag(4)}",
        "is_manual": 1,
        "is_active": 1,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_iban(mfo, seed):
    """Valid Ukrainian IBAN: UA + mod-97 check digits + МФО (6) + 19-digit account number from the seed."""
    account = str(int(seed)).zfill(19)[-19:]
    bban = f"{mfo}{account}"
    check = 98 - int(bban + "301000") % 97
    return f"UA{check:02d}{bban}"


def make_bank_account(**values):
    """Create a bank account of a freshly made organization in UAH; the bank has the fixed МФО 300001 and is reused."""
    if not frappe.has_permission("Bank Account", "create"):
        raise builtins.PermissionError("Not permitted to create Bank Account")
    if "bank" in values:
        bank = frappe.get_doc("Bank", values["bank"])
    elif frappe.db.exists("Bank", "300001"):
        bank = frappe.get_doc("Bank", "300001")
    else:
        bank = make_bank("300001")
    if "owner" in values:
        owner = values["owner"]
    else:
        owner = make_organization().name
    if "currency" in values:
        currency = values["currency"]
    else:
        currency = make_currency("UAH").name
    while True:
        iban = values.get("iban") or make_iban(bank.mfo, secrets.randbelow(10**19))
        if values.get("iban") or not frappe.db.exists("Bank Account", {"iban": iban}):
            break
    defaults = {
        "doctype": "Bank Account",
        "owner_type": "organization",
        "owner": owner,
        "iban": iban,
        "bank": bank.name,
        "currency": currency,
        "title": f"{iban}, {bank.title}",
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_user(**values):
    """Create an active User; explicit direct roles are a test convenience."""
    defaults = dict(doctype="User", email=f"user-{make_tag()}@example.test", first_name="Іван", last_name="Тестовий", enabled=1, send_welcome_email=0, user_type="System User")
    roles = values.pop("roles", [])
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    for role in roles:
        doc.append("roles", {"role": role})
    return doc.insert()


def make_cash_box(**values):
    """Create a cash box of a freshly made organization in UAH."""
    if not frappe.has_permission("Cash Box", "create"):
        raise builtins.PermissionError("Not permitted to create Cash Box")
    defaults = {
        "doctype": "Cash Box",
        "title": f"Каса {make_tag()}",
        "organization": values["organization"] if "organization" in values else make_organization().name,
        "currency": values["currency"] if "currency" in values else make_currency("UAH").name,
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_accounting_policy(**values):
    """Create an Accounting Policy of a freshly made organization from the first of a fixed month (general system, monthly average cost)."""
    if not frappe.has_permission("Accounting Policy", "create"):
        raise builtins.PermissionError("Not permitted to create Accounting Policy")
    defaults = {
        "doctype": "Accounting Policy",
        "organization": values["organization"] if "organization" in values else make_organization().name,
        "valid_from": "2026-01-01",
        "tax_system": "general",
        "cost_method": "average_month",
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_user_default(**values):
    """The settings record of a freshly made user; the other resources are empty.

    A new user already has its record (KOM-164, created on insert): it is reused and overwritten.
    """
    from beeone_app.company.user_defaults import ensure_user_default

    user = values.pop("user", None) or make_user().name
    name = ensure_user_default(user)
    if not name:
        return frappe.get_doc({"doctype": "User Default", "user": user, "ask_price_refill": 1, **values}).insert(ignore_permissions=True)
    doc = frappe.get_doc("User Default", name)
    for field in ("organization", "warehouse", "department", "cash_box", "bank_account", "sale_price_type", "purchase_price_type", "currency"):
        doc.set(field, None)
    doc.ask_price_refill = 1
    doc.update(values)
    doc.flags.ignore_permissions = True
    return doc.save()


def make_currency_rate(**values):
    """Create a Currency Rate of a freshly made currency for today (manual, 40 per 1)."""
    defaults = {
        "doctype": "Currency Rate",
        "currency": values["currency"] if "currency" in values else make_currency().name,
        "rate_date": frappe.utils.today(),
        "rate": 40.0,
        "multiplicity": 1,
        "source": "manual",
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def opening_context():
    """Organization, warehouse and accounting currency for the opening balance documents (KOM-021)."""
    make_beeone_settings(accounting_start_date="2026-02-01", accounting_currency=make_currency("UAH").name)
    organization = make_organization()
    business_unit = make_business_unit(unit_type="warehouse")
    return {"organization": organization.name, "business_unit": business_unit.name, "currency": "UAH"}


def make_opening_balance_entry(**values):
    """Create an Opening Balance Entry of kind inventory without rows; saved, not submitted."""
    if not frappe.has_permission("Opening Balance Entry", "create"):
        raise builtins.PermissionError("Not permitted to create Opening Balance Entry")
    context = opening_context()
    defaults = {
        "doctype": "Opening Balance Entry",
        "operation_kind": "inventory",
        "posting_date": "2026-01-31",
        "posting_time": "23:59:59",
        "organization": context["organization"],
        "business_unit": context["business_unit"],
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert()


def make_responsible_person(**values):
    """Create a head of a freshly made organization from 2026-01-01."""
    if not frappe.has_permission("Responsible Person", "create"):
        raise builtins.PermissionError("Not permitted to create Responsible Person")
    defaults = {
        "doctype": "Responsible Person",
        "organization": values["organization"] if "organization" in values else make_organization().name,
        "responsible_kind": "head",
        "valid_from": "2026-01-01",
        "person_name": "Іваненко Іван Іванович",
        "position_name": "Керівник",
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)
