# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Звіти» режиму ФОП: тонка обгортка над beeone_app.tax_reporting.fop_declaration."""

import frappe
from frappe.utils import cint

from beeone_app.tax_reporting import fop_declaration


@frappe.whitelist()
def get_reports(organization=None, year=None) -> dict:
    fop_declaration.check_access()
    org = fop_declaration.organization_of(organization)
    year = cint(year) or frappe.utils.getdate().year
    return {"organization": org, "year": year, "rows": fop_declaration.reports(org, year)}


@frappe.whitelist()
def open_report(organization, year, period) -> dict:
    """Кроки 1–2: декларація підготовлена, цифри з поясненням і стан ключа."""
    name = fop_declaration.prepare(organization, year, period)
    return {"report": name, "numbers": fop_declaration.numbers(name),
            "key": fop_declaration.key_status(organization)}


@frappe.whitelist()
def get_numbers(report) -> dict:
    fop_declaration.check_access()
    return fop_declaration.numbers(report)


@frappe.whitelist()
def get_key_status(organization=None) -> dict:
    fop_declaration.check_access()
    return fop_declaration.key_status(organization)


@frappe.whitelist()
def save_key(organization, file_name, content, password, tax_office_code=None, tax_office_name=None) -> dict:
    return fop_declaration.save_key(organization, file_name, content, password, tax_office_code, tax_office_name)


@frappe.whitelist()
def send(report) -> dict:
    return fop_declaration.send(report)


@frappe.whitelist()
def refresh(report) -> dict:
    return fop_declaration.refresh(report)


@frappe.whitelist()
def mark_filed(organization, year, period, reg_number=None) -> dict:
    return fop_declaration.mark_filed(organization, year, period, reg_number)
