# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry (KOM-021): structure; numbering and author (KOM-190).

Behaviour, checks, movements and print are added by later tasks (KOM-191…KOM-219).
Source: docs/компанія/введення-початкових-залишків.md (Нумерація і дата).
"""

import frappe

from beeone_app.company.doctype.opening_balance_entry.opening_balance_checks import (
    check_before_cancel,
    check_before_submit,
    check_inventory_on_save,
    check_on_validate,
)
from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import (
    MANAGEMENT_ENTRY,
    build_management_entries,
    ensure_management_register,
)
from beeone_app.company.doctype.opening_balance_entry.opening_balance_posting import (
    capture_future_keys,
    check_captured,
    ensure_movement_registers,
    make_movements,
)
from beeone_app.company.settings import posted_edit_allowed
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Opening Balance Entry"
DEFAULT_PREFIX = "ПЗ"
SCOPE_FIELD = "organization"

# kind -> (title, option of BeeOne Settings that enables the section)
OPTIONAL_KINDS = {
    "advance_holders": ("Підзвітні особи", "use_advance_holders"),
    "payroll_settlements": ("Розрахунки з персоналом", "use_payroll"),
    "fixed_assets": ("Майно", "use_fixed_assets"),
    "commission_out": ("Запаси на комісії, передані", "use_commission_out"),
    "commission_in": ("Запаси на комісії, прийняті", "use_commission_in"),
}


def on_doctype_update():
    ensure_movement_registers()
    ensure_management_register()


def _rule_values(**extra):
    return {
        "doctype": "Numbering Setting",
        "ref_doctype": DOCTYPE,
        "prefix": DEFAULT_PREFIX,
        "digits": 8,
        "reset": "never",
        "separator": "-",
        "scope_chars": 0,
        "scope_field": SCOPE_FIELD,
        **extra,
    }


def ensure_numbering():
    """The numbering rule of the document («ПЗ», per organization, never reset); idempotent, keeps an existing rule.

    Called from after_install and after_migrate.
    """
    if not frappe.db.exists("DocType", DOCTYPE):
        return
    if frappe.db.get_value("DocType", DOCTYPE, "autoname") != "numbering":
        # Numbering Setting accepts only kinds named by numbering rules
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter

        make_property_setter(DOCTYPE, None, "autoname", "numbering", "Data", for_doctype=True)
        frappe.clear_cache(doctype=DOCTYPE)
    if frappe.db.exists("Numbering Setting", {"ref_doctype": DOCTYPE}):
        return
    # the lowercase `reset` options of HiveFirm must be in force before the rule is validated (install order)
    from beeone_app.company.doctype.numbering_setting.numbering_setting import ensure_fields

    ensure_fields()
    frappe.get_doc(_rule_values(scope="")).insert(ignore_permissions=True)


def _ensure_organization_rule(organization):
    """The counter is kept per organization: a rule scoped to the organization, copied from the general one."""
    if not organization or frappe.db.exists("Numbering Setting", {"ref_doctype": DOCTYPE, "scope": organization}):
        return
    general = frappe.db.get_value(
        "Numbering Setting",
        {"ref_doctype": DOCTYPE, "scope": ["in", ["", None]]},
        ["prefix", "digits", "reset", "separator"],
        as_dict=True,
    )
    values = _rule_values(scope=organization)
    if general:
        values.update({key: value for key, value in general.items() if value is not None})
    frappe.get_doc(values).insert(ignore_permissions=True)


class OpeningBalanceEntry(HiveFirmDocument):
    def autoname(self):
        ensure_numbering()
        _ensure_organization_rule(self.get("organization"))
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        check_on_validate(self)
        self.check_number_unique()
        self.check_kind_not_changed()
        self.check_kind_available()
        check_inventory_on_save(self)

    def before_submit(self):
        ensure_movement_registers()
        ensure_management_register()
        check_before_submit(self)

    def make_movements(self):
        movements = make_movements(self)
        movements[MANAGEMENT_ENTRY] = build_management_entries(self)  # KOM-213
        return movements

    def unpost_movements(self):
        """Unposting: the movements are removed, then the later balances of the changed keys are controlled (KOM-214)."""
        captured = capture_future_keys(self)
        super().unpost_movements()
        check_captured(captured)

    def repost(self):
        """Editing in place: the movements are replaced in one step; a decrease that makes a later balance negative is refused."""
        captured = capture_future_keys(self)
        super().repost()
        check_captured(captured)

    def save(self, *args, **kwargs):
        """KOM-214 (П17): a posted document is edited in place only when `allow_posted_edit` is on.

        A change of the comment alone is not an edit of the movements: it is written without reposting, whatever the option.
        """
        if self.docstatus == 1 and not self.is_new() and self.name:
            changed = self._changed_fields()
            if changed == {"comment"}:
                self.flags.ignore_repost = True
                self.flags.ignore_validate_update_after_submit = True
            elif changed and not posted_edit_allowed():
                frappe.throw("Редагування проведених документів вимкнено в налаштуваннях обліку")
        return super().save(*args, **kwargs)

    def _changed_fields(self) -> set:
        """Names of the fields and tables that differ from the stored document (system fields are ignored)."""
        stored = frappe.get_doc(self.doctype, self.name)
        skip = {"modified", "modified_by", "creation", "owner", "docstatus", "idx", "parent", "parenttype", "parentfield"}
        changed = set()
        for df in self.meta.fields:
            if df.fieldtype in frappe.model.no_value_fields and df.fieldtype not in frappe.model.table_fields:
                continue
            if df.fieldtype in frappe.model.table_fields:
                rows = lambda doc: [  # noqa: E731
                    {k: v for k, v in row.get_valid_dict(convert_dates_to_str=True).items() if k not in skip and k != "name"}
                    for row in doc.get(df.fieldname) or []
                ]
                if rows(self) != rows(stored):
                    changed.add(df.fieldname)
            elif self.get_valid_dict(convert_dates_to_str=True).get(df.fieldname) != stored.get_valid_dict(
                convert_dates_to_str=True
            ).get(df.fieldname):
                changed.add(df.fieldname)
        return changed

    def before_cancel(self):
        check_before_cancel(self)

    def check_kind_available(self):
        """KOM-192: the kind is available only when the option of its section is on (server check)."""
        from beeone_app.company.settings import get_setting

        title, option = OPTIONAL_KINDS.get(self.operation_kind, (None, None))
        if option and not get_setting(option):
            label = frappe.get_meta("BeeOne Settings").get_field(option).label
            frappe.throw(f"Вид операції «{title}» недоступний: вимкнено опцію «{label}»")

    def check_kind_not_changed(self):
        """KOM-192: the kind is read-only after the first posting."""
        if self.is_new() or not self.docstatus:
            return
        previous = frappe.db.get_value(self.doctype, self.name, "operation_kind")
        if previous and previous != self.operation_kind:
            frappe.throw("Вид операції не можна змінити після проведення")

    def check_number_unique(self):
        """The number is unique within the organization and the year of the document date."""
        if self.is_new() or not self.name:
            return
        year = str(self.posting_date or "")[:4]
        duplicate = frappe.get_all(
            DOCTYPE,
            filters={
                "name": self.name,
                "organization": self.organization,
                "posting_date": ["between", [f"{year}-01-01", f"{year}-12-31"]],
                "creation": ["!=", self.creation],
            },
            limit=1,
            ignore_permissions=True,
        )
        if duplicate:
            frappe.throw(f"Документ з номером «{self.name}» уже існує")
