# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2559: the predefined kinds of the benefits paid by the Pension Fund (sick_pay_fund, maternity_pay)."""


def execute():
    from hivefirm.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
