# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Allowed API hosts of the fiscal providers (ROZ-022).

Single source of truth: docs/роздріб/фіскальні-пристрої.md (Адреса API).
The values are an assumption to be checked against the providers' documentation.
"""

ALLOWED_HOSTS = {
    "checkbox": ("api.checkbox.in.ua", "dev-api.checkbox.in.ua"),
    "vchasno_kasa": ("kasa.vchasno.ua",),  # the Cloud API; a test register is a register of the same host
    "dps_prro": ("cabinet.tax.gov.ua", "test-cabinet.tax.gov.ua"),
}
