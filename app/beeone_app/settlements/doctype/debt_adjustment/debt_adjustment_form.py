# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Adjustment: the mark «Безнадійна заборгованість (ПКУ ст. 14.1.11)» (VZR-030).

Source of truth: docs/взаєморозрахунки/коригування-боргу.md (field `is_hopeless_debt`) and
docs/бухоблік/звіт-податкові-різниці.md (difference «Сумнівні та безнадійні борги»). The mark is available only for
the kind «Списання дебіторської заборгованості»; for any other kind it is hidden (`depends_on` in the DocType) and 0.
"""

from beeone_app.core.forms import on_change

DOCTYPE = "Debt Adjustment"
RECEIVABLE_WRITE_OFF = "write_off_receivable"


def _get(doc, key):
    return doc.get(key)


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind_hopeless_debt(doc, row=None):
    if _get(doc, "operation_kind") != RECEIVABLE_WRITE_OFF:
        _set(doc, "is_hopeless_debt", 0)
