# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe import _

from hivefirm.core.forms import on_copy


@on_copy("Position")
def copy_position(doc, source):
    doc.name = None
    doc.code = None
    doc.deletion_mark = 0
    doc.title = (source.get("title") or "") + _(" (копія)")
