# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The business line of a document of the month closing: its own, else «Основна діяльність»."""

from beeone_app.finance.data.business_lines import get_predefined


def line_of(values) -> str | None:
    return (values or {}).get("business_line") or get_predefined("main_activity")
