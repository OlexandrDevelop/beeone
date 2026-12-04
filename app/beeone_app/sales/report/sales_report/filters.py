"""PRD-170: behavior of the parameters of the Sales Report and their conversion to a Sales Register filter.

Source: docs/продажі/звіт-продажі.md (Параметри і відбори, Поведінка параметрів).
"""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

MANAGER_ROLE = "Менеджер з продажу"
SEE_OTHERS_RIGHT = "Бачити чужі продажі"
COST_RIGHT = "Бачити собівартість"
WAREHOUSE_TYPES = ("warehouse", "retail_store")
DEPARTMENT_TYPES = ("department",)
RETURN_DOCUMENT = "Customer Return"
SIGNED_RETURN_DOCUMENTS = ("Sales Shipment", "POS Return")
PERIOD_ERROR = "Кінець періоду раніше за початок"
VAT_COLUMNS = ("vat_amount", "amount_with_vat")
COST_COLUMNS = ("cost", "gross_profit", "margin_percent")


def _as_list(value) -> list:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _is_admin(user) -> bool:
    return user == "Administrator"


def _roles(user) -> set:
    return set(frappe.get_roles(user))


def _setting(name):
    from beeone_app.company.settings import get_setting

    return get_setting(name)


def _enabled(name) -> bool:
    from beeone_app.company.settings import is_enabled

    return bool(is_enabled(name))


def _current_employee(user):
    return frappe.db.get_value("Employee", {"user": user, "deletion_mark": 0}, "name")


def expand_groups(doctype, parent_field, names) -> list:
    """Leaf elements of `names`: a group is replaced by all its elements, nested groups included."""
    result, seen, queue = [], set(), _as_list(names)
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        if frappe.db.get_value(doctype, name, "is_group"):
            queue.extend(frappe.get_all(doctype, filters={parent_field: name}, pluck="name"))
        else:
            result.append(name)
    return result


def check_unit_types(filters):
    """`warehouse` takes only warehouses and retail stores, `department` only departments."""
    for name in _as_list(filters.get("warehouse")):
        if frappe.db.get_value("Business Unit", name, "unit_type") not in WAREHOUSE_TYPES:
            frappe.throw(_("Структурна одиниця „{0}“ не є складом").format(name))
    department = filters.get("department")
    if department and frappe.db.get_value("Business Unit", department, "unit_type") not in DEPARTMENT_TYPES:
        frappe.throw(_("Структурна одиниця „{0}“ не є підрозділом").format(department))


def normalize(filters, user=None) -> dict:
    """The parameters after the 1C rules: the period is aligned, the manager is fixed, the unavailable options
    are replaced or switched off. Returns a new dict; `filters` is not changed."""
    user = user or frappe.session.user
    result = dict(frappe._dict(filters or {}))

    if not result.get("date_from"):
        result["date_from"] = getdate(nowdate()).replace(day=1)
    if not result.get("date_to"):
        result["date_to"] = nowdate()
    if getdate(result["date_from"]) > getdate(result["date_to"]):
        result["date_to"] = result["date_from"]

    if result.get("counterparty_group"):
        result["counterparty"] = []

    if not _item_groups_only_one(result):
        result["item_variant"] = None
        result["batch"] = None

    roles = _roles(user)
    if not _is_admin(user) and MANAGER_ROLE in roles and SEE_OTHERS_RIGHT not in roles:
        result["responsible"] = _current_employee(user)

    accounting = _setting("accounting_currency")
    if not result.get("display_currency") or (
        result["display_currency"] != accounting and not _enabled("use_multi_currency")
    ):
        result["display_currency"] = accounting

    if not _enabled("use_discount_cards"):
        result["discount_card"] = None

    if not (_is_admin(user) or COST_RIGHT in roles):
        result["show_profit"] = 0
    result["show_profit"] = 1 if result.get("show_profit", 1) not in (0, "0", False, None) else 0
    result["show_vat"] = 0 if result.get("show_vat", 1) in (0, "0", False, None) else 1
    result["include_returns"] = 0 if result.get("include_returns", 1) in (0, "0", False, None) else 1
    return result


def _item_groups_only_one(filters) -> bool:
    items = _as_list(filters.get("item"))
    return len(items) > 0 and len(expand_groups("Item", "parent_item", items)) == 1 and len(items) == 1


def visible_filters(filters=None, user=None) -> list:
    """Fieldnames of the parameters shown to the user."""
    shown = [f["fieldname"] for f in _all_filters()]
    if not _enabled("use_discount_cards"):
        shown.remove("discount_card")
    return shown


def _all_filters():
    from beeone_app.sales.report.sales_report.sales_report import FILTERS

    return FILTERS


def visible_columns(filters, columns) -> list:
    """Columns left after `show_vat` and `show_profit` (applied even when the variant contains them)."""
    hidden = set()
    if not filters.get("show_vat", 1):
        hidden.update(VAT_COLUMNS)
    if not filters.get("show_profit", 1):
        hidden.update(COST_COLUMNS)
    return [c for c in columns if c["fieldname"] not in hidden]


def to_register_filter(filters) -> dict:
    """Sales Register filter of the normalized parameters.

    `dimensions` is a dict by the dimensions of the register (for `sales_register_queries.turnover`); `conditions`
    is the rest (`[field, operator, value]`), the returns exclusion. The period is in `date_from`/`date_to`.
    """
    dimensions = {}
    if filters.get("organization"):
        dimensions["organization"] = _as_list(filters["organization"])

    if filters.get("counterparty_group"):
        counterparties = expand_groups("Counterparty", "parent_counterparty", filters["counterparty_group"])
        dimensions["counterparty"] = counterparties or ["\0"]
    elif filters.get("counterparty"):
        dimensions["counterparty"] = expand_groups("Counterparty", "parent_counterparty", filters["counterparty"])

    items = None
    if filters.get("item"):
        items = set(expand_groups("Item", "parent_item", filters["item"]))
    if filters.get("category"):
        in_category = set(frappe.get_all("Item", filters={"category": filters["category"]}, pluck="name"))
        items = in_category if items is None else items & in_category
    if items is not None:
        dimensions["item"] = sorted(items) or ["\0"]

    if len(dimensions.get("item") or []) == 1 or len(_as_list(filters.get("item"))) == 1:
        for field in ("item_variant", "batch"):
            if filters.get(field):
                dimensions[field] = filters[field]

    check_unit_types(filters)
    if filters.get("warehouse"):
        dimensions["warehouse"] = _as_list(filters["warehouse"])
    for field in ("department", "responsible", "business_line", "customer_order", "discount_card"):
        if filters.get(field):
            dimensions[field] = filters[field]

    conditions = []
    if not filters.get("include_returns", 1):
        conditions.append(["qty", ">=", 0])
        conditions.append(["sales_document_type", "!=", RETURN_DOCUMENT])
    return {
        "dimensions": dimensions,
        "conditions": conditions,
        "date_from": filters.get("date_from"),
        "date_to": filters.get("date_to"),
    }
