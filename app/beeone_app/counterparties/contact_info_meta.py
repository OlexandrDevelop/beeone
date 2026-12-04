# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Metadata for the independent, non-periodic Contact Info register."""

from beeone_app.counterparties import enums

REGISTER_KIND = "Information: Plain"
PERIODICITY = None
REGISTRAR_FIELD = None
TOTALS = None

DIMENSIONS = {
    "owner_type": {"fieldtype": "Select", "options": enums.options("contact_info_owner_type"), "reqd": 1},
    "owner": {"fieldtype": "Dynamic Link", "options": "owner_type", "reqd": 1},
    "line_no": {"fieldtype": "Int", "reqd": 1, "default": 1},
}

RESOURCES = {
    "kind": {"fieldtype": "Select", "options": enums.options("contact_info_kind"), "reqd": 1},
    "type": {"fieldtype": "Select", "options": enums.options("contact_info_type"), "reqd": 1},
    "presentation": {"fieldtype": "Data", "length": 500},
    "country": {"fieldtype": "Data", "length": 60},
    "postal_code": {"fieldtype": "Data", "length": 10},
    "region": {"fieldtype": "Data", "length": 60},
    "district": {"fieldtype": "Data", "length": 60},
    "city": {"fieldtype": "Data", "length": 60},
    "street": {"fieldtype": "Data", "length": 100},
    "building": {"fieldtype": "Data", "length": 20},
    "apartment": {"fieldtype": "Data", "length": 20},
    "phone_country_code": {"fieldtype": "Data", "length": 5},
    "phone_area_code": {"fieldtype": "Data", "length": 5},
    "phone_number": {"fieldtype": "Data", "length": 15},
    "phone_extension": {"fieldtype": "Data", "length": 10},
}

ATTRIBUTES = {
    "phone_digits": {"fieldtype": "Data", "length": 20},
    "comment": {"fieldtype": "Data", "length": 250},
}

OWNER_DOCTYPE = {
    "counterparty": "Counterparty",
    "contact_person": "Contact Person",
    "organization": "Organization",
    "business_unit": "Business Unit",
    "individual": "Individual",
    "lead": "Lead",
}

INDEXES = (
    ("owner_type", "owner", "line_no"),
    ("type", "phone_digits"),
    ("type", "presentation"),
    ("owner_type", "city"),
)
