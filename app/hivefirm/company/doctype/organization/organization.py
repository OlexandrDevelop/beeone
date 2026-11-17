"""Organization catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.company.utils import is_used, next_code

LEGAL_ENTITY = "legal_entity"
INDIVIDUAL_ENTREPRENEUR = "individual_entrepreneur"
VAT_NUMBER_LENGTH = 12


def _is_valid(validator, code) -> bool:
    """Run a throwing localization validator without leaving its message in the log."""
    log = list(getattr(frappe.local, "message_log", None) or [])
    try:
        validator(code)
        return True
    except Exception:
        return False
    finally:
        frappe.local.message_log = log


class Organization(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def onload(self):
        self.set_onload("has_documents", bool(self.name) and is_used(self.doctype, self.name))

    def validate(self):
        super().validate()
        self._check_code_unique()
        if self.legal_entity_kind == LEGAL_ENTITY:
            self._check_edrpou()
        elif self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR:
            self._check_proprietor()
        self._check_vat_number()

    def _other_with(self, field, value):
        """Name of another organization (not this one) with the same value of the field."""
        filters = {field: value}
        if self.name:
            filters["name"] = ("!=", self.name)
        return frappe.db.get_value(self.doctype, filters, "name")

    def _title_of(self, name):
        return frappe.db.get_value(self.doctype, name, "title") or name

    def _check_code_unique(self):
        code = (self.code or "").strip()
        if code and self._other_with("code", code):
            frappe.throw(_("Код „{0}“ уже використовується").format(code))

    def _check_unique(self, field, value, message):
        other = self._other_with(field, value)
        if other:
            frappe.throw(_(message).format(value, self._title_of(other)))

    def _check_edrpou(self):
        from hivefirm.core.localization import validate_edrpou

        code = (self.edrpou or "").strip()
        if not code:
            frappe.throw(_("Не заповнено поле „Код ЄДРПОУ“"))
        if not _is_valid(validate_edrpou, code):
            frappe.throw(_("Код ЄДРПОУ „{0}“ не пройшов перевірку контрольної цифри").format(code))
        self._check_unique("edrpou", code, "Організація з кодом ЄДРПОУ „{0}“ уже існує: „{1}“")

    def _check_proprietor(self):
        from hivefirm.core.localization import validate_rnokpp

        if not (self.proprietor_name or "").strip():
            frappe.throw(_("Не заповнено поле „ПІБ підприємця“"))
        if self.refused_rnokpp:
            if not (self.passport_series_number or "").strip():
                frappe.throw(_("Не заповнено поле „Серія і номер паспорта“"))
            self.rnokpp = None
            return
        code = (self.rnokpp or "").strip()
        if not code:
            frappe.throw(_("Не заповнено поле „РНОКПП (ІПН фізичної особи)“"))
        if not _is_valid(validate_rnokpp, code):
            frappe.throw(_("РНОКПП „{0}“ не пройшов перевірку").format(code))
        self._check_unique("rnokpp", code, "Організація з РНОКПП „{0}“ уже існує: „{1}“")

    def _check_vat_number(self):
        vat = (self.vat_number or "").strip()
        if not vat:
            return
        if not (vat.isdigit() and len(vat) == VAT_NUMBER_LENGTH):
            frappe.throw(_("ІПН має містити 12 цифр"))
        self._check_unique("vat_number", vat, "Організація з ІПН „{0}“ уже існує: „{1}“")

    def actual_address_for_print(self):
        return self.actual_address or self.legal_address
