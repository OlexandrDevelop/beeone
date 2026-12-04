# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Work Kind catalog (ROB-004)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog


class WorkKind(HiveFirmCatalog):
    """Hierarchical catalog of work kinds for employee time tracking."""

    def autoname(self):
        if not self.code:
            self.assign_code()
        if not self.name:
            self.name = self.code

    def before_insert(self):
        if not self.code:
            self.assign_code()
        if not self.name:
            self.name = self.code

    def validate(self):
        super().validate()
        self.validate_mandatory()
        self.assign_code()
        self.validate_code()
        self.validate_billable_and_item()
        self.validate_group_immutability()
        self.validate_hierarchy()
        self.validate_unique_title()

    def assign_code(self):
        if not self.code and frappe:
            existing = frappe.get_all(
                "Work Kind",
                filters={"code": ["is", "set"]},
                fields=["code"],
                order_by="code desc",
                limit_page_length=100,
            )
            max_num = 0
            for row in existing:
                c = row.get("code")
                if c and str(c).isdigit():
                    num = int(c)
                    if num > max_num:
                        max_num = num
            self.code = f"{max_num + 1:09d}"
        elif not self.code:
            self.code = "000000001"

    def validate_mandatory(self):
        if not self.get("title") or not str(self.get("title")).strip():
            msg = _("Не заповнено найменування")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Work Kind"))
            raise ValueError(msg)

    def validate_code(self):
        if self.code and len(self.code) > 9:
            msg = _("Код не може бути довшим за 9 символів")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Work Kind"))
            raise ValueError(msg)

    def validate_billable_and_item(self):
        if self.is_group:
            self.is_billable = 0
            self.item = None
        else:
            if self.is_billable is None:
                self.is_billable = 1

        if self.item and frappe:
            if not frappe.db.exists("DocType", "Item"):
                return
            item_meta = frappe.get_meta("Item")
            fields_to_fetch = [
                f.fieldname
                for f in item_meta.fields
                if f.fieldname in ("item_type", "type", "is_service", "is_group", "deletion_mark", "title")
            ]
            if not fields_to_fetch:
                return

            item_data = frappe.db.get_value(
                "Item",
                self.item,
                fields_to_fetch,
                as_dict=True,
            )
            if not item_data:
                return

            if item_data.get("deletion_mark"):
                frappe.throw(
                    _("Номенклатура «{0}» позначена на видалення").format(self.item),
                    frappe.ValidationError,
                )
            if item_data.get("is_group"):
                frappe.throw(
                    _("Номенклатура «{0}» є групою").format(self.item),
                    frappe.ValidationError,
                )

            if "is_service" in item_data and not item_data.get("is_service"):
                frappe.throw(
                    _("Номенклатура «{0}» не є послугою/роботою").format(self.item),
                    frappe.ValidationError,
                )

            for type_field in ("item_type", "type"):
                if type_field in item_data and item_data.get(type_field) is not None:
                    val = str(item_data.get(type_field)).lower().strip()
                    allowed_types = ("service", "work", "послуга", "робота")
                    if val not in allowed_types:
                        frappe.throw(
                            _("Номенклатура «{0}» не є послугою/роботою").format(self.item),
                            frappe.ValidationError,
                        )

    def validate_group_immutability(self):
        if not self.is_new() and frappe and self.name:
            old_is_group = frappe.db.get_value("Work Kind", self.name, "is_group")
            if old_is_group is not None and int(self.is_group or 0) != int(old_is_group or 0):
                frappe.throw(
                    _("Не можна змінювати ознаку групи після збереження"),
                    frappe.ValidationError,
                )

    def validate_hierarchy(self):
        if not self.parent_work_kind or not frappe:
            return

        if self.name and self.parent_work_kind == self.name:
            frappe.throw(
                _("Неможливо вкласти групу в саму себе"),
                frappe.ValidationError,
            )

        parent_data = frappe.db.get_value(
            "Work Kind",
            self.parent_work_kind,
            ["name", "is_group", "parent_work_kind"],
            as_dict=True,
        )
        if not parent_data:
            return

        if not parent_data.get("is_group"):
            frappe.throw(
                _("Вибраний батьківський елемент не є групою"),
                frappe.ValidationError,
            )

        # Traverse ancestors to detect cycles and calculate group depth
        curr = self.parent_work_kind
        visited = {self.name} if self.name else set()
        ancestor_group_count = 0

        while curr:
            if curr in visited:
                frappe.throw(
                    _("Неможливо створити циклічну залежність або вкласти групу в саму себе"),
                    frappe.ValidationError,
                )
            visited.add(curr)
            ancestor = frappe.db.get_value(
                "Work Kind",
                curr,
                ["parent_work_kind", "is_group"],
                as_dict=True,
            )
            if not ancestor:
                break
            if ancestor.get("is_group"):
                ancestor_group_count += 1
            curr = ancestor.get("parent_work_kind")

        if self.is_group:
            child_depth = 0
            if self.name and not self.is_new():
                child_depth = self._get_max_child_group_depth(self.name)

            total_depth = 1 + ancestor_group_count + child_depth
            if total_depth > 3:
                frappe.throw(
                    _("Перевищено глибину груп"),
                    frappe.ValidationError,
                )

    def _get_max_child_group_depth(self, node_name):
        if not frappe:
            return 0
        child_groups = frappe.get_all(
            "Work Kind",
            filters={"parent_work_kind": node_name, "is_group": 1},
            pluck="name",
        )
        if not child_groups:
            return 0
        return 1 + max(self._get_max_child_group_depth(child) for child in child_groups)

    def validate_unique_title(self):
        if not self.title or not frappe or self.deletion_mark:
            return
        title = self.title.strip()
        table = frappe.qb.DocType("Work Kind")
        query = (
            frappe.qb.from_(table)
            .select(table.name)
            .where(table.title == title)
            .where(table.deletion_mark == 0)
        )
        if self.name:
            query = query.where(table.name != self.name)

        if self.parent_work_kind:
            query = query.where(table.parent_work_kind == self.parent_work_kind)
        else:
            query = query.where(
                (table.parent_work_kind.isnull()) | (table.parent_work_kind == "")
            )

        existing = query.limit(1).run(pluck=True)
        if existing:
            frappe.throw(
                _("Вид робіт «{0}» уже існує в групі").format(title),
                frappe.ValidationError,
                title=_("Work Kind"),
            )
