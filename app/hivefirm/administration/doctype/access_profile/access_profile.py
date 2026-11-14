"""Source contract: docs/адміністрування/профілі-доступу.md.

Role Profile synchronization and group recalculation remain separate ADM-013
work; this controller must never claim to grant effective roles by itself.
"""
import json
from pathlib import Path
import frappe
from frappe import _
from pypika.functions import Lower
from hivefirm.core.catalog import HiveFirmCatalog


class AccessProfile(HiveFirmCatalog):
    def before_validate(self):
        previous = self.get_doc_before_save()
        if not (frappe.flags.in_install or frappe.flags.in_patch):
            for field, default in [('is_supplied', 0), ('supplied_id', None), ('role_profile', None)]:
                self.set(field, previous.get(field) if previous else default)

    def autoname(self):
        self.name = (self.profile_name or '').strip()

    def validate(self):
        super().validate()
        self.profile_name = (self.profile_name or '').strip()
        if not self.profile_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        table = frappe.qb.DocType('Access Profile')
        duplicate = frappe.qb.from_(table).select(table.name).where(Lower(table.profile_name) == self.profile_name.lower()).where(table.name != (self.name or '')).run()
        if duplicate:
            frappe.throw(_("Профіль „{0}“ уже існує").format(self.profile_name))
        if not self.roles:
            frappe.throw(_("У профілі не вказано жодної ролі"))
        allowed = set()
        for path in Path(__file__).parents[3].glob('*/doctype/*/*.json'):
            metadata = json.loads(path.read_text())
            allowed.update(p['role'] for p in metadata.get('permissions', []))
        allowed.difference_update({'System Manager', 'Guest', 'All', 'Administrator'})
        if self.supplied_id == 'administrator':
            allowed.add('System Manager')
        seen = set()
        for row in self.roles:
            if row.role in seen:
                frappe.throw(_("Роль „{0}“ уже є в профілі").format(row.role))
            if row.role not in allowed or frappe.db.get_value('Role', row.role, 'disabled'):
                frappe.throw(_("Роль „{0}“ не можна включити до профілю").format(row.role))
            seen.add(row.role)
        kinds = [row.access_kind for row in self.access_kinds]
        if len(kinds) != len(set(kinds)):
            frappe.throw(_("Вид доступу вже вказано"))
        previous = self.get_doc_before_save()
        if previous and previous.is_supplied and previous.profile_name != self.profile_name:
            frappe.throw(_("Найменування постачуваного профілю змінювати не можна"))
        if previous and previous.supplied_id == 'administrator':
            before = [(r.role) for r in previous.roles]
            after = [(r.role) for r in self.roles]
            old_kinds = [(r.access_kind, r.all_allowed) for r in previous.access_kinds]
            new_kinds = [(r.access_kind, r.all_allowed) for r in self.access_kinds]
            if before != after or old_kinds != new_kinds:
                frappe.throw(_("Склад профілю „Адміністратор“ змінювати не можна"))
        if self.supplied_id == 'administrator' and self.deletion_mark:
            frappe.throw(_("Профіль „Адміністратор“ не можна позначити на видалення"))
