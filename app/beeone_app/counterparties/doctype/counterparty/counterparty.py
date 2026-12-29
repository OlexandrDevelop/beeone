# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty catalog."""

import frappe
from frappe import _

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.counterparties import card_rows, roles, usage
from beeone_app.counterparties.access import allowed_access_groups, can_change_access_group
from beeone_app.counterparties.codes import check_codes, code_warnings, own_organization_of
from beeone_app.counterparties.contact_info import delete_contact_info, save_owner_contact_info
from beeone_app.counterparties.doctype.counterparty.counterparty_form import is_dismissed


class Counterparty(BeeOneCatalog):
    """Hierarchical catalog of counterparties (groups and elements)."""

    @property
    def own_organization(self):
        return own_organization_of(self.name)

    @own_organization.setter
    def own_organization(self, value):
        """Virtual field: a written value is ignored, it is always calculated."""

    # The table parts «Контактні особи» and «Банківські рахунки»: records of their own catalogs shown as rows (card_rows.py)
    @property
    def contact_rows(self):
        return card_rows.rows(self, card_rows.CONTACTS)

    @property
    def account_rows(self):
        return card_rows.rows(self, card_rows.ACCOUNTS)

    @property
    def card_rows_state(self):
        return card_rows.state(self)

    @card_rows_state.setter
    def card_rows_state(self, value):
        """Virtual field: what the form brings back is read from the values of the document by card_rows.collect."""

    def onload(self):
        if not self.is_group:
            self.set_onload("card_rows", card_rows.rights())

    def autoname(self):
        # A code typed by a user without the right is ignored on the first write
        if self.code and not self._can_change_code():
            self.code = None
        if not self.code:
            self.code = self._next_code()
        else:
            self._check_code_unique()
        self.name = self.code

    def validate(self):
        self._check_code()
        self._fill_names()
        self._check_required()
        self._check_hierarchy()
        self._check_branch_code()
        self._check_unmark_under_marked_group()
        self._check_predefined()
        self._check_access_group()
        self._check_responsible()
        self._check_codes()
        self._check_commission_flags()
        card_rows.collect(self)
        super().validate()

    def _check_commission_flags(self):
        """The consignor / commission agent flag cannot be cleared while a live contract of that kind exists."""
        if self.is_new():
            return
        for kind, role in roles.CONTRACT_KIND_ROLES.items():
            field = roles.ROLE_FLAGS[role]
            if self.get(field) or not frappe.db.get_value(self.doctype, self.name, field):
                continue
            if frappe.db.exists(
                "Counterparty Contract", {"counterparty": self.name, "contract_kind": kind, "deletion_mark": 0}
            ):
                frappe.throw(
                    _("За контрагентом є договір „{0}“: ознаку зняти неможливо").format(
                        _(roles.CONTRACT_KIND_LABELS[kind])
                    )
                )

    @staticmethod
    def _can_change_code() -> bool:
        """The right "Зміна коду довідників": the role Адміністратор."""
        return frappe.session.user == "Administrator" or "Адміністратор" in frappe.get_roles()

    def _check_code(self):
        """The code of a saved element changes only with the right; the code stays unique."""
        if self.is_new():
            return
        stored = frappe.db.get_value(self.doctype, self.name, "code")
        if (self.code or "") == (stored or ""):
            return
        if not (self.flags.ignore_permissions or self._can_change_code()) or not self.code:
            self.code = stored
            return
        self._check_code_unique()

    def _check_code_unique(self):
        if frappe.db.exists("Counterparty", {"code": self.code, "name": ["!=", self.name or ""]}):
            frappe.throw(_("Контрагент з кодом „{0}“ уже існує").format(self.code))

    def _fill_names(self):
        """Edge spaces of the name are trimmed; an empty full name takes the name (an element only)."""
        if isinstance(self.counterparty_name, str):
            self.counterparty_name = self.counterparty_name.strip()
        if not self.is_group and not (self.full_name or "").strip():
            self.full_name = self.counterparty_name

    def _check_required(self):
        """Name always; kind and at least one of customer/supplier/other for an element."""
        if not (self.counterparty_name or "").strip():
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if self.is_group:
            return
        if not self.counterparty_kind:
            frappe.throw(_("Не заповнено поле „Вид контрагента“"))
        if not (self.is_customer or self.is_supplier or self.is_other_party):
            frappe.throw(_("Вкажіть, ким є контрагент: покупець, постачальник або інше"))

    def _check_hierarchy(self):
        """is_group is immutable; the parent is a group and the tree has no cycles."""
        if not self.is_new():
            stored = frappe.db.get_value(self.doctype, self.name, "is_group")
            if int(stored or 0) != int(self.is_group or 0):
                frappe.throw(_("Неможливо перетворити групу на елемент і навпаки"))
        parent = self.parent_counterparty
        if not parent:
            return
        if not self.is_new() and parent == self.name:
            frappe.throw(_("Група не може входити в саму себе або в свою підгрупу"))
        parent_group, parent_name = frappe.db.get_value(
            self.doctype, parent, ["is_group", "counterparty_name"]
        ) or (0, parent)
        if not parent_group:
            frappe.throw(_("„{0}“ не є групою контрагентів").format(parent_name))
        if self.is_new():
            return
        # walk up from the new parent: meeting this group means a cycle
        seen = set()
        current = parent
        while current and current not in seen:
            if current == self.name:
                frappe.throw(_("Група не може входити в саму себе або в свою підгрупу"))
            seen.add(current)
            current = frappe.db.get_value(self.doctype, current, "parent_counterparty")

    def _check_branch_code(self):
        code = self.branch_code
        if code and not (len(code) == 4 and code.isascii() and code.isdigit()):
            frappe.throw(_("Код філії має містити 4 цифри"))

    def _check_unmark_under_marked_group(self):
        """An element leaves the deletion mark only after its group does."""
        if self.is_new() or self.is_group or self.deletion_mark or not self.parent_counterparty:
            return
        if not int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0):
            return
        marked, group_name = frappe.db.get_value(
            self.doctype, self.parent_counterparty, ["deletion_mark", "counterparty_name"]
        ) or (0, "")
        if marked:
            frappe.throw(_("Спочатку зніміть позначку з групи „{0}“").format(group_name))

    def before_delete(self):
        self._forbid_delete_predefined()

    def on_trash(self):
        self._forbid_delete_predefined()
        self._forbid_delete_group_with_children()
        self._forbid_delete_used()
        # a deleted counterparty leaves the static segments and loses its contact info
        frappe.db.delete("Counterparty Segment Member", {"counterparty": self.name})
        delete_contact_info("counterparty", self.name)

    def _forbid_delete_group_with_children(self):
        """A group with subordinates (groups or elements, marked ones too) cannot be deleted."""
        if self.is_group and frappe.db.exists(self.doctype, {"parent_counterparty": self.name}):
            frappe.throw(
                _("Група „{0}“ містить елементи — видалення неможливе").format(self.counterparty_name or self.name),
                frappe.LinkExistsError,
            )

    def _forbid_delete_used(self):
        used = usage.counterparty_usage(self.name, limit=1)
        if used:
            frappe.throw(
                _("Контрагент „{0}“ використовується в „{1}“ — видалення неможливе").format(
                    self.counterparty_name or self.name, used[0][0]
                ),
                frappe.LinkExistsError,
            )

    def on_update(self):
        # `contact_info` is a transient set of rows (None keeps the stored rows)
        save_owner_contact_info(self, "counterparty")
        card_rows.write(self)

    def _stored_predefined_id(self):
        if self.is_new():
            return None
        return frappe.db.get_value(self.doctype, self.name, "predefined_id")

    def is_predefined(self) -> bool:
        """Identify the predefined element only by its persistent identifier."""
        return bool(self.get("predefined_id") or self._stored_predefined_id())

    def _forbid_delete_predefined(self):
        if self.is_predefined():
            frappe.throw(_("Елемент, визначений заздалегідь, видаляти заборонено"), title=_("Predefined Element"))

    def _check_predefined(self):
        """Rules of the predefined «Роздрібний покупець»; the name stays editable."""
        if not self.is_predefined():
            return
        if self.get("deletion_mark"):
            frappe.throw(
                _("Елемент, визначений заздалегідь, не можна позначити на видалення"),
                title=_("Predefined Element"),
            )
        if self.counterparty_kind != "individual":
            frappe.throw(
                _("Для елемента „Роздрібний покупець“ вид контрагента — лише „Фізична особа“")
            )
        # edrpou is read-only for the element: a submitted change is not applied
        if not self.is_new():
            self.edrpou = frappe.db.get_value(self.doctype, self.name, "edrpou")

    def _check_codes(self):
        """A2: wrong codes block the save; duplicates and a missing EDRPOU only warn."""
        if self.is_group or self.is_predefined():
            return
        errors = check_codes(self)
        if errors:
            frappe.throw(errors[0])
        for message in code_warnings(self):
            frappe.msgprint(message, indicator="orange", alert=False)

    def _check_access_group(self):
        """The new group is live and allowed to the user; an existing group is changed only with the right."""
        if self.flags.ignore_permissions:
            return
        stored = None if self.is_new() else frappe.db.get_value(self.doctype, self.name, "access_group")
        group = self.get("access_group") or None
        if group == (stored or None):
            return
        if not self.is_new() and not can_change_access_group():
            frappe.throw(_("Немає права змінювати групу доступу контрагента"), frappe.PermissionError)
        if not group:
            return
        allowed = allowed_access_groups()
        marked = frappe.db.get_value("Counterparty Access Group", group, "deletion_mark")
        if marked or (allowed is not None and group not in allowed):
            frappe.throw(_("Група доступу „{0}“ недоступна").format(group))

    def _check_responsible(self):
        """A changed responsible is not dismissed on the write date; stored dismissed values stay."""
        if self.is_group or not self.responsible:
            return
        if not self.is_new() and self.responsible == frappe.db.get_value(self.doctype, self.name, "responsible"):
            return
        if is_dismissed(self.responsible):
            frappe.throw(_("Співробітник „{0}“ звільнений").format(self._employee_name(self.responsible)))

    @staticmethod
    def _employee_name(employee) -> str:
        try:
            return frappe.get_doc("Employee", employee)._short_name()
        except Exception:
            return employee

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        mark = self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()
        if mark is not None:
            # the sales manager / purchaser right is by the author and usage, not by the permlevel
            self.deletion_mark = mark

    def _check_deletion_mark_permission(self):
        """The right "Позначка на видалення" (KNT-052).

        Адміністратор and Керівник always; Менеджер з продажу and Закупівельник only for a counterparty they
        created and that is not used. Frappe silently drops higher-permlevel changes, so the denial is explicit.
        Returns the value to keep when the permlevel check would drop it, else None.
        """
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return None
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        mark = int(self.deletion_mark or 0)
        if mark == before:
            return None
        user_roles = set(frappe.get_roles())
        if user_roles & {"Адміністратор", "Керівник"}:
            return None
        if user_roles & {"Менеджер з продажу", "Закупівельник"} and (
            self.is_new() or (self.owner == frappe.session.user and not usage.counterparty_usage(self.name, limit=1))
        ):
            return mark
        frappe.throw(_("Немає права позначати контрагента на видалення"), frappe.PermissionError)

    @staticmethod
    def _next_code() -> str:
        # Codes are zero-padded numeric strings of equal length, so the lexical
        # order of the column equals the numeric order.
        existing = frappe.get_all(
            "Counterparty",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last = existing[0].get("code") if existing else None
        return f"{int(last or 0) + 1:011d}"
