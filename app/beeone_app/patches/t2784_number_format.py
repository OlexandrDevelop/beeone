# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch: System Settings.number_format of the existing sites becomes the format of beeone_formats «# ###,##» (T-2784)."""


def execute():
    from beeone_app.core.localization import apply_number_format

    apply_number_format()
