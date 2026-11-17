# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Lead Stage Register (CRM-004)."""

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
    from frappe.utils import now_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    now_datetime = lambda: None

    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                for k, v in d.items():
                    setattr(self, k, v)

        def get(self, key, default=None):
            return getattr(self, key, default)


class LeadStageRegister(Document):
    """Періодичний (секунда) службовий регістр відомостей «Етапи продажів лідів».

    Записи створює система при зміні етапу, відповідального, суми чи стану ліда.
    Запис не змінюється й не видаляється (аудит); видалення ліда прибирає його
    записи разом із ним.
    """

    def before_insert(self):
        if not self.get("period") and frappe:
            self.period = now_datetime()

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        if not self.is_new_entry():
            self._throw(_("Запис регістру етапів не можна змінювати"))
        for field, label in (("lead", _("Lead")), ("stage", _("Stage"))):
            if not self.get(field):
                self._throw(_("{0} є обов'язковим").format(label))

    def is_new_entry(self):
        if hasattr(self, "is_new"):
            return self.is_new()
        return True

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if not frappe:
            return
        # Deleting the register entries is allowed only as part of deleting the lead.
        if not frappe.flags.get("lead_stage_register_cascade"):
            self._throw(_("Запис регістру етапів не можна видаляти"))

    def _throw(self, msg):
        if frappe:
            frappe.throw(msg, title=_("Lead Stage Register"))
        raise ValueError(msg)
