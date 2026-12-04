# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Підключити Вчасно.Касу» in one step: only the token of the register is asked.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (Підключення Вчасно.Каси).
The status of the register (task 18) gives its fiscal number, the ЄДРПОУ/РНОКПП of the owner and whether
it is a test register; from them the organization is found, the Fiscal Device Setting is created (or the
token of an existing one is replaced) and the device is given to the only POS Register without one.
"""

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline
from frappe.utils import now_datetime

from beeone_app.retail.fiscal.http import HttpTransport
from beeone_app.retail.fiscal.vchasno import CABINET_TOKEN_HINT, VchasnoDevice

DOCTYPE = "Fiscal Device Setting"
PROVIDER = "vchasno_kasa"
MANAGER_ROLES = ("Адміністратор", "Керівник")


def _status(token, transport=None):
    if not token:
        frappe.throw(_("Вставте токен каси з кабінету: {0}").format(CABINET_TOKEN_HINT))
    device = VchasnoDevice({"license_key": token}, transport or HttpTransport())
    try:
        return device.status()
    except FiscalOffline:
        frappe.throw(_("Немає зв'язку з Вчасно.Касою. Перевірте інтернет і повторіть"))
    except FiscalError as exc:
        frappe.throw(str(exc).replace(token, "***"))


def _organization(tax_id, organization=None):
    """The organization of the register: by its ЄДРПОУ/РНОКПП; the chosen one must match it."""
    def code_of(name):
        row = frappe.db.get_value("Organization", name, ["edrpou", "rnokpp"], as_dict=True) or {}
        return {(row.get("edrpou") or "").strip(), (row.get("rnokpp") or "").strip()} - {""}

    if organization:
        codes = code_of(organization)
        if tax_id and codes and tax_id not in codes:
            frappe.throw(
                _("Каса Вчасно.Каси належить ЄДРПОУ/РНОКПП {0}, а організація «{1}» має інший код").format(
                    tax_id, frappe.db.get_value("Organization", organization, "title") or organization
                )
            )
        return organization
    if tax_id:
        found = frappe.get_all("Organization", or_filters={"edrpou": tax_id, "rnokpp": tax_id}, pluck="name", limit=2)
        if len(found) == 1:
            return found[0]
    from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _main_organization

    main = _main_organization()
    if main and not (tax_id and code_of(main) and tax_id not in code_of(main)):
        return main
    frappe.throw(_("Немає організації з ЄДРПОУ/РНОКПП {0}: створіть її або виберіть організацію").format(tax_id))


def _register(device_name, organization, pos_register=None):
    """The POS Register that gets the device: the chosen one, else the only one of the organization without a device."""
    if not pos_register:
        free = frappe.get_all(
            "POS Register",
            filters={"organization": organization, "deletion_mark": 0, "fiscal_device": ["is", "not set"]},
            pluck="name",
            limit=2,
        )
        pos_register = free[0] if len(free) == 1 else None
    if not pos_register:
        return None
    register = frappe.get_doc("POS Register", pos_register)
    if register.fiscal_device != device_name:
        register.fiscal_device = device_name
        register.save()
    return register


@frappe.whitelist()
def connect(token, organization=None, pos_register=None):
    """«Підключити Вчасно.Касу»: the register by its token; a second connect of the same register replaces the token."""
    return connect_register(token, organization, pos_register)


def connect_register(token, organization=None, pos_register=None, transport=None):
    frappe.only_for(MANAGER_ROLES)
    token = (token or "").strip()
    status = _status(token, transport)
    if not status.get("fiscal_number"):
        frappe.throw(_("Вчасно.Каса не повернула фіскальний номер каси"))
    organization = _organization(status.get("tax_id"), organization)

    name = frappe.db.get_value(DOCTYPE, {"provider": PROVIDER, "fiscal_number": status["fiscal_number"], "deletion_mark": 0}, "name")
    doc = frappe.get_doc(DOCTYPE, name) if name else frappe.new_doc(DOCTYPE)
    if doc.is_new():
        from beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting_form import create_setting

        create_setting(doc)
        doc.provider = PROVIDER
        doc.fiscal_number = status["fiscal_number"]
        doc.title = _("Вчасно.Каса {0}").format(status["fiscal_number"]) + (_(" (тестова)") if status["test"] else "")
        doc.test_mode = 1 if status["test"] else 0
    doc.organization = organization
    doc.license_key = token
    doc.api_url = None
    doc.connection_state = "online"
    doc.last_check = now_datetime()
    doc.save()

    register = _register(doc.name, organization, pos_register)
    if register:
        where = _("Каса РРО «{0}» фіскалізує чеки через неї.").format(register.title)
    else:
        where = _("Виберіть її в полі «Фіскальний пристрій» каси РРО, з якої продаватимете.")
    kind = _("тестова — чеки не йдуть у ДПС") if status["test"] else _("фіскальна")
    shift = _("зміна відкрита") if status["shift_open"] else _("зміна відкриється сама з першим чеком")
    return {
        "name": doc.name,
        "title": doc.title,
        "fiscal_number": doc.fiscal_number,
        "test": status["test"],
        "organization": organization,
        "pos_register": register.name if register else None,
        "message": _("Підключено касу {0} ({1}, {2}). {3}").format(doc.fiscal_number, kind, shift, where),
    }
