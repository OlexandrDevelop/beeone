"""Script Report «Retail Sales Report» (ROZ-010): skeleton with parameters and rights; columns, grouping and variants ROZ-190..193."""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate, nowdate

REPORT_ROLES = ("Керівник", "Бухгалтер", "Касир")


def default_dates(today=None):
    """date_from = first day of the month, date_to = today."""
    today = getdate(today or nowdate())
    return str(get_first_day(today)), str(today)


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from hivefirm.company.settings import get_setting

    return get_setting("default_organization")


def get_columns():
    """Placeholder columns until the figures are implemented (ROZ-190...)."""
    return [
        {"fieldname": "receipts_count", "label": "Receipts", "fieldtype": "Int", "width": 100},
        {"fieldname": "amount", "label": "Sold Amount", "fieldtype": "Currency", "precision": 2, "width": 140},
    ]


def execute(filters=None):
    """(columns, data); the data stays empty until ROZ-190..., the parameter check is ROZ-191."""
    return get_columns(), []
