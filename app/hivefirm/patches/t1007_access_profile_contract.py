"""Pre-sync population of source fields; preserve names and role children."""
import frappe


def execute():
    if not frappe.db.table_exists('Access Profile'):
        return
    table = frappe.qb.DocType('Access Profile')
    rows = frappe.qb.from_(table).select(table.star).run(as_dict=True)
    seen, conflicts = set(), []
    for row in rows:
        value = row.get('profile_name') or row.get('title') or ''
        if not value.strip() or len(value) > 150 or value.casefold() in seen:
            conflicts.append(row.name)
        seen.add(value.casefold())
    if conflicts:
        raise frappe.ValidationError('Access Profile migration conflicts: ' + ', '.join(conflicts))
    columns = set(frappe.db.get_table_columns('Access Profile'))
    for name, pg, maria in [('profile_name','varchar(150)','varchar(150)'),('is_supplied','smallint','int'),('supplied_id','varchar(64)','varchar(64)'),('role_profile','varchar(140)','varchar(140)')]:
        if name not in columns:
            frappe.db.multisql({'postgres':f'ALTER TABLE "tabAccess Profile" ADD COLUMN "{name}" {pg}', 'mariadb':f'ALTER TABLE `tabAccess Profile` ADD COLUMN `{name}` {maria}'})
    frappe.client_cache.delete_value('table_columns::tabAccess Profile')
    for row in rows:
        values = {}
        if not row.get('profile_name'):
            values['profile_name'] = row.get('title')
        if row.get('is_supplied') is None:
            values['is_supplied'] = 0
        if values:
            frappe.db.set_value('Access Profile',row.name,values,update_modified=False)
    if frappe.db.db_type == 'postgres':
        frappe.db.sql('CREATE UNIQUE INDEX IF NOT EXISTS hf_access_profile_name_ci ON "tabAccess Profile" (lower("profile_name"))')
