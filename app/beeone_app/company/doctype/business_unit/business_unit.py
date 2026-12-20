"""Business Unit catalog: warehouses, retail stores and departments."""

import json

import frappe
from frappe import _

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.core.choice import choice
from beeone_app.company.utils import is_used, next_code


@choice("Business Unit", "parent_business_unit", message="„{значення}“ не є групою", allow_groups=True)
def parent_business_unit_choice(doc, row=None):
    """The parent can only be a live group, never the unit itself or one of its own subgroups."""
    filters = {"is_group": 1, "deletion_mark": 0}
    excluded = _self_and_descendants(_get(doc, "name"))
    if excluded:
        filters["name"] = ["not in", excluded]
    return filters


def allowed_unit_types():
    """Types offered by the form: a retail store only while the retail option is on."""
    from beeone_app.company.settings import is_enabled

    types = ["warehouse", "department"]
    if is_enabled("use_retail"):
        types.append("retail_store")
    return types


def _get(doc, key):
    return doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)


def _self_and_descendants(name):
    """The record and all units below it (walk down the parent links; the table is small)."""
    if not name:
        return []
    found = [name]
    frontier = [name]
    while frontier:
        children = frappe.get_all(
            "Business Unit", filters={"parent_business_unit": ["in", frontier]}, pluck="name"
        )
        frontier = [c for c in children if c not in found]
        found.extend(frontier)
    return found


def _has_retail_documents(unit):
    for doctype in ("POS Receipt", "Retail Sales Report Doc"):
        for field in ("store", "warehouse"):
            if frappe.db.exists(doctype, {field: unit}):
                return True
    return False


def _has_draft_warehouse_documents(unit):
    checks = (
        ("Warehouse Receipt Order", "warehouse"),
        ("Warehouse Issue Order", "warehouse"),
        ("Purchase Receipt", "warehouse"),
        ("Stock Transfer", "warehouse_from"),
        ("Stock Transfer", "warehouse_to"),
    )
    return any(frappe.db.exists(doctype, {field: unit, "docstatus": 0}) for doctype, field in checks)


def _has_bin_balances(unit):
    """Non-zero balance (signed qty summed over the movements) in any bin of the warehouse."""
    rows = frappe.db.sql(
        """select 1 from `tabStock In Warehouses`
        where warehouse = %s and coalesce(bin, '') != ''
        group by bin, item, item_variant, batch
        having round(sum(qty), 3) != 0 limit 1""",
        (unit,),
    )
    return bool(rows)


def _has_stock_balance(unit):
    """Non-zero balance of the register Stock (receipts minus expenses) in any item position."""
    rows = frappe.db.sql(
        """select 1 from `tabStock`
        where warehouse = %s
        group by organization, item, item_variant, batch
        having round(sum(qty), 3) != 0 limit 1""",
        (unit,),
    )
    return bool(rows)


def _check_can_mark(doc):
    """Mark checks of one unit (0 -> 1); a store and a warehouse keep stock, a department does not."""
    if doc.is_group or doc.unit_type == "department":
        return
    if _has_stock_balance(doc.name):
        frappe.throw(_("За складом „{0}“ є залишки запасів").format(doc.title))


@frappe.whitelist()
def mark_with_children(name):
    """Mark a group and everything below it; return the units that could not be marked, with reasons."""
    frappe.has_permission("Business Unit", "write", throw=True)
    skipped = []
    for unit in _self_and_descendants(name):
        if frappe.db.get_value("Business Unit", unit, "deletion_mark"):
            continue
        savepoint = "mark_business_unit"
        frappe.db.savepoint(savepoint)
        try:
            doc = frappe.get_doc("Business Unit", unit)
            doc.deletion_mark = 1
            doc.save()
        except frappe.ValidationError as ex:
            frappe.db.rollback(save_point=savepoint)
            skipped.append(
                {
                    "name": unit,
                    "title": frappe.db.get_value("Business Unit", unit, "title"),
                    "reason": frappe.clean_html(frappe.as_unicode(ex)) if not getattr(ex, "message", None) else ex.message,
                }
            )
    return skipped


