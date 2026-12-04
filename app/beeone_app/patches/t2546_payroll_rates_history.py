# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2546: the rates of PIT, military levy and ЄСВ of the earlier years (the history of 1С: the advances and accruals of
2025 were counted with no rate)."""


def execute():
    from beeone_app.payroll.setup.earning_kinds import add_missing_rates

    add_missing_rates()
