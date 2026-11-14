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
        for row in (self.roles or []):
            role_name = row.get('role') if isinstance(row, dict) else row.role
            if role_name in seen:
                frappe.throw(_("Роль „{0}“ уже є в профілі").format(role_name))
            if role_name not in allowed or frappe.db.get_value('Role', role_name, 'disabled'):
                frappe.throw(_("Роль „{0}“ не можна включити до профілю").format(role_name))
            seen.add(role_name)
        kinds = [(row.get('access_kind') if isinstance(row, dict) else row.access_kind) for row in (self.access_kinds or [])]
        if len(kinds) != len(set(kinds)):
            frappe.throw(_("Вид доступу вже вказано"))
        previous = self.get_doc_before_save()
        if previous and previous.is_supplied and previous.profile_name != self.profile_name:
            frappe.throw(_("Найменування постачуваного профілю змінювати не можна"))
        if previous and previous.supplied_id == 'administrator':
            before = [(r.get('role') if isinstance(r, dict) else r.role) for r in (previous.roles or [])]
            after = [(r.get('role') if isinstance(r, dict) else r.role) for r in (self.roles or [])]
            old_kinds = [((r.get('access_kind') if isinstance(r, dict) else r.access_kind), (r.get('all_allowed') if isinstance(r, dict) else r.all_allowed)) for r in (previous.access_kinds or [])]
            new_kinds = [((r.get('access_kind') if isinstance(r, dict) else r.access_kind), (r.get('all_allowed') if isinstance(r, dict) else r.all_allowed)) for r in (self.access_kinds or [])]
            if before != after or old_kinds != new_kinds:
                frappe.throw(_("Склад профілю „Адміністратор“ змінювати не можна"))
        if self.supplied_id == 'administrator' and self.deletion_mark:
            frappe.throw(_("Профіль „Адміністратор“ не можна позначити на видалення"))
