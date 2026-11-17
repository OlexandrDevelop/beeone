# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registry of the fiscal providers (ROZ-030): device and importer by the provider of Fiscal Device Setting.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
"""

import frappe
from frappe import _

from frappe.beeone.providers.fiscal import FiscalEmulator
from hivefirm.retail.fiscal.http import HttpTransport
from hivefirm.retail.fiscal.secrets import DOCTYPE, get_secret

PROVIDERS = {
    "checkbox": "hivefirm.retail.fiscal.checkbox.CheckboxDevice",
    "vchasno_kasa": "hivefirm.retail.fiscal.vchasno.VchasnoDevice",
    "dps_prro": "hivefirm.retail.fiscal.dps.DpsDevice",
}
IMPORTERS = {
    "checkbox": "hivefirm.retail.fiscal.checkbox_importer.CheckboxImporter",
    "vchasno_kasa": "hivefirm.retail.fiscal.vchasno_importer.VchasnoImporter",
    "dps_prro": "hivefirm.retail.fiscal.dps_importer.DpsImporter",
}
EMULATOR = "emulator"

# one emulator per device within the process, so that the state of the shift is kept
_emulators: dict[str, FiscalEmulator] = {}


def reset_emulators():
    _emulators.clear()


def _unknown(provider):
    frappe.throw(_("Провайдер {0} не зареєстровано").format(provider), frappe.ValidationError)


def resolve_device(setting_name, transport=None):
    """The device object of a Fiscal Device Setting."""
    setting = frappe.db.get_value(DOCTYPE, setting_name, ["provider", "fiscal_number", "serial_number", "api_url", "test_mode", "kep_setting"], as_dict=True)
    if not setting:
        frappe.throw(_("Фіскальний пристрій {0} не знайдено").format(setting_name), frappe.DoesNotExistError)
    provider = setting.provider
    if provider == EMULATOR:
        if setting_name not in _emulators:
            _emulators[setting_name] = FiscalEmulator(number=setting.fiscal_number, mode=frappe.flags.get("fiscal_emulator_mode", "ok"))
        return _emulators[setting_name]
    if provider not in PROVIDERS:
        _unknown(provider)
    config = {
        "fiscal_number": setting.fiscal_number,
        "serial_number": setting.serial_number,
        "license_key": get_secret(setting_name, "license_key"),
        "provider_login": get_secret(setting_name, "provider_login"),
        "provider_password": get_secret(setting_name, "provider_password"),
        "api_url": setting.api_url,
        "test_mode": setting.test_mode,
        "kep_setting": setting.kep_setting,
    }
    return frappe.get_attr(PROVIDERS[provider])(config, transport or HttpTransport())


def resolve_importer(provider):
    """The ReceiptImporter of a provider (the emulator one for `emulator`)."""
    if provider == EMULATOR:
        from frappe.beeone.providers.fiscal import EmulatorImporter

        return EmulatorImporter()
    if provider not in IMPORTERS:
        _unknown(provider)
    return frappe.get_attr(IMPORTERS[provider])()