LINK_LIMIT = 20
UNIT_TYPE_TITLES = {"warehouse": "Склад", "retail_store": "Роздрібний магазин", "department": "Підрозділ"}
UNIT_TYPE_FILTERS = (("Склади", "warehouse"), ("Магазини", "retail_store"), ("Підрозділи", "department"))


def _as_list(value):
    if isinstance(value, str):
        value = json.loads(value or "null") if value.strip().startswith(("[", "{")) else [value]
    return list(value or [])


@frappe.whitelist()
def get_quick_filters() -> list[dict]:
    """Quick filters of the list: «Склади» / «Магазини» / «Підрозділи» by unit type."""
    return [{"label": _(label), "filters": {"unit_type": unit_type}} for label, unit_type in UNIT_TYPE_FILTERS]


@frappe.whitelist()
def new_group_defaults() -> dict:
    """Defaults of the command «Створити групу» of the list."""
    return {"is_group": 1}


def _restricted_to():
    """Names a User Permission limits the user to, or None when there is no limit."""
    from frappe.permissions import get_user_permissions

    if frappe.session.user == "Administrator":
        return None
    allowed = [p.get("doc") for p in get_user_permissions().get("Business Unit", [])]
    return allowed or None


def _ancestors(names):
    """Groups above the given units (containers kept visible so the tree does not fall apart)."""
    found = set()
    frontier = set(names)
    while frontier:
        parents = {
            p
            for p in frappe.get_all(
                "Business Unit", filters={"name": ["in", list(frontier)]}, pluck="parent_business_unit"
            )
            if p
        }
        frontier = parents - found
        found |= parents
    return found


