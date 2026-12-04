"""Populate normative columns before model constraints; never rename records.

Keep legacy columns. Fail before DDL for ambiguous flags, invalid rates,
duplicate taxable rates or names that cannot fit the documented length.
"""
from decimal import Decimal, InvalidOperation
import frappe
from frappe.model.naming import getseries


def execute():
    if not frappe.db.table_exists("VAT Rate"):
        return
    table = frappe.qb.DocType("VAT Rate")
    rows = frappe.qb.from_(table).select(table.star).run(as_dict=True)
    converted, conflicts, titles, taxable = [], [], set(), set()
    for row in rows:
        title = row.get("vat_name") or row.get("title") or ""
        kind = row.get("vat_kind") or ("not_object" if row.get("not_subject_to_vat") else "exempt" if row.get("is_vat_free") else "taxable")
        if (row.get("is_vat_free") and row.get("not_subject_to_vat")) or kind not in {"taxable", "exempt", "not_object"}:
            conflicts.append(row.name + ": ambiguous VAT kind")
        if not title.strip() or len(title) > 20 or title in titles:
            conflicts.append(row.name + ": invalid/duplicate VAT name; manual resolution required")
        titles.add(title)
        try:
            rate = Decimal(str(row.get("rate")))
            if not rate.is_finite() or rate < 0 or rate > 100 or rate != rate.quantize(Decimal("0.01")) or (kind != "taxable" and rate != 0):
                raise ValueError()
            if kind == "taxable":
                if rate in taxable:
                    conflicts.append(row.name + ": duplicate taxable VAT rate")
                taxable.add(rate)
        except (InvalidOperation, TypeError, ValueError):
            conflicts.append(row.name + ": invalid VAT rate")
        converted.append((row, title, kind))
    if len(rows) > 999:
        conflicts.append("VAT code range exhausted")
    if conflicts:
        raise frappe.ValidationError("VAT migration conflicts: " + "; ".join(conflicts))
    columns = set(frappe.db.get_table_columns("VAT Rate"))
    for name, pg, maria in [("vat_code", "varchar(3)", "varchar(3)"), ("vat_name", "varchar(20)", "varchar(20)"), ("vat_kind", "varchar(140)", "varchar(140)"), ("disabled", "smallint", "int")]:
        if name not in columns:
            frappe.db.multisql({"postgres": f'ALTER TABLE "tabVAT Rate" ADD COLUMN "{name}" {pg}', "mariadb": f'ALTER TABLE `tabVAT Rate` ADD COLUMN `{name}` {maria}'})
    frappe.client_cache.delete_value("table_columns::tabVAT Rate")
    for row, title, kind in converted:
        values = {}
        if not row.get("vat_code"):
            values["vat_code"] = getseries("HF-VAT-", 3)
        if not row.get("vat_name"):
            values["vat_name"] = title
        if not row.get("vat_kind"):
            values["vat_kind"] = kind
        if row.get("disabled") is None:
            values["disabled"] = int(bool(row.get("deletion_mark")))
        if values:
            frappe.db.set_value("VAT Rate", row.name, values, update_modified=False)
    # The controller gives a readable error; this also closes concurrent-insert
    # races on the supported PostgreSQL stack. Exempt/not-object may coexist.
    if frappe.db.db_type == 'postgres':
        frappe.db.sql('CREATE UNIQUE INDEX IF NOT EXISTS hf_vat_taxable_rate ON "tabVAT Rate" ("rate") WHERE "vat_kind" = \'taxable\'')
