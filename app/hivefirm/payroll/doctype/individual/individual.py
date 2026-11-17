# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Individual catalog (ZAR-002).

Name, birth date and gender checks are ZAR-003; tax id checks belong to ZAR-004.
"""

import re

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import getdate, nowdate

from hivefirm.core.catalog import HiveFirmCatalog


NAME_RE = re.compile(r"^(?:[^\W\d_]|['’ʼ`\-]|\s)+$")


def compose_full_name(*parts):
    return " ".join(p.strip() for p in parts if p and p.strip())


class Individual(HiveFirmCatalog):
    """Individual (person) directory entry."""

    def autoname(self):
        self.code = getseries("INDIVIDUAL", 9)
        self.name = self.code

    def validate(self):
        super().validate()
        self._check_required()
        self._check_name_symbols()
        self.full_name = compose_full_name(self.last_name, self.first_name, self.middle_name)
        self._check_birth_date()
        self._warn_duplicate()

    def _check_required(self):
        for field, message in (
            ("last_name", "Не заповнено прізвище"),
            ("first_name", "Не заповнено ім'я"),
            ("gender", "Не заповнено стать"),
        ):
            if not (self.get(field) or "").strip():
                frappe.throw(_(message))

    def _check_name_symbols(self):
        for field in ("last_name", "first_name", "middle_name"):
            value = (self.get(field) or "").strip()
            if value and not NAME_RE.match(value):
                frappe.throw(_("ПІБ містить недопустимі символи"))

    def _check_birth_date(self):
        if not self.birth_date:
            return
        today = getdate(nowdate())
        born = getdate(self.birth_date)
        if born > today:
            frappe.throw(_("Дата народження пізніше за поточну"))
        age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        if age < 14:
            frappe.throw(_("Вік особи менший за 14 років"))
        if age < 16:
            frappe.msgprint(_("Особі менше 16 років"), indicator="orange")

    def _warn_duplicate(self):
        if not self.birth_date:
            return
        exists = frappe.db.exists(
            "Individual",
            {"full_name": self.full_name, "birth_date": self.birth_date, "name": ("!=", self.name or "")},
        )
        if exists:
            frappe.msgprint(
                _("Фізична особа „{0}“ з такою датою народження вже існує").format(self.full_name),
                indicator="orange",
            )

    def set(self, key, value, as_value=False):
        # frappe.copy_doc copies no_copy fields and marks the copy with __islocal;
        # a copied person gets a new code (docs: «при копіюванні — новий»).
        super().set(key, value, as_value=as_value)
        if key == "__islocal" and value:
            super().set("code", None)
