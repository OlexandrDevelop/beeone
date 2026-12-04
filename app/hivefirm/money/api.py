# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Money API: the picker queries and list/form helpers for Money DocTypes.

Cash Flow Item (GRO-263): docs/гроші/статті-руху-грошових-коштів.md (Форми, Призначення).
Acquiring Terminal (GRO-266): docs/гроші/еквайрингові-договори.md (Форми, Призначення).
"""

from collections import namedtuple
import json

import frappe
from frappe.utils import cint

SERVICE_ITEMS = ("transfer", "opening_balance")
DIRECTIONS = ("receipt", "payment")


@frappe.whitelist()
def cash_flow_item_query(doctype, txt, searchfield, start, page_len, filters):
    """`Link` query for «Cash Flow Item»: items only (no groups), without deletion mark.

    Search by `title` and `code`. `filters.direction` (`receipt`/`payment`) keeps the items of this direction
    and the items with an empty direction. The service items (`transfer`, `opening_balance`) are excluded
    unless `filters.include_service` is set. A row: name, title, parent group, direction; sorted by `title`.
    """
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    direction = filters.get("direction")
    if direction not in DIRECTIONS:
        direction = None

    conditions = ["IFNULL(is_group, 0) = 0", "IFNULL(deletion_mark, 0) = 0"]
    values = {"txt": f"%{txt or ''}%", "start": cint(start), "page_len": cint(page_len) or 20}
    conditions.append("(title LIKE %(txt)s OR name LIKE %(txt)s OR code LIKE %(txt)s)")
    if direction:
        conditions.append("(IFNULL(direction, '') IN ('', %(direction)s))")
        values["direction"] = direction
    if not cint(filters.get("include_service")):
        conditions.append("IFNULL(predefined_id, '') NOT IN %(service)s")
        values["service"] = SERVICE_ITEMS

    return frappe.db.sql(
        f"""
        SELECT name, title, IFNULL(parent_item, '') AS parent_item, IFNULL(direction, '') AS direction
        FROM `tabCash Flow Item`
        WHERE {" AND ".join(conditions)}
        ORDER BY title ASC, name ASC
        LIMIT %(page_len)s OFFSET %(start)s
        """,
        values,
    )


# --- Еквайрингові договори: форма списку, елемента, вибору (GRO-266) ---

ACQUIRING_TERMINAL = "Acquiring Terminal"

ACQUIRING_TERMINAL_COLUMNS = (
    ("title", "Найменування"),
    ("organization", "Організація"),
    ("acquirer", "Еквайр"),
    ("bank_account", "Банківський рахунок"),
    ("commission_percent", "Комісія"),
)

ACQUIRING_TERMINAL_FORM_GROUPS = {
    "Основне": ["organization", "acquirer", "acquirer_contract", "terminal_id"],
    "Зарахування": ["bank_account", "currency"],
    "Комісія": [
        "commission_percent",
        "commission_percent_debit",
        "commission_percent_credit",
        "commission_expense_item",
        "commission_withheld",
    ],
}


class AcquiringTerminalQueryRow(namedtuple("AcquiringTerminalQueryRowBase", ["name", "title", "acquirer", "bank_account"])):
    """Result row for acquiring_terminal_query.

    Acts as a tuple (name, title, acquirer, bank_account) for Frappe link picker,
    while also supporting attribute and dict/key access (.acquirer, .bank_account, .account).
    """

    @property
    def account(self):
        return self.bank_account

    def get(self, key, default=None):
        if key == "account":
            return self.bank_account
        return getattr(self, key, default)

    def __getitem__(self, item):
        if item == "account":
            return self.bank_account
        if isinstance(item, str):
            if hasattr(self, item) and not item.startswith("_"):
                return getattr(self, item)
            raise KeyError(item)
        return super().__getitem__(item)


@frappe.whitelist()
def acquiring_terminal_query(doctype=None, txt="", searchfield=None, start=0, page_len=20, filters=None):
    """Link query for Acquiring Terminal (GRO-266): only is_inactive = 0 and deletion_mark = 0.

    Filters:
      - organization: only terminals of this organization
      - bank_account: only terminals of this bank account
      - retail_point: terminals of this retail point PLUS terminals without a retail point
    Search:
      - by title, terminal_id, or name
    Returns:
      rows with name, title, acquirer, bank_account.
    """
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    if isinstance(filters, (list, tuple)):
        f_dict = {}
        for item in filters:
            if isinstance(item, (list, tuple)):
                if len(item) == 3:
                    f_dict[item[0]] = item[2]
                elif len(item) == 4:
                    f_dict[item[1]] = item[3]
        filters = f_dict
    filters = filters or {}

    conditions = [
        "IFNULL(is_inactive, 0) = 0",
        "IFNULL(deletion_mark, 0) = 0",
    ]
    values = {
        "start": cint(start),
        "page_len": cint(page_len) or 20,
    }

    txt = (txt or "").strip()
    if txt:
        conditions.append("(title LIKE %(txt)s OR terminal_id LIKE %(txt)s OR name LIKE %(txt)s)")
        values["txt"] = f"%{txt}%"

    if filters.get("organization"):
        conditions.append("organization = %(organization)s")
        values["organization"] = filters["organization"]

    if filters.get("bank_account"):
        conditions.append("bank_account = %(bank_account)s")
        values["bank_account"] = filters["bank_account"]

    if "retail_point" in filters and filters.get("retail_point"):
        conditions.append("(retail_point = %(retail_point)s OR IFNULL(retail_point, '') = '')")
        values["retail_point"] = filters["retail_point"]

    if filters.get("terminal_id"):
        conditions.append("terminal_id = %(terminal_id)s")
        values["terminal_id"] = filters["terminal_id"]

    query = f"""
        SELECT name, title, acquirer, bank_account
        FROM `tabAcquiring Terminal`
        WHERE {" AND ".join(conditions)}
        ORDER BY title ASC, name ASC
        LIMIT %(page_len)s OFFSET %(start)s
    """
    raw_rows = frappe.db.sql(query, values)
    return [
        AcquiringTerminalQueryRow(
            r[0],
            r[1],
            r[2],
            r[3],
        )
        for r in raw_rows
    ]


@frappe.whitelist()
def acquiring_terminal_list_settings():
    return {
        "columns": [col[0] for col in ACQUIRING_TERMINAL_COLUMNS],
        "filters": ["organization", "is_inactive"],
    }


def list_columns():
    return [col[0] for col in ACQUIRING_TERMINAL_COLUMNS]


def list_settings():
    return acquiring_terminal_list_settings()


@frappe.whitelist()
def acquiring_terminal_form_groups():
    return ACQUIRING_TERMINAL_FORM_GROUPS


def form_groups():
    return ACQUIRING_TERMINAL_FORM_GROUPS


def form_layout():
    return [
        {"label": group, "fields": fields}
        for group, fields in ACQUIRING_TERMINAL_FORM_GROUPS.items()
    ]
