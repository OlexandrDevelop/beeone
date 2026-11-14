"""Structural coverage for the Position catalog (ZAR-006)."""

import frappe


DOCTYPE = "Position"


def _meta():
    return frappe.get_meta(DOCTYPE)


def test_doctype_fields():
    meta = _meta()
    fields = {field.fieldname: field for field in meta.fields}

    expected = {
        "code": ("Data", 9),
        "title": ("Data", 100),
        "title_genitive": ("Data", 100),
        "kp_code": ("Data", 8),
        "comment": ("Text", None),
        "deletion_mark": ("Check", None),
    }
    for fieldname, (fieldtype, length) in expected.items():
        assert fieldname in fields
        assert fields[fieldname].fieldtype == fieldtype
        if length is not None:
            assert fields[fieldname].length == length
    assert fields["code"].read_only


def test_title_required_only():
    fields = {field.fieldname: field for field in _meta().fields}
    assert fields["title"].reqd
    # code is also required by the reference docs, but it is generated automatically.
    assert not any(field.reqd for name, field in fields.items() if name not in {"title", "code"})


def test_title_field():
    meta = _meta()
    assert meta.title_field == "title"
    assert "code" in meta.search_fields


def test_no_child_tables_no_hierarchy():
    meta = _meta()
    assert not meta.istable
    assert not meta.is_tree
    assert not any(field.fieldtype == "Table" for field in meta.fields)


def test_permissions():
    permissions = _meta().permissions
    assert any(permission.role == "All" and permission.read for permission in permissions)
    for role in ("Кадровик", "Бухгалтер"):
        role_permission = next(permission for permission in permissions if permission.role == role)
        assert role_permission.create
        assert role_permission.write

    # Guest has no application role, so the All grant should permit reads only.
    assert frappe.has_permission(DOCTYPE, "read", user="Guest")
    assert not frappe.has_permission(DOCTYPE, "create", user="Guest")
    assert not frappe.has_permission(DOCTYPE, "write", user="Guest")


def test_factory_make_position():
    from hivefirm.tests.factories.payroll import make_position

    position = make_position()
    assert position.name
    assert position.title
    assert position.code
    assert frappe.db.exists(DOCTYPE, position.name)


def test_in_desk():
    from hivefirm.payroll.platform import DESK

    assert "Position" in DESK["Payroll"]


def test_list_view_fields():
    fields = {field.fieldname: field for field in _meta().fields}
    assert fields["code"].in_list_view
    assert fields["title"].in_list_view
    assert fields["kp_code"].in_list_view
