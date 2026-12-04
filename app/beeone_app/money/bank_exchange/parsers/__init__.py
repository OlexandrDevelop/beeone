# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""File parsers of the bank exchange (GRO-284), registered in the handler registry of GRO-283."""

from beeone_app.money.bank_exchange.handlers import register_parser
from beeone_app.money.bank_exchange.parsers import generic, ibank2

register_parser("ibank2", ibank2.parse)
register_parser("generic", generic.parse)
