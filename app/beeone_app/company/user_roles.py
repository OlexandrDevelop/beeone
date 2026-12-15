"""User roles come only from access group profiles (KOM-159).

Source: docs/компанія/користувачі.md (Ролі (ефективні), ТЧ «Ролі», Перевірки при записі, Права).
"""
import frappe

NO_ACCESS_MESSAGE = "Для вас не налаштовано доступ. Зверніться до адміністратора"
ROLES_MESSAGE = "Ролі призначаються через групи доступу"
SYSTEM_USERS = ("Administrator", "Guest")


def _groups_of(user):
    from beeone_app.company.user_ext import access_groups_of

    return access_groups_of(user)


def allowed_roles(user) -> set[str]:
    """Union of the roles of the profiles of the user's access groups."""
    groups = _groups_of(user)
    if not groups:
        return set()
    return set(frappe.db.sql_list(
        """select distinct r.role from `tabAccess Group` g
        join `tabAccess Profile Role` r on r.parent = g.profile and r.parenttype = 'Access Profile'
        where g.name in %s""", (tuple(groups),)))


def profile_roles() -> set[str]:
    """Roles that belong to at least one access profile (the rest are service/system roles)."""
    return set(frappe.db.sql_list("select distinct role from `tabAccess Profile Role` where parenttype = 'Access Profile'"))


def is_system_admin(user=None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator" or "System Manager" in frappe.get_roles(user)


def _bypass() -> bool:
    flags = frappe.flags
    return bool(flags.get("in_access_sync") or flags.get("in_install") or flags.get("in_patch") or is_system_admin())


def check_roles(doc):
    """Reject direct role changes and roles outside the profiles of the user's groups."""
    if _bypass() or doc.name in SYSTEM_USERS:
        return
    previous = None if doc.is_new() else doc.get_doc_before_save()
    before = {row.role for row in (previous.get("roles") if previous else None) or []}
    after = {row.role for row in doc.get("roles") or []}
    if previous and before == after:
        # the roles are not touched (a password set by the reset link, the name, the language): nothing to check — the
        # owner of a new cloud site has System Manager given directly and sets the password as Guest
        return
    allowed = None
    if before != after:
        allowed = allowed_roles(doc.name)
        if any(role not in allowed for role in before ^ after):
            frappe.throw(ROLES_MESSAGE, frappe.PermissionError)
    allowed = allowed_roles(doc.name) if allowed is None else allowed
    known = profile_roles()
    for row in doc.get("roles") or []:
        if row.role in known and row.role not in allowed:
            frappe.throw(f"Роль „{row.role}“ не належить жодному профілю груп доступу користувача")


def _app_doctypes():
    modules = frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")
    return frappe.get_all("DocType", filters={"module": ["in", modules], "istable": 0, "issingle": 0, "is_virtual": 0}, pluck="name")


def has_created_records(user) -> bool:
    for doctype in _app_doctypes():
        if not frappe.db.table_exists(doctype):
            continue
        for field in ("owner", "modified_by"):
            if frappe.get_all(doctype, filters={field: user}, limit=1, ignore_permissions=True):
                return True
    return False


def check_deletable(doc):
    if doc.name in SYSTEM_USERS:
        frappe.throw(f"Системного користувача „{doc.name}“ не можна видалити")
    if has_created_records(doc.name):
        frappe.throw(f"Користувача „{doc.name}“ не можна видалити: є документи й записи, створені ним. Вимкніть його")
    if not (frappe.session.user == "Administrator" or "Адміністратор" in frappe.get_roles()):
        frappe.throw("Видаляти користувачів може лише Адміністратор", frappe.PermissionError)


def boot(bootinfo):
    """Company options plus the message for a user without any access group."""
    from beeone_app.company.settings import boot_options

    boot_options(bootinfo)
    from beeone_app.company.fop_mode import boot as fop_boot

    fop_boot(bootinfo)
    user = frappe.session.user
    if user not in SYSTEM_USERS and not _groups_of(user):
        bootinfo["no_access_message"] = NO_ACCESS_MESSAGE


def ensure_roles_not_copied():
    """The roles table is not copied with the user (idempotent)."""
    from beeone_app.company.doctype.currency import _set_property

    _set_property("User", "roles", "no_copy", 1, "Check")
