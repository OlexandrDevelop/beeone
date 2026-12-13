# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Registry of the fiscal providers (ROZ-030): device and importer by the provider of Fiscal Device Setting.

Single source of truth: docs/роздріб/фіскальні-пристрої.md, docs/роздріб/перерахування.md.
"""

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalEmulator

from beeone_app.retail.fiscal.http import HttpTransport
from beeone_app.retail.fiscal.secrets import DOCTYPE, get_secret

PROVIDERS = {
    "mg_helpmicro": "beeone_app.retail.fiscal.mg_helpmicro.MGDevice",
    "checkbox": "beeone_app.retail.fiscal.checkbox.CheckboxDevice",
    "vchasno_kasa": "beeone_app.retail.fiscal.vchasno.VchasnoDevice",
    "dps_prro": "beeone_app.retail.fiscal.dps.DpsDevice",
}
IMPORTERS = {
    "checkbox": "beeone_app.retail.fiscal.checkbox_importer.CheckboxImporter",
    "vchasno_kasa": "beeone_app.retail.fiscal.vchasno_importer.VchasnoImporter",
    "dps_prro": "beeone_app.retail.fiscal.dps_importer.DpsImporter",
}
EMULATOR = "emulator"

# one emulator per device within the process, so that the state of the shift is kept
_emulators: dict[str, FiscalEmulator] = {}


class SharedEmulator(FiscalEmulator):
    """The emulator of a working site: its shift and totals live in the cache of the site, so every process (and a
    restart) sees the same shift; a sale without an open shift opens it, as a test device should not stop the cash desk."""

    STATE = ("shift_no", "shift_open", "seq", "totals")

    def __init__(self, setting_name, **kwargs):
        super().__init__(**kwargs)
        self._key = f"beeone_app:fiscal_emulator:{setting_name}"
        for field, value in (frappe.cache.get_value(self._key) or {}).items():
            if field in self.STATE:
                setattr(self, field, value)

    def _store(self):
        frappe.cache.set_value(
            self._key, {field: getattr(self, field) for field in self.STATE}
        )

    def _need_shift(self):
        if not self.shift_open:
            self.open_shift()

    def _stored(name):
        def call(self, *args, **kwargs):
            try:
                return getattr(FiscalEmulator, name)(self, *args, **kwargs)
            finally:
                self._store()

        return call

    def open_shift(self):
        # a shift left open in the cache (a lost Z of a test device) does not block a new one
        self.shift_open = False
        try:
            return FiscalEmulator.open_shift(self)
        finally:
            self._store()

    sell = _stored("sell")
    refund = _stored("refund")
    service_in = _stored("service_in")
    service_out = _stored("service_out")
    x_report = _stored("x_report")
    close_shift = _stored("close_shift")


def reset_emulators():
    _emulators.clear()


def _unknown(provider):
    frappe.throw(
        _("Провайдер {0} не зареєстровано").format(provider), frappe.ValidationError
    )


def resolve_device(setting_name, transport=None):
    """The device object of a Fiscal Device Setting."""
    setting = frappe.db.get_value(
        DOCTYPE,
        setting_name,
        [
            "provider",
            "fiscal_number",
            "serial_number",
            "api_url",
            "test_mode",
            "kep_setting",
            "allow_offline",
            "offline_limit_hours",
        ],
        as_dict=True,
    )
    if not setting:
        frappe.throw(
            _("Фіскальний пристрій {0} не знайдено").format(setting_name),
            frappe.DoesNotExistError,
        )
    provider = setting.provider
    if provider == EMULATOR:
        if not frappe.flags.in_test:
            # a site has many processes: the state of the shift of the emulator is kept in the cache of the site
            return SharedEmulator(setting_name, number=setting.fiscal_number)
        if setting_name not in _emulators:
            _emulators[setting_name] = FiscalEmulator(
                number=setting.fiscal_number,
                mode=frappe.flags.get("fiscal_emulator_mode", "ok"),
            )
        return _emulators[setting_name]
    if provider not in PROVIDERS:
        _unknown(provider)
    if provider == "mg_helpmicro":
        # Client tasks never need server-side credentials. In particular, do not
        # call get_secret() from the cashier's HTTP prepare request.
        return frappe.get_attr(PROVIDERS[provider])(
            {
                "fiscal_number": setting.fiscal_number,
                "serial_number": setting.serial_number,
            },
            None,
        )
    config = {
        "fiscal_number": setting.fiscal_number,
        "serial_number": setting.serial_number,
        "license_key": get_secret(setting_name, "license_key"),
        "provider_login": get_secret(setting_name, "provider_login"),
        "provider_password": get_secret(setting_name, "provider_password"),
        "api_url": setting.api_url,
        "test_mode": setting.test_mode,
        "kep_setting": setting.kep_setting,
        "setting": setting_name,
        "allow_offline": setting.allow_offline,
        "offline_limit_hours": setting.offline_limit_hours,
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
