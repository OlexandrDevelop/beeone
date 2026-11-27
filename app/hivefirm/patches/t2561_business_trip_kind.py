# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2561: the predefined kind of the pay of a business trip (business_trip_pay)."""


def execute():
    from hivefirm.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
