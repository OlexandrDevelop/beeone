# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Form behaviour of the payment schedule of the customer and supplier documents (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md («Умови оплати», А2, А3): the contract
brings its terms, the terms rebuild the schedule, a changed percent recounts the amounts.
"""

from beeone_app.core.forms import on_change
from beeone_app.settlements import payment_schedule as schedule


def _on_contract(doc, row=None):
    terms = schedule.terms_of_contract(schedule._get(doc, "contract"))
    if not terms:
        return
    schedule._set(doc, "payment_terms", terms)
    schedule.fill_from_terms(doc)


def _on_terms(doc, row=None):
    schedule.fill_from_terms(doc)


def _on_percent(doc, row=None):
    schedule.recalc_schedule(doc)


for _doctype in schedule.DOCUMENTS:
    on_change(_doctype, "contract")(_on_contract)
    on_change(_doctype, "payment_terms")(_on_terms)
for _doctype in schedule.SCHEDULE_DOCUMENTS:
    on_change(_doctype, "payment_schedule.payment_percent")(_on_percent)
