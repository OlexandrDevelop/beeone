"""Source contract: docs/адміністрування/профілі-доступу.md.

ADM-013: the platform Role Profile of the same name mirrors the roles table;
a changed roles table recalculates the roles of users in groups of the profile.
Effective roles are granted directly through Has Role (never through
User.role_profiles), because the docs leave open whether the platform supports
several Role Profiles per User: no automatic choice is made.
"""
import json
from pathlib import Path
import frappe
from frappe import _
from pypika.functions import Lower
from beeone_app.core.catalog import HiveFirmCatalog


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
        for number, row in enumerate(self.roles or [], 1):
            role_name = row.get('role') if isinstance(row, dict) else row.role
            if role_name in seen:
                frappe.throw(_("Роль „{0}“ уже є в профілі (рядок {1})").format(role_name, number))
            if role_name not in allowed or frappe.db.get_value('Role', role_name, 'disabled'):
                frappe.throw(_("Роль „{0}“ не можна включити до профілю").format(role_name))
            seen.add(role_name)
        seen_kinds = set()
        for number, row in enumerate(self.access_kinds or [], 1):
            kind = row.get('access_kind') if isinstance(row, dict) else row.access_kind
            if kind in seen_kinds:
                frappe.throw(_("Вид доступу „{0}“ уже вказано (рядок {1})").format(kind, number))
            seen_kinds.add(kind)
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

    def on_update(self):
        from beeone_app.administration.doctype.access_group.access_group import _forget_empty

        _forget_empty()  # the access kinds of the profile decide the empty restrictions of the request
        self._sync_role_profile()
        previous = self.get_doc_before_save()
        if previous and _role_names(previous) != _role_names(self):
            recalculate_group_users(self.name)

    def after_rename(self, old, new, merge=False):
        if self.role_profile and frappe.db.exists('Role Profile', self.role_profile):
            if self.role_profile != new:
                frappe.rename_doc('Role Profile', self.role_profile, new, force=True)
            self.db_set('role_profile', new, update_modified=False)

    def _sync_role_profile(self):
        """Create the same-named Role Profile and make its roles equal the table."""
        roles = _role_names(self)
        name = self.role_profile if self.role_profile and frappe.db.exists('Role Profile', self.role_profile) else None
        if name:
            profile = frappe.get_doc('Role Profile', name)
        else:
            profile = frappe.new_doc('Role Profile')
            profile.role_profile = self.name
        if name and _role_names(profile, 'roles') == roles:
            return
        profile.set('roles', [{'role': role} for role in roles])
        profile.flags.ignore_permissions = True
        # The platform may recalculate roles of Role Profile users here; the
        # authoritative recalculation of managed roles is ours (see below).
        profile.save() if name else profile.insert()
        if self.role_profile != profile.name:
            self.db_set('role_profile', profile.name, update_modified=False)
            self.role_profile = profile.name


def _role_names(doc, table='roles'):
    return [r.get('role') if isinstance(r, dict) else r.role for r in (doc.get(table) or [])]


def managed_roles():
    """Roles that belong to at least one profile; all other roles are never touched."""
    return set(frappe.get_all('Access Profile Role', filters={'parenttype': 'Access Profile'}, pluck='role'))


def effective_roles(user):
    """Union of the roles of the profiles of the user's active groups."""
    roles = set()
    groups = frappe.db.sql(
        """select distinct g.profile from `tabAccess Group` g
           join `tabAccess Group User` u on u.parent = g.name and u.parenttype = 'Access Group'
           join `tabAccess Profile` p on p.name = g.profile
           where u.user = %s and coalesce(g.deletion_mark, 0) = 0 and coalesce(p.deletion_mark, 0) = 0""", (user,))
    for (profile,) in groups:
        roles.update(frappe.get_all('Access Profile Role', filters={'parent': profile, 'parenttype': 'Access Profile'}, pluck='role'))
    return roles


def sync_user_roles(user):
    """Set exactly the managed roles of the user, keeping foreign (system) roles."""
    if user in ('Administrator', 'Guest') or not frappe.db.exists('User', user):
        return
    doc = frappe.get_doc('User', user)
    if 'System Manager' in [r.role for r in doc.roles] and not effective_roles(user) & {'System Manager'}:
        # System Manager users are never restricted; their roles are not managed.
        return
    managed = managed_roles()
    wanted = effective_roles(user)
    current = {r.role for r in doc.roles}
    to_add = wanted - current
    to_remove = (current & managed) - wanted
    if not (to_add or to_remove):
        return
    doc.set('roles', [r for r in doc.roles if r.role not in to_remove])
    for role in sorted(to_add):
        doc.append('roles', {'role': role})
    doc.flags.ignore_permissions = True
    doc.save()


def recalculate_group_users(profile):
    """Recalculate roles of every user in groups of the profile; one failure does not stop the rest."""
    users = frappe.db.sql_list(
        """select distinct u.user from `tabAccess Group User` u
           join `tabAccess Group` g on g.name = u.parent and u.parenttype = 'Access Group'
           where g.profile = %s""", (profile,))
    for user in users:
        try:
            sync_user_roles(user)
        except Exception:
            frappe.log_error(frappe.get_traceback(), f'Access profile sync failed for {user}')
