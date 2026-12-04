# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from beeone_app.core.forms import on_copy


@on_copy("Position")
def copy_position(doc, source):
    doc.name = None
    doc.code = None
    doc.deletion_mark = 0
    doc.title = f"{source.get('title') or ''} (копія)"