@frappe.whitelist()
def get_picker_contents(parent=None, only_groups=0) -> list[dict]:
    """Children of a group (the roots for none): groups first, then elements; marked ones hidden.

    With a User Permission on units the groups above the permitted ones are returned as empty
    containers; the other groups and units are not.
    """
    parent = parent or None
    elements = []
    if not int(only_groups or 0):
        elements = frappe.get_list(
            "Business Unit",
            filters={"parent_business_unit": parent, "is_group": 0, "deletion_mark": 0},
            fields=["name", "title", "unit_type", "is_group", "parent_business_unit"],
            order_by="title asc",
            limit_page_length=0,
        )
    groups = frappe.get_all(
        "Business Unit",
        filters={"parent_business_unit": parent, "is_group": 1, "deletion_mark": 0},
        fields=["name", "title", "unit_type", "is_group", "parent_business_unit"],
        order_by="title asc",
        limit_page_length=0,
    )
    allowed = _restricted_to()
    if allowed is not None:
        visible = set(frappe.get_list("Business Unit", filters={"is_group": 0}, pluck="name", limit_page_length=0))
        containers = _ancestors(visible) | set(allowed)
        groups = [g for g in groups if g.name in containers]
    return groups + elements


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    """Picker query: by title and code; document fields get elements only, the «Група» field
    (filter is_group = 1) groups only; `unit_types` limits the types; marked ones are hidden.
    User Permission is applied by get_list. Description: the Ukrainian name of the type."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = dict(filters or {}) if not isinstance(filters, list) else {}
    unit_types = _as_list(kwargs.get("unit_types") or filters.pop("unit_types", None))
    # the choice filter of a document field (department: {"unit_type": "department"}, a warehouse:
    # {"unit_type": ["in", [...]]}) limits the types too; ignoring it offered warehouses as departments
    unit_type = filters.pop("unit_type", None)
    if isinstance(unit_type, (list, tuple)) and len(unit_type) == 2 and str(unit_type[0]).lower() == "in":
        unit_types = [*unit_types, *_as_list(unit_type[1])] if unit_types else _as_list(unit_type[1])
    elif isinstance(unit_type, str) and unit_type:
        unit_types = [*unit_types, unit_type] if unit_types else [unit_type]
    groups = bool(int(filters.get("is_group") or 0)) or kwargs.get("is_group") in (1, "1", True)
    conditions = {"deletion_mark": 0, "is_group": 1 if groups else 0}
    if unit_types and not groups:
        conditions["unit_type"] = ["in", unit_types]
    txt = (txt or "").strip()
    rows = frappe.get_list(
        "Business Unit",
        filters=conditions,
        or_filters=[["Business Unit", "title", "like", f"%{txt}%"], ["Business Unit", "code", "like", f"%{txt}%"]]
        if txt
        else None,
        fields=["name", "title", "unit_type"],
        order_by="title asc",
        limit_start=int(start or 0),
        limit_page_length=int(page_len or LINK_LIMIT),
    )
    return [(r.name, r.title, _(UNIT_TYPE_TITLES.get(r.unit_type, "")) if r.unit_type else "") for r in rows]


class BusinessUnit(BeeOneCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def onload(self):
        from beeone_app.company.settings import is_enabled

        self.set_onload("use_order_scheme_option", is_enabled("use_order_scheme"))
        self.set_onload("use_storage_bins_option", is_enabled("use_storage_bins"))
        self.set_onload("retail_enabled", is_enabled("use_retail"))

    def validate(self):
        # Before the base class, so the specific message wins over its generic one.
        self._check_predefined()
        self._check_deletion_mark()
        self._check_code()
        self._check_title()
        self._check_parent()
        self._check_is_group()
        self._check_unit_type()
        self._check_retail_store()
        self._check_warehouse_flags()
        self._check_payroll_expense_account()
        super().validate()

    def _check_payroll_expense_account(self):
        """T-3041: the labour cost of a unit goes to 23, 91, 92 or 93 (Інструкція № 291, розд. II, класи 2 і 9)."""
        from beeone_app.payroll.expense_accounts import PAYROLL_EXPENSE_ACCOUNTS

        account = self.payroll_expense_account
        if account and account not in PAYROLL_EXPENSE_ACCOUNTS:
            frappe.throw(_("Рахунок витрат на оплату праці має бути одним із: {0}").format(", ".join(PAYROLL_EXPENSE_ACCOUNTS)))

    def _check_code(self):
        if self.code and frappe.db.exists(self.doctype, {"code": self.code, "name": ["!=", self.name]}):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        filters = {"title": title, "deletion_mark": 0, "name": ["!=", self.name]}
        filters["parent_business_unit"] = self.parent_business_unit or ["is", "not set"]
        if self.deletion_mark or not frappe.db.exists(self.doctype, filters):
            return
        group = _("(корінь)")
        if self.parent_business_unit:
            group = frappe.db.get_value(self.doctype, self.parent_business_unit, "title") or group
        frappe.throw(_("Структурна одиниця „{0}“ уже існує в групі „{1}“").format(title, group))

    def _check_parent(self):
        parent = self.parent_business_unit
        if not parent:
            return
        if parent in _self_and_descendants(self.name if not self.is_new() else None):
            frappe.throw(_("Група не може бути підпорядкована сама собі або власній підгрупі"))
        parent_row = frappe.db.get_value(self.doctype, parent, ["is_group", "title"], as_dict=True)
        if not parent_row or not parent_row.is_group:
            frappe.throw(_("„{0}“ не є групою").format(parent_row.title if parent_row else parent))

    def _check_is_group(self):
        if self.is_new():
            return
        stored = frappe.db.get_value(self.doctype, self.name, "is_group")
        if stored is None or int(stored) == int(self.is_group or 0):
            return
        has_children = frappe.db.exists(self.doctype, {"parent_business_unit": self.name})
        if has_children or is_used(self.doctype, self.name):
            frappe.throw(_("Ознаку „Це група“ змінити не можна: є підпорядковані об'єкти або посилання"))

    def _check_unit_type(self):
        if self.is_group:
            return
        if not self.unit_type:
            frappe.throw(_("Не заповнено поле „Тип“"))
        stored_type = None if self.is_new() else frappe.db.get_value(self.doctype, self.name, "unit_type")
        if self.unit_type == "retail_store" and stored_type != "retail_store":
            if "retail_store" not in allowed_unit_types():
                frappe.throw(_("Тип „Роздрібний магазин“ недоступний: роздрібну торгівлю не ввімкнено"))
        if (
            stored_type
            and stored_type != self.unit_type
            and is_used(self.doctype, self.name)
        ):
            frappe.throw(_("Тип структурної одиниці не можна змінити: за нею є документи або рухи"))

    def _stored(self, *fields):
        if self.is_new():
            return frappe._dict()
        return frappe.db.get_value(self.doctype, self.name, list(fields), as_dict=True) or frappe._dict()

    def _check_retail_store(self):
        if self.is_group or self.unit_type != "retail_store":
            return
        if not self.retail_point_kind:
            frappe.throw(_("Не заповнено поле „Тип торгової точки“"))
        if not self.retail_price_type:
            frappe.throw(_("Не заповнено поле „Вид цін роздрібної торгівлі“"))
        stored = self._stored("retail_price_type", "retail_point_kind", "unit_type")
        if stored.retail_price_type != self.retail_price_type:
            price = frappe.db.get_value(
                "Price Type", self.retail_price_type, ["title", "for_sale", "disabled"], as_dict=True
            )
            if price and price.disabled:
                frappe.throw(_("Елемент „{0}“ позначено на видалення").format(price.title or self.retail_price_type))
            if price and not price.for_sale:
                frappe.throw(_("Вид цін „{0}“ не призначений для продажу").format(price.title or self.retail_price_type))
        if (
            stored.unit_type == "retail_store"
            and stored.retail_point_kind
            and stored.retail_point_kind != self.retail_point_kind
            and _has_retail_documents(self.name)
        ):
            frappe.throw(_("Тип торгової точки не можна змінити: за магазином є документи роздрібу"))

    def _check_warehouse_flags(self):
        if self.is_group or self.unit_type == "department":
            for field, label in (("use_order_scheme", "Ордерна схема складу"), ("use_bins", "Адресне зберігання (комірки)")):
                if self.get(field):
                    frappe.throw(_("Ознака „{0}“ недоступна для підрозділу").format(_(label)))
            return
        stored = self._stored("use_order_scheme", "use_bins")
        if self.use_order_scheme:
            if not self.order_scheme_from:
                frappe.throw(_("Не заповнено поле „Ордерна схема діє з“"))
        if not self.is_new() and int(stored.use_order_scheme or 0) != int(self.use_order_scheme or 0):
            if _has_draft_warehouse_documents(self.name):
                frappe.throw(
                    _("Ордерну схему не можна змінити: за складом є непроведені документи надходження або відвантаження")
                )
        if int(stored.use_bins or 0) and not int(self.use_bins or 0) and _has_bin_balances(self.name):
            frappe.throw(_("Не можна вимкнути адресне зберігання: у комірках складу є залишки"))

    def _check_predefined(self):
        if self.is_new():
            return
        stored = frappe.db.get_value(self.doctype, self.name, ["predefined", "unit_type"], as_dict=True)
        if not stored or not stored.predefined:
            return
        if self.unit_type != stored.unit_type:
            frappe.throw(_("Тип структурної одиниці не можна змінити: за нею є документи або рухи"))
        if self.deletion_mark:
            frappe.throw(_("Предвизначений елемент „{0}“ не можна позначити на видалення").format(self.title))

    def _check_deletion_mark(self):
        """Marking (0 -> 1) is checked; unmarking never is. The predefined case is _check_predefined."""
        if not self.deletion_mark or self.is_new():
            return
        if frappe.db.get_value(self.doctype, self.name, "deletion_mark"):
            return
        _check_can_mark(self)

    def on_trash(self):
        # a predefined unit, a used one and a group with members are never deleted
        if (
            self.predefined
            or is_used(self.doctype, self.name)
            or frappe.db.exists(self.doctype, {"parent_business_unit": self.name})
        ):
            frappe.throw(_("Структурну одиницю „{0}“ не можна видалити: на неї є посилання").format(self.title))
