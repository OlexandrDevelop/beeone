# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Fiscal Device Setting (ROZ-002): connection settings of a fiscal device / PRRO.

Single source of truth: docs/роздріб/фіскальні-пристрої.md.
Identity checks (title, fiscal number, provider, organization, test mode, deletion mark): ROZ-021.
Credential, API address, offline and KEP checks: ROZ-022.
"""

import re
from urllib.parse import urlsplit

import frappe
from frappe import _
from beeone_app.company.utils import next_code
from frappe.beeone.providers.fiscal import Z_KEYS, FiscalError, FiscalOffline
from frappe.utils import getdate, now_datetime, today
from frappe.utils.password import get_decrypted_password

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.core.choice import choice
from beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting_form import PROVIDER_LABELS, _offline_limit_hours
from beeone_app.retail.doctype.pos_shift.pos_shift import _shift_max_hours
from beeone_app.retail.fiscal.hosts import ALLOWED_HOSTS
from beeone_app.retail.fiscal.registry import resolve_device
from beeone_app.retail.fiscal.secrets import PASSWORD_FIELDS, strip_secrets

DIGITS_ONLY = re.compile(r"^[0-9]{1,10}$")
LETTERS_DIGITS_DASH = re.compile(r"^[0-9A-Za-zА-Яа-яІіЇїЄєҐґ-]{1,20}$")

OFFLINE_LIMIT_MAX_HOURS = 168
# required credential fields by provider with the message of the missing one
REQUIRED_CREDENTIALS = {
    "checkbox": (
        ("license_key", "Вкажіть ключ ліцензії"),
        ("provider_login", "Вкажіть логін касира провайдера"),
        ("provider_password", "Вкажіть пароль касира провайдера"),
    ),
    "vchasno_kasa": (("license_key", "Вкажіть ключ ліцензії"),),
    "dps_prro": (("kep_setting", "Вкажіть ключ КЕП"),),
}


def cert_info(kep_setting):
    """Certificate data of a Reporting Setting: {valid_to: date, tax_id: str}."""
    row = frappe.db.get_value(
        "Reporting Setting", kep_setting, ["certificate_valid_to", "certificate_code"], as_dict=True
    )
    if not row:
        return {"valid_to": None, "tax_id": ""}
    return {
        "valid_to": getdate(row.certificate_valid_to) if row.certificate_valid_to else None,
        "tax_id": (row.certificate_code or "").strip(),
    }


@choice("Fiscal Device Setting", "kep_setting")
def kep_setting_choice(doc, row=None):
    """Only the reporting settings of the organization of the device."""
    return {"organization": doc.get("organization") or ""}


DOCTYPE = "Fiscal Device Setting"
# list columns (ROZ-025): fieldname, label
LIST_COLUMNS = (
    ("title", "Найменування"),
    ("provider", "Провайдер"),
    ("fiscal_number", "Фіскальний номер"),
    ("organization", "Організація"),
    ("connection_state", "Стан зв'язку"),
)
LIST_FILTERS = ("organization", "provider")
CHOICE_COLUMNS = LIST_COLUMNS[:2]
SEARCH_FIELDS = ("title", "fiscal_number")


def _mentions_deletion_mark():
    """True when the request itself filters by the deletion mark (marked devices are asked for)."""
    return "deletion_mark" in str(frappe.form_dict.get("filters") or "") or bool(
        frappe.flags.get("include_marked_fiscal_devices")
    )


def permission_query_conditions(user=None):
    """Devices marked for deletion are hidden from lists unless the request filters by the mark."""
    if _mentions_deletion_mark():
        return ""
    return "`tabFiscal Device Setting`.`deletion_mark` = 0"


@frappe.whitelist()
def get_list_settings():
    """Columns, filters, search fields and default filter of the list and picker forms."""
    return {
        "columns": [{"fieldname": f, "label": _(label)} for f, label in LIST_COLUMNS],
        "filters": list(LIST_FILTERS),
        "default_filters": {"deletion_mark": 0},
        "choice_columns": [{"fieldname": f, "label": _(label)} for f, label in CHOICE_COLUMNS],
        "search_fields": list(SEARCH_FIELDS),
    }


@frappe.whitelist()
def get_link_title(doctype, name=None):
    """Link presentation: "{title} ({provider name})"."""
    if name is None:  # called as get_link_title(name)
        doctype, name = DOCTYPE, doctype
    row = frappe.db.get_value(DOCTYPE, name, ["title", "provider"], as_dict=True)
    if not row:
        return None
    label = PROVIDER_LABELS.get(row.provider) or row.provider or ""
    return f"{row.title} ({label})" if label else row.title


class FiscalDeviceSetting(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0
        self.check_title()
        self.check_fiscal_number()
        self.check_provider()
        if self.provider == "mg_helpmicro" and not 1 <= int(self.device_operator or 0) <= 99:
            frappe.throw(_("Номер оператора апарата має бути від 1 до 99"))
        self.check_credentials()
        self.check_kep()
        self.check_api_url()
        self.check_offline()
        self.check_auto_close()
        self.check_locked_by_shifts()
        self.check_test_mode_with_open_shift()
        self.check_deletion_mark()
        self.keep_stored_secrets()

    def check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if self.deletion_mark:
            return
        duplicate = frappe.db.exists(
            "Fiscal Device Setting",
            {"title": title, "organization": self.organization, "deletion_mark": 0, "name": ["!=", self.name]},
        )
        if duplicate:
            frappe.throw(_("Фіскальний пристрій „{0}“ уже є").format(title))

    def check_fiscal_number(self):
        number = (self.fiscal_number or "").strip()
        if not number:
            return
        if frappe.db.exists("Fiscal Device Setting", {"fiscal_number": number, "name": ["!=", self.name]}):
            frappe.throw(_("Фіскальний номер {0} уже використовується").format(number))
        if self.provider == "dps_prro":
            if not DIGITS_ONLY.match(number):
                frappe.throw(_("Фіскальний номер має містити лише цифри (до 10)"))
        elif self.provider in ("checkbox", "vchasno_kasa", "emulator"):
            if not LETTERS_DIGITS_DASH.match(number):
                frappe.throw(_("Фіскальний номер містить недопустимі символи"))

    def check_provider(self):
        if self.provider == "emulator" and not frappe.conf.developer_mode:
            frappe.throw(_("Емулятор у робочій базі заборонений"))

    def check_credentials(self):
        for fieldname, message in REQUIRED_CREDENTIALS.get(self.provider, ()):
            value = self.get(fieldname)
            if fieldname in PASSWORD_FIELDS and not value and not self.is_new():
                # empty input of a Password field keeps the stored value (ROZ-023)
                value = get_decrypted_password(self.doctype, self.name, fieldname, raise_exception=False)
            if not (value or "").strip() if isinstance(value, str) else not value:
                frappe.throw(_(message))

    def check_kep(self):
        if self.provider != "dps_prro" or not self.kep_setting:
            return
        info = cert_info(self.kep_setting)
        valid_to = info.get("valid_to")
        if not valid_to or getdate(valid_to) < getdate(today()):
            shown = getdate(valid_to).strftime("%d.%m.%Y") if valid_to else "—"
            frappe.throw(_("Сертифікат КЕП недійсний (до {0})").format(shown))
        organization = frappe.db.get_value("Organization", self.organization, ["edrpou", "rnokpp"], as_dict=True)
        code = ((organization.edrpou or organization.rnokpp) if organization else "") or ""
        if (info.get("tax_id") or "").strip() != code.strip():
            frappe.throw(_("ЄДРПОУ/РНОКПП сертифіката не збігається з організацією"))

    def check_api_url(self):
        url = (self.api_url or "").strip()
        if not url or self.provider == "emulator":
            return
        if not url.lower().startswith("https://"):
            frappe.throw(_("Адреса має починатися з https"))
        host = (urlsplit(url).hostname or "").lower()
        if host not in ALLOWED_HOSTS.get(self.provider, ()):
            frappe.throw(_("Адреса не належить провайдеру"))

    def check_offline(self):
        if not self.allow_offline:
            return
        limit = self.offline_limit_hours
        if not limit and limit != 0:
            frappe.throw(_("Вкажіть максимальну тривалість офлайн-режиму"))
        if not 1 <= int(limit) <= OFFLINE_LIMIT_MAX_HOURS:
            frappe.throw(_("Тривалість офлайн-режиму має бути від 1 до 168 годин"))
        if self.provider == "dps_prro":
            maximum = _offline_limit_hours()
            if int(limit) > maximum:
                frappe.throw(_("Для ПРРО ДПС офлайн-режим не довший за {0} год").format(maximum))

    def check_auto_close(self):
        if not self.auto_close_time:
            hours = _shift_max_hours()
            shown = int(hours) if float(hours).is_integer() else hours
            frappe.msgprint(
                _("Автозакриття зміни не задано: зміна має бути закрита не рідше ніж раз на {0} год").format(shown),
                indicator="orange",
            )

    def _before(self):
        return None if self.is_new() else self.get_doc_before_save()

    def _shift_filters(self, **extra):
        registers = frappe.get_all("POS Register", filters={"fiscal_device": self.name}, pluck="name")
        if not registers:
            return None
        return {"pos_register": ["in", registers], **extra}

    def check_locked_by_shifts(self):
        before = self._before()
        if not before:
            return
        org_changed = before.organization != self.organization
        id_changed = before.provider != self.provider or (before.fiscal_number or "") != (self.fiscal_number or "")
        if not (org_changed or id_changed):
            return
        filters = self._shift_filters()
        if not filters or not frappe.db.exists("POS Shift", filters):
            return
        if org_changed:
            frappe.throw(_("Організація не змінюється: за пристроєм є зміни"))
        frappe.throw(_("Провайдер і фіскальний номер не змінюються: за пристроєм є зміни"))

    def check_test_mode_with_open_shift(self):
        before = self._before()
        if not before or int(before.test_mode or 0) == int(self.test_mode or 0):
            return
        filters = self._shift_filters(shift_state=["!=", "closed"])
        if filters and frappe.db.exists("POS Shift", filters):
            frappe.throw(_("Спершу закрийте зміну"))

    def check_deletion_mark(self):
        if not self.deletion_mark or self.is_new():
            return
        before = self._before()
        if before and before.deletion_mark:
            return
        register = frappe.db.get_value("POS Register", {"fiscal_device": self.name}, "title")
        if register:
            frappe.throw(_("Пристрій використовується касою РРО „{0}“").format(register))

    def keep_stored_secrets(self):
        """Empty input of a Password field keeps the stored value (ROZ-023).

        Frappe removes the stored value on an empty field; here an empty field means "not changed".
        The platform dummy value (asterisks) makes _save_passwords skip the field.
        """
        if self.is_new():
            return
        for fieldname in PASSWORD_FIELDS:
            if not self.get(fieldname) and get_decrypted_password(
                self.doctype, self.name, fieldname, raise_exception=False
            ):
                self.set(fieldname, "*****")

    def as_dict(self, *args, **kwargs):
        """Do not return fields removed by apply_fieldlevel_read_permissions (not even as None).

        Secrets must be absent from API responses for users without the permlevel read right.
        """
        data = super().as_dict(*args, **kwargs)
        for df in self.meta.fields:
            if df.permlevel and df.fieldname not in self.__dict__:
                data.pop(df.fieldname, None)
        return data


MANAGER_ROLES = ("Адміністратор", "Керівник")
OFFLINE_MESSAGE = "Немає зв'язку з сервером ПРРО"


def _check_manager():
    frappe.only_for(MANAGER_ROLES)


@frappe.whitelist()
def check_connection(name):
    """Ping the provider (no shift is opened): connection state, last check, empty numbers from the answer."""
    _check_manager()
    device = resolve_device(name)
    values = {"last_check": now_datetime()}
    result = {}
    try:
        ping = getattr(device, "ping", None)
        answer = (ping() if ping else {}) or {}
    except FiscalOffline:
        values["connection_state"] = "offline"
        result = {"ok": False, "message": _(OFFLINE_MESSAGE)}
    except FiscalError as exc:
        result = {"ok": False, "message": strip_secrets(str(exc), name)}
    else:
        values["connection_state"] = "online"
        current = frappe.db.get_value("Fiscal Device Setting", name, ["fiscal_number", "serial_number"], as_dict=True)
        for fieldname in ("fiscal_number", "serial_number"):
            if answer.get(fieldname) and not (current.get(fieldname) or "").strip():
                values[fieldname] = answer[fieldname]
        result = {"ok": True, "connection_state": "online"}
    frappe.db.set_value("Fiscal Device Setting", name, values, update_modified=False)
    return result


def _has_open_shift(name, device):
    if getattr(device, "shift_open", False):
        return True
    registers = frappe.get_all("POS Register", filters={"fiscal_device": name}, pluck="name")
    return bool(registers) and bool(
        frappe.db.exists("POS Shift", {"pos_register": ["in", registers], "shift_state": "open"})
    )


@frappe.whitelist()
def x_report(name):
    """X-report of the device with an open shift: the `Z_KEYS` of the provider answer."""
    _check_manager()
    device = resolve_device(name)
    if not _has_open_shift(name, device):
        frappe.throw(_("Спершу відкрийте зміну"))
    try:
        answer = device.x_report() or {}
    except FiscalOffline:
        frappe.throw(_(OFFLINE_MESSAGE))
    except FiscalError as exc:
        raise FiscalError(strip_secrets(str(exc), name)) from None
    return {key: answer.get(key) or 0 for key in Z_KEYS}
