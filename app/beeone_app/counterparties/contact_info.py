# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Pure behavior of the Contact Info row (KNT-036).

Source of truth: docs/контрагенти/контактна-інформація.md, "Форма запису", А1, А2.
"""

import re

import frappe
from frappe import _

from beeone_app.counterparties import enums

DEFAULT_COUNTRY = "Україна"
DEFAULT_PHONE_CODE = "+380"

# Only legal_address is restricted; every other kind is allowed for all owners.
KIND_OWNERS = {"legal_address": ("counterparty", "organization")}

_DEFAULT_KINDS = {
    "counterparty": ("work_phone", "email", "legal_address", "other"),
    "contact_person": ("mobile_phone", "email", "other"),
}
_OTHER_KINDS = ("work_phone", "email", "other")

ADDRESS_FIELDS = ("postal_code", "region", "district", "city", "street", "building", "apartment")
PHONE_FIELDS = ("phone_area_code", "phone_number", "phone_extension")


def _get(row, field):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, None)
    return value if value is not None else ""


def _text(row, field):
    return str(_get(row, field)).strip()


def allowed_kinds(owner_type):
    return [
        kind
        for kind in enums.CONTACT_INFO_KIND_TYPE
        if kind not in KIND_OWNERS or owner_type in KIND_OWNERS[kind]
    ]


def default_kind(owner_type, existing_kinds):
    existing = set(existing_kinds or [])
    sequence = _DEFAULT_KINDS.get(owner_type, _OTHER_KINDS)
    for kind in sequence:
        if kind not in existing:
            return kind
    return sequence[-1]


def next_line_no(owner_type, owner):
    last = frappe.db.sql(
        "select max(line_no) from `tabContact Info` where owner_type = %s and owner = %s",
        (owner_type, owner),
    )[0][0]
    return int(last or 0) + 1


def renumber(owner_type, owner):
    """Close gaps in line_no from 1, keeping the order."""
    names = frappe.get_all(
        "Contact Info",
        filters={"owner_type": owner_type, "owner": owner},
        fields=["name", "line_no"],
        order_by="line_no asc, creation asc",
    )
    for number, item in enumerate(names, start=1):
        if item.line_no != number:
            frappe.db.set_value("Contact Info", item.name, "line_no", number, update_modified=False)


def address_presentation(row):
    parts = []
    for field, prefix in (
        ("postal_code", ""),
        ("country", ""),
        ("region", ""),
        ("district", ""),
        ("city", "м. "),
        ("street", "вул. "),
        ("building", "буд. "),
        ("apartment", "оф. "),
    ):
        value = _text(row, field)
        if not value or (field == "country" and value == DEFAULT_COUNTRY):
            continue
        parts.append(prefix + value)
    return ", ".join(parts)


def _group_number(number):
    digits = re.sub(r"\D", "", number)
    if len(digits) < 7:
        return number
    tail = digits[-7:]
    head = digits[:-7] + "-" if len(digits) > 7 else ""
    return f"{head}{tail[:3]}-{tail[3:5]}-{tail[5:]}"


def phone_presentation(row):
    code = _text(row, "phone_country_code")
    area = _text(row, "phone_area_code")
    number = _group_number(_text(row, "phone_number"))
    extension = _text(row, "phone_extension")
    head = " ".join(part for part in (code, f"({area})" if area else "", number) if part)
    return f"{head}, доб. {extension}" if extension and head else head


def phone_digits(row):
    if _text(row, "type") not in ("", "phone"):
        return ""
    components = "".join(_text(row, f) for f in ("phone_country_code", "phone_area_code", "phone_number"))
    digits = re.sub(r"\D", "", components)
    if digits and (_text(row, "phone_area_code") or _text(row, "phone_number")):
        return digits
    presentation = re.split(r"доб\.", _text(row, "presentation"))[0]
    return re.sub(r"\D", "", presentation)


def has_address_components(row):
    country = _text(row, "country")
    return any(_text(row, f) for f in ADDRESS_FIELDS) or bool(country and country != DEFAULT_COUNTRY)


def has_phone_components(row):
    code = _text(row, "phone_country_code")
    return any(_text(row, f) for f in PHONE_FIELDS) or bool(code and code != DEFAULT_PHONE_CODE)


# ---- Write of an owner's row set and main values (KNT-038) ----

_OWNER_DOCTYPE = {"counterparty": "Counterparty", "contact_person": "Contact Person"}
ROW_FIELDS = (
    ("kind", "presentation", "country")
    + ADDRESS_FIELDS
    + ("phone_country_code",)
    + PHONE_FIELDS
    + ("comment",)
)


def get_contact_info(owner_type, owner):
    """Rows of the owner ordered by line_no."""
    return frappe.get_all(
        "Contact Info",
        filters={"owner_type": owner_type, "owner": owner},
        fields=["*"],
        order_by="line_no asc, creation asc",
    )


def delete_contact_info(owner_type, owner):
    """Remove every row of the owner (called when the owner is deleted)."""
    frappe.db.delete("Contact Info", {"owner_type": owner_type, "owner": owner})


def main_value(owner_type, owner, what):
    """A3: presentation of the first phone / first e-mail / legal (else actual) address, or ""."""
    rows = get_contact_info(owner_type, owner)
    if what in ("phone", "email"):
        for row in rows:
            if row.get("type") == what:
                return row.get("presentation") or ""
        return ""
    if what == "address":
        for kind in ("legal_address", "actual_address"):
            for row in rows:
                if row.get("kind") == kind:
                    return row.get("presentation") or ""
        return ""
    frappe.throw(f"Unknown main value: {what}")


def update_owner_fields(owner_type, owner):
    """Recompute the calculated fields of the owner directly in the database."""
    doctype = _OWNER_DOCTYPE.get(owner_type)
    if not doctype or not frappe.db.exists(doctype, owner):
        return
    values = {
        "main_phone": main_value(owner_type, owner, "phone"),
        "main_email": main_value(owner_type, owner, "email"),
    }
    if owner_type == "counterparty":
        legal = [
            r for r in get_contact_info(owner_type, owner) if r.get("kind") == "legal_address"
        ]
        values["legal_address"] = (legal[0].get("presentation") or "") if legal else ""
    frappe.db.set_value(doctype, owner, values, update_modified=False)


def _build_row(owner_type, owner, row, number):
    kind = _text(row, "kind")
    type_ = enums.CONTACT_INFO_KIND_TYPE[kind]
    values = {f: _text(row, f) for f in ROW_FIELDS}
    presentation = values["presentation"]
    if not presentation:
        if type_ == "address" and has_address_components(row):
            presentation = address_presentation(row)
        elif type_ == "phone" and has_phone_components(row):
            presentation = phone_presentation(row)
    values["presentation"] = presentation
    values["phone_digits"] = phone_digits({**values, "type": type_}) if type_ == "phone" else ""
    return {
        "doctype": "Contact Info",
        **values,
        "owner_type": owner_type,
        "owner": owner,
        "line_no": number,
        "type": type_,
    }


def set_contact_info(owner_type, owner, rows):
    """Replace the whole row set of the owner in the current transaction.

    The set is checked first (KNT-037), so an error leaves the stored rows unchanged.
    Returns the list of warnings.
    """
    from beeone_app.counterparties.contact_info_checks import check_rows

    rows = list(rows or [])
    warnings = check_rows(owner_type, owner, rows)
    savepoint = "contact_info_set"
    frappe.db.savepoint(savepoint)
    try:
        delete_contact_info(owner_type, owner)
        for number, row in enumerate(rows, start=1):
            frappe.get_doc(_build_row(owner_type, owner, row, number)).insert(ignore_permissions=True)
    except Exception:
        frappe.db.rollback(save_point=savepoint)
        raise
    update_owner_fields(owner_type, owner)
    return warnings


def save_owner_contact_info(doc, owner_type):
    """on_update of an owner form: write the transient `contact_info` set when given, then recompute."""
    rows = doc.get("contact_info") if hasattr(doc, "get") else None
    if rows is None:
        rows = getattr(doc, "flags", {}).get("contact_info") if hasattr(doc, "flags") else None
    if owner_type == "counterparty" and doc.get("is_group"):
        if rows:
            frappe.throw(_("Для групи контактну інформацію вводити не можна"))
        return
    if rows is not None:
        for message in set_contact_info(owner_type, doc.name, rows):
            frappe.msgprint(message, indicator="orange", alert=False)
        doc.contact_info = None
    else:
        update_owner_fields(owner_type, doc.name)
    # keep the in-memory document in step with the database
    for field in ("main_phone", "main_email", "legal_address"):
        if doc.meta.has_field(field):
            doc.set(field, frappe.db.get_value(doc.doctype, doc.name, field))
