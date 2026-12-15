# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (T-2905): System Settings.date_format dd-mm-yyyy of the existing sites becomes dd.mm.yyyy; another format stays."""


def execute():
    from beeone_app.core.localization import apply_date_format

    apply_date_format()
