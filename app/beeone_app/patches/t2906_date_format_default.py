# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (T-2906): the date_format default (read by boot) follows System Settings.date_format dd.mm.yyyy of the existing sites."""


def execute():
    from beeone_app.core.localization import apply_date_format

    apply_date_format()
