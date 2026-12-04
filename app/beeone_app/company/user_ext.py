"""User presentation and server-side application access rules."""
import re

import frappe
from frappe.utils import validate_email_address

from beeone_app.company import user_roles

ADMIN_ROLE = "Адміністратор"
PHONE_RE = re.compile(r"^\+380\d{9}$")


def is_admin(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or "Адміністратор" in frappe.get_roles(user)


def access_groups_of(user):
    """Names of the access groups that include the user (groups marked for deletion are skipped)."""
    return frappe.db.sql_list(
        """select g.name from `tabAccess Group` g join `tabAccess Group User` u on u.parent = g.name
        where u.user = %s and u.parenttype = 'Access Group' and coalesce(g.deletion_mark, 0) = 0
        order by g.name""", (user,))


def other_active_admins(exclude):
    """Enabled non-system users with the administrator role, except `exclude`."""
    return frappe.db.sql_list(
        """select u.name from `tabUser` u join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
        where r.role = %s and u.enabled = 1 and u.name not in ('Administrator', 'Guest', %s) limit 1""",
        (ADMIN_ROLE, exclude or ""))


class User:
    @property
    def access_groups_display(self):
        return ", ".join(access_groups_of(self.name)) if self.name and not self.is_new() else ""

    def on_update(self):
        super().on_update()
        previous = self.get_doc_before_save()
        if not self.enabled and previous and previous.enabled:
            frappe.sessions.clear_sessions(self.name, force=True)

    def has_permission(self, permtype="read", *, debug=False, user=None):
        user = user or frappe.session.user
        if self.flags.ignore_permissions or user == "Administrator":
            return True
        if self.name in ("Administrator", "Guest"):
            return False
        if permtype in ("read", "select"):
            return super().has_permission(permtype, debug=debug, user=user)
        if is_admin(user):
            return True
        return permtype == "write" and self.name == user

    def get_permlevel_access(self, permission_type="write"):
        if is_admin() or self.name == frappe.session.user:
            return [0, 1]
        return [0]

    def validate_higher_perm_levels(self):
        # Reject before Frappe silently resets unauthorized field changes.
        if not self.flags.ignore_permissions and not is_admin() and not self.is_new():
            previous = self.get_doc_before_save()
            if previous:
                for field in self.meta.fields:
                    if field.fieldtype in frappe.model.no_value_fields:
                        continue
                    if field.fieldname not in ("mobile_no", "language", "new_password"):
                        old, new = previous.get(field.fieldname), self.get(field.fieldname)
                        if field.fieldtype in ("Table", "Table MultiSelect"):
                            old = [row.as_dict() for row in old or []]
                            new = [row.as_dict() for row in new or []]
                        if old != new:
                            frappe.throw("Only your phone, language and password may be changed", frappe.PermissionError)
        return super().validate_higher_perm_levels()

    def validate(self):
        self.check_email()
        self.check_names()
        self.check_phone()
        self.check_language()
        self.check_employee()
        self.check_disable()
        user_roles.check_roles(self)
        super().validate()

    def on_trash(self):
        user_roles.check_deletable(self)
        super().on_trash()

    def check_email(self):
        email = (self.email or "").strip().lower()
        if not email or not validate_email_address(email):
            frappe.throw(f"Некоректна адреса електронної пошти „{self.email or ''}“")
        self.email = email
        if frappe.db.sql("select name from `tabUser` where lower(email) = %s and name != %s limit 1", (email, self.name or "")):
            frappe.throw(f"Користувач з поштою „{email}“ уже існує")

    def check_names(self):
        for field, label in (("last_name", "Прізвище"), ("first_name", "Ім'я")):
            if not (self.get(field) or "").strip():
                frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

    def check_phone(self):
        phone = self.mobile_no
        if phone and not PHONE_RE.match(phone):
            frappe.throw(f"Некоректний номер телефону „{phone}“")

    def check_language(self):
        if self.language and not frappe.db.exists("Language", self.language):
            frappe.throw(f"Мова „{self.language}“ не встановлена")

    def check_employee(self):
        if not self.employee:
            return
        other = frappe.db.get_value("User", {"employee": self.employee, "name": ["!=", self.name or ""]}, "name")
        if other:
            title = frappe.db.get_value("Employee", self.employee, "title") or self.employee
            frappe.throw(f"Співробітник „{title}“ уже пов'язаний з користувачем „{other}“")

    def check_disable(self):
        previous = None if self.is_new() else self.get_doc_before_save()
        if self.enabled or not previous or not previous.enabled:
            return
        if self.name == frappe.session.user:
            frappe.throw("Не можна вимкнути себе")
        if ADMIN_ROLE in [row.role for row in previous.get("roles") or []] and not other_active_admins(self.name):
            frappe.throw("Не можна вимкнути останнього адміністратора")

    def set_full_name(self):
        self.full_name = " ".join(part.strip() for part in (self.last_name, self.first_name, self.middle_name) if part and part.strip())


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def user_query(doctype, txt, searchfield, start, page_len, filters):
    # Only the fixed selection projection may bypass private-field filter checks.
    # Permission is checked first; callers cannot choose fields or SQL fragments.
    frappe.has_permission("User", "read", throw=True)
    return frappe.get_all("User", filters={"enabled": 1, "name": ["not in", ["Administrator", "Guest"]]},
                          or_filters={field: ["like", f"%{txt}%"] for field in ("full_name", "email", "username")},
                          fields=["name", "full_name"], order_by="full_name", start=start, page_length=page_len, as_list=True)


# --- KOM-160: forms ---------------------------------------------------------

DEFAULT_FIELDS = ("organization", "warehouse", "department", "cash_box", "bank_account")
SETTINGS_FIELDS = (*DEFAULT_FIELDS, "sale_price_type", "purchase_price_type")
SETTINGS_PREFIX = "ud_"
LIST_COLUMNS = ("full_name", "email", "employee", "enabled", "access_groups_display")


def list_defaults():
    """List form: only active users by default, ordered by full name."""
    return {"filters": [["User", "enabled", "=", 1]], "order_by": "full_name asc", "columns": list(LIST_COLUMNS)}


def ensure_user_tabs():
    """Idempotent: tabs «Основне», «Налаштування», «Доступ» and the editable fields of the settings tab."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    meta = frappe.get_meta("User")
    # the fields stand one after another under their tab: without insert_after they went to the top of the form,
    # before every tab (user 2026-11-23: «де мені виставити організацію, підрозділ … для користувача?»)
    links = _settings_links()
    settings, after = [], "settings_tab_kom"
    for f, opts in links:
        settings.append(dict(fieldname=SETTINGS_PREFIX + f, label=meta_label(f), fieldtype="Link", options=opts,
                             is_virtual=1, insert_after=after))
        after = SETTINGS_PREFIX + f
    create_custom_fields({"User": [
        dict(fieldname="main_tab_kom", label="Основне", fieldtype="Tab Break", insert_after="user_image" if meta.get_field("user_image") else "email"),
        # not «Налаштування»: the platform has a tab of that name in the user form too
        dict(fieldname="settings_tab_kom", label="Значення за замовчуванням", fieldtype="Tab Break", insert_after="comment"),
        *settings,
        dict(fieldname="access_tab_kom", label="Доступ", fieldtype="Tab Break", insert_after=after),
    ]})
    frappe.clear_cache(doctype="User")


def _settings_links():
    meta = frappe.get_meta("User Default")
    return [(f, meta.get_field(f).options) for f in SETTINGS_FIELDS if meta.get_field(f)]


def meta_label(fieldname):
    return frappe.get_meta("User Default").get_field(fieldname).label


@frappe.whitelist()
def get_user_defaults_tab(user):
    """Values of the «Налаштування» tab: the User Default record of the user."""
    if not frappe.has_permission("User", "read", user, throw=False) and user != frappe.session.user:
        frappe.throw("Not permitted", frappe.PermissionError)
    values = frappe.db.get_value("User Default", user, list(SETTINGS_FIELDS), as_dict=True) if frappe.db.exists("User Default", user) else {}
    return {field: (values or {}).get(field) for field in SETTINGS_FIELDS}


@frappe.whitelist()
def save_user_defaults_tab(user, values):
    """Saving the tab writes the User Default of the user (permissions are those of User Default, KOM-164)."""
    values = frappe.parse_json(values) or {}
    data = {field: values.get(field) or None for field in SETTINGS_FIELDS if field in values}
    if frappe.db.exists("User Default", user):
        doc = frappe.get_doc("User Default", user)
        doc.update(data)
    else:
        doc = frappe.get_doc({"doctype": "User Default", "user": user, **data})
    doc.save()
    return get_user_defaults_tab(user)


def _settings_property(field):
    def getter(self):
        values = self.__dict__.get("_user_defaults_cache")
        if values is None:
            values = {}
            if self.name and not self.is_new():
                values = frappe.db.get_value("User Default", self.name, list(SETTINGS_FIELDS), as_dict=True) or {}
            self.__dict__["_user_defaults_cache"] = values
        return values.get(field)

    def setter(self, value):
        """Virtual field: a written value is ignored, the tab saves through save_user_defaults_tab."""

    return property(getter, setter)


# Frappe would evaluate `options` of a virtual field as an expression unless the controller has a property.
for _field in SETTINGS_FIELDS:
    setattr(User, SETTINGS_PREFIX + _field, _settings_property(_field))
