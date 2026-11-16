# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «зарплата» (FND-007).

Функціональна опція: use_payroll (константа — задача компанія/константи.md).
"""

POSTED_EDITABLE: list[str] = []
STATUS_MACHINES: dict = {}
BASIS: list[dict] = []
CHANGE_LOG: list[str] = []
DESK: dict[str, list[str]] = {"Payroll": ["Position", "Work Schedule", "Earning Deduction Kind", "Individual", "Employee"]}
ROLE_DESKS: dict[str, list[str]] = {}
ACCOUNTING_TOTALS: dict[str, str] = {}
DOC_EVENTS: dict = {}
EXTEND_CLASSES: dict[str, str] = {}
