# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Allowed API hosts of the fiscal providers (ROZ-022).

Single source of truth: docs/роздріб/фіскальні-пристрої.md (Адреса API).
The values are an assumption to be checked against the providers' documentation; `dps_prro` follows the official
«Опис АРІ фіскального сервера контролюючого органу» (Адреси Фіскального Сервера).
"""

ALLOWED_HOSTS = {
    "checkbox": ("api.checkbox.in.ua", "dev-api.checkbox.in.ua"),
    "vchasno_kasa": ("kasa.vchasno.ua",),  # the Cloud API; a test register is a register of the same host
    # the DPS fiscal server (https://fs.tax.gov.ua:8643/fs); it has no test host: test documents carry <TESTING>
    "dps_prro": ("fs.tax.gov.ua",),
}
