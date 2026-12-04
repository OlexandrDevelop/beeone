# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Counterparty Access Group form (KNT-003, FND-004).

Source of truth: docs/контрагенти/групи-доступу-контрагентів.md, "Поведінка полів › Шапка".
Counterparties and User Permissions refer to the group by its record name, so there is no
on_change reaction to the name or the comment and rename_doc keeps the links. The deletion
mark changes nothing in the counterparties already in the group; the group leaves the choice
lists through the FND-005 filter. The save checks and the warning are KNT-004.
"""

from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Counterparty Access Group"
COPY_SUFFIX = " (копія)"


@on_create(DOCTYPE)
def on_create_access_group(doc):
    doc.access_group_name = None
    doc.comment = None
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_access_group(doc, source):
    doc.access_group_name = (source.get("access_group_name") or "") + COPY_SUFFIX
    doc.comment = source.get("comment")
    doc.deletion_mark = 0


@on_change(DOCTYPE, "access_group_name")
def on_change_access_group_name(doc, row=None):
    """Only the edge spaces are trimmed; nothing else depends on the name."""
    name = doc.get("access_group_name")
    if isinstance(name, str) and name != name.strip():
        doc.access_group_name = name.strip()
