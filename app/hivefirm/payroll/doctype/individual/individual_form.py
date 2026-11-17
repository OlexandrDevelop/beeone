# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers for the Individual catalog (ZAR-003).

Source of truth: docs/зарплата/фізичні-особи.md, «Поведінка полів › Шапка».
"""

from hivefirm.core.forms import on_change, on_copy
from hivefirm.payroll.doctype.individual.individual import compose_full_name

MALE_ENDINGS = ("ович", "евич", "йович")
FEMALE_ENDINGS = ("івна", "ївна")


def _compose(doc):
    doc.full_name = compose_full_name(doc.get("last_name"), doc.get("first_name"), doc.get("middle_name"))


@on_change("Individual", "last_name")
def on_change_last_name(doc, row=None):
    _compose(doc)


@on_change("Individual", "first_name")
def on_change_first_name(doc, row=None):
    _compose(doc)


@on_change("Individual", "middle_name")
def on_change_middle_name(doc, row=None):
    _compose(doc)
    if (doc.get("gender") or "").strip():
        return
    middle = (doc.get("middle_name") or "").strip().lower()
    if middle.endswith(MALE_ENDINGS):
        doc.gender = "male"
    elif middle.endswith(FEMALE_ENDINGS):
        doc.gender = "female"


@on_copy("Individual")
def on_copy_individual(doc, source):
    for field in ("last_name", "first_name", "middle_name", "full_name", "birth_date"):
        doc.set(field, None)
