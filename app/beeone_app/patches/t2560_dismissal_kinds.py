# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2560: the predefined kinds of a dismissal (vacation_comp, severance_pay)."""


def execute():
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
