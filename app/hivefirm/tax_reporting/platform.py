# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Platform registration for the tax_reporting subsystem."""

DESK: dict[str, list[str]] = {
    "Звітність": ["Report Kind", "Tax Parameter", "Reporting Setting", "Tax Book Entry", "Budget Settlement", "Regulated Report"],
    "tax_reporting": ["Report Kind", "Tax Parameter", "Reporting Setting", "Tax Book Entry", "Budget Settlement", "Regulated Report"],
}
