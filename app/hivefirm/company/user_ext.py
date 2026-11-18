"""User presentation and server-side application access rules."""
import frappe


def is_admin(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or "Адміністратор" in frappe.get_roles(user)


def access_groups_of(user):
    """Names of the access groups that include the user (groups marked for deletion are skipped)."""
    return frappe.db.sql_list(
        """select g.name from `tabAccess Group` g join `tabAccess Group User` u on u.parent = g.name
        where u.user = %s and u.parenttype = 'Access Group' and ifnull(g.deletion_mark, 0) = 0
        order by g.name""", (user,))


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
        super().validate()
        if self.language and not frappe.db.exists("Language", self.language):
            frappe.throw("Unknown interface language", frappe.ValidationError)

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
